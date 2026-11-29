// TypeScript service driver. Runs a task's service.ts behind the harness
// protocol. Requires Node.js >= 22.18 (built-in TypeScript type stripping).
//
// Usage (harness only): node ts_driver.mjs <service_dir> <state_file>
//
// Same contract as py_driver.py: the driver owns the database, every inbound
// message is one transaction, the harness snapshots committed state directly,
// and stdout is reserved for the protocol (console.log goes to stderr).

import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const PROTO_FD = 1;
console.log = (...a) => console.error(...a);
console.info = console.log;

function send(obj) {
  const data = Buffer.from(JSON.stringify(obj) + "\n");
  let off = 0;
  while (off < data.length) {
    try {
      off += fs.writeSync(PROTO_FD, data, off);
    } catch (e) {
      if (e.code !== "EAGAIN") throw e;
    }
  }
}

let pending = "";
const buf = Buffer.alloc(65536);
function recv() {
  for (;;) {
    const nl = pending.indexOf("\n");
    if (nl >= 0) {
      const line = pending.slice(0, nl);
      pending = pending.slice(nl + 1);
      return JSON.parse(line);
    }
    let n = 0;
    try {
      n = fs.readSync(0, buf, 0, buf.length, null);
    } catch (e) {
      if (e.code === "EAGAIN") {
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 2);
        continue;
      }
      if (e.code === "EOF") process.exit(0);
      throw e;
    }
    if (n === 0) process.exit(0);
    pending += buf.toString("utf8", 0, n);
  }
}

export class ProviderError extends Error {
  constructor(type, message, status = 400) {
    super(`${type}: ${message}`);
    this.type = type;
    this.providerMessage = message;
    this.status = status;
  }
}
export class ProviderTimeout extends Error {}
globalThis.FinInvariantRuntime = { ProviderError, ProviderTimeout };

const clone = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));

class DB {
  constructor(committed) {
    this.work = clone(committed);
  }
  get(table, key) {
    const t = this.work[table];
    const row = t ? t[String(key)] : undefined;
    return row === undefined ? null : clone(row);
  }
  put(table, key, row) {
    (this.work[table] ??= {})[String(key)] = clone(row);
  }
  delete(table, key) {
    if (this.work[table]) delete this.work[table][String(key)];
  }
  scan(table) {
    const t = this.work[table] ?? {};
    return Object.keys(t).sort().map((k) => [k, clone(t[k])]);
  }
  nextId(prefix) {
    const seq = (this.work._sequences ??= {});
    const n = ((seq[prefix] && seq[prefix].n) || 0) + 1;
    seq[prefix] = { n };
    return `${prefix}${n}`;
  }
}

const provider = {
  call(method, args) {
    send({ op: "provider_call", method, args });
    const reply = recv();
    if (reply.op === "crash") process.exit(17);
    if (reply.ok) return reply.result;
    const err = reply.error || {};
    if (err.type === "timeout") throw new ProviderTimeout("provider timed out");
    throw new ProviderError(String(err.type), String(err.message), Number(err.status ?? 400));
  },
};

const [serviceDir, stateFile] = process.argv.slice(2);
const mod = await import(pathToFileURL(path.resolve(serviceDir, "service.ts")).href);
let committed = fs.existsSync(stateFile) ? JSON.parse(fs.readFileSync(stateFile, "utf8")) : {};
let config = {};
send({ op: "ready" });
for (;;) {
  const msg = recv();
  if (msg.op === "config") {
    config = msg.config;
    send({ op: "ok" });
  } else if (msg.op === "snapshot") {
    const tables = {};
    for (const [k, v] of Object.entries(committed)) if (!k.startsWith("_")) tables[k] = v;
    send({ op: "snapshot", tables });
  } else if (msg.op === "handle") {
    const db = new DB(committed);
    const ctx = { db, now: Number(msg.now), config, provider, log: (...a) => console.error(...a) };
    try {
      const response = mod.handle(msg.msg, ctx);
      committed = db.work;
      fs.writeFileSync(stateFile, JSON.stringify(committed));
      send({ op: "handled", response, error: null });
    } catch (e) {
      send({ op: "handled", response: { status: 500 }, error: String((e && e.stack) || e) });
    }
  } else if (msg.op === "exit") {
    process.exit(0);
  } else {
    send({ op: "error", error: `unknown op ${msg.op}` });
  }
}
