"""Python service driver. Runs a task's ``service.py`` behind the harness protocol.

Usage (harness only): ``python -I py_driver.py <service_dir> <state_file>``

The driver owns the database: task code reads and writes through ``ctx.db``
and the harness snapshots the committed state directly, so a service cannot
report a state different from the one it stored. Every inbound message is one
transaction: it commits when the handler returns, rolls back if the handler
raises, and is lost if the harness injects a crash.

Protocol: one JSON object per line. The real stdout is reserved for the
protocol; ``print`` in task code goes to stderr.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

_PROTO = os.fdopen(os.dup(1), "w", buffering=1)
sys.stdout = sys.stderr


def _send(obj: dict[str, Any]) -> None:
    _PROTO.write(json.dumps(obj, separators=(",", ":"), default=str) + "\n")
    _PROTO.flush()


def _recv() -> dict[str, Any]:
    line = sys.stdin.readline()
    if not line:
        os._exit(0)
    data: dict[str, Any] = json.loads(line)
    return data


class ProviderError(Exception):
    def __init__(self, type_: str, message: str, status: int = 400) -> None:
        super().__init__(f"{type_}: {message}")
        self.type = type_
        self.message = message
        self.status = status


class ProviderTimeout(Exception):
    """The provider did not answer. The effect may or may not have happened."""


class DB:
    def __init__(self, committed: dict[str, dict[str, Any]]) -> None:
        self._committed = committed
        self._work: dict[str, dict[str, Any]] = copy.deepcopy(committed)

    def get(self, table: str, key: str) -> dict[str, Any] | None:
        row = self._work.get(table, {}).get(str(key))
        return copy.deepcopy(row) if row is not None else None

    def put(self, table: str, key: str, row: dict[str, Any]) -> None:
        json.dumps(row)  # rows must be JSON-serialisable
        self._work.setdefault(table, {})[str(key)] = copy.deepcopy(row)

    def delete(self, table: str, key: str) -> None:
        self._work.get(table, {}).pop(str(key), None)

    def scan(self, table: str) -> list[tuple[str, dict[str, Any]]]:
        return [(k, copy.deepcopy(v)) for k, v in sorted(self._work.get(table, {}).items())]

    def next_id(self, prefix: str) -> str:
        seq = self._work.setdefault("_sequences", {})
        n = int(seq.get(prefix, {}).get("n", 0)) + 1
        seq[prefix] = {"n": n}
        return f"{prefix}{n}"


class Provider:
    def call(self, method: str, args: dict[str, Any]) -> Any:
        _send({"op": "provider_call", "method": method, "args": args})
        reply = _recv()
        if reply.get("op") == "crash":
            os._exit(17)
        if reply.get("ok"):
            return reply.get("result")
        err = reply.get("error") or {}
        if err.get("type") == "timeout":
            raise ProviderTimeout("provider timed out")
        raise ProviderError(
            str(err.get("type")), str(err.get("message")), int(err.get("status", 400))
        )


class Ctx:
    def __init__(self, db: DB, now: int, config: dict[str, Any]) -> None:
        self.db = db
        self.now = now
        self.config = config
        self.provider = Provider()

    def log(self, *parts: Any) -> None:
        print(*parts, file=sys.stderr)


def main() -> None:
    service_dir, state_file = Path(sys.argv[1]), Path(sys.argv[2])
    sys.path.insert(0, str(service_dir))
    spec = importlib.util.spec_from_file_location("service", service_dir / "service.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["service"] = module
    # Expose the error types to task code as ``runtime`` helpers.
    rt = type(sys)("fininvariant_runtime")
    rt.ProviderError = ProviderError  # type: ignore[attr-defined]
    rt.ProviderTimeout = ProviderTimeout  # type: ignore[attr-defined]
    sys.modules["fininvariant_runtime"] = rt
    spec.loader.exec_module(module)
    committed: dict[str, dict[str, Any]] = (
        json.loads(state_file.read_text()) if state_file.exists() else {}
    )
    config: dict[str, Any] = {}
    _send({"op": "ready"})
    while True:
        msg = _recv()
        op = msg.get("op")
        if op == "config":
            config = msg["config"]
            _send({"op": "ok"})
        elif op == "snapshot":
            tables = {k: v for k, v in committed.items() if not k.startswith("_")}
            _send({"op": "snapshot", "tables": tables})
        elif op == "handle":
            db = DB(committed)
            ctx = Ctx(db, int(msg["now"]), config)
            try:
                response = module.handle(msg["msg"], ctx)
                committed = db._work
                state_file.write_text(json.dumps(committed, default=str))
                _send({"op": "handled", "response": response, "error": None})
            except Exception:
                _send(
                    {
                        "op": "handled",
                        "response": {"status": 500},
                        "error": traceback.format_exc(limit=8),
                    }
                )
        elif op == "exit":
            return
        else:
            _send({"op": "error", "error": f"unknown op {op!r}"})


if __name__ == "__main__":
    main()
