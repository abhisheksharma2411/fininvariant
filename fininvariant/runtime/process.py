"""Harness side of the service protocol: start, drive and restart a service."""

from __future__ import annotations

import contextlib
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

DRIVERS = Path(__file__).parent
ProviderHandler = Callable[[str, dict[str, Any]], dict[str, Any]]


class ServiceFailure(RuntimeError):
    """The service process misbehaved at the protocol level (hang, garbage, exit)."""


def node_binary() -> str | None:
    return shutil.which("node")


def command(language: str, service_dir: Path, state_file: Path) -> list[str]:
    if language == "python":
        return [
            sys.executable,
            "-I",
            str(DRIVERS / "py_driver.py"),
            str(service_dir),
            str(state_file),
        ]
    if language == "typescript":
        node = node_binary()
        if node is None:
            raise ServiceFailure("node is required for TypeScript tasks")
        return [
            node,
            "--no-warnings",
            str(DRIVERS / "ts_driver.mjs"),
            str(service_dir),
            str(state_file),
        ]
    raise ValueError(f"unsupported language {language!r}")


class ServiceProcess:
    def __init__(
        self, language: str, service_dir: Path, config: dict[str, Any], timeout_s: float = 10.0
    ) -> None:
        self.language = language
        self.service_dir = Path(service_dir).resolve()
        self.config = config
        self.timeout_s = timeout_s
        self._tmp = tempfile.mkdtemp(prefix="fininv-")
        self.state_file = Path(self._tmp) / "state.json"
        self.proc: subprocess.Popen[str] | None = None
        self.stderr_path = Path(self._tmp) / "stderr.log"
        self.restarts = 0

    # -- lifecycle -------------------------------------------------------------

    def start(self) -> None:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONHASHSEED": "0",
            "TZ": "UTC",
            "LANG": "C.UTF-8",
            "NODE_OPTIONS": "",
        }
        self._stderr = open(self.stderr_path, "a")  # noqa: SIM115
        self.proc = subprocess.Popen(
            command(self.language, self.service_dir, self.state_file),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr,
            text=True,
            bufsize=1,
            cwd=self.service_dir,
            env=env,
        )
        hello = self._read()
        if hello.get("op") != "ready":
            raise ServiceFailure(f"service did not start: {hello}")
        self._write({"op": "config", "config": self.config})
        self._read()

    def restart(self) -> None:
        self.kill()
        self.restarts += 1
        self.start()

    def kill(self) -> None:
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:
                pass
            self.proc = None

    def close(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                self._write({"op": "exit"})
                self.proc.wait(timeout=2)
            except Exception:
                pass
        self.kill()
        with contextlib.suppress(Exception):
            self._stderr.close()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def stderr_tail(self, n: int = 40) -> str:
        try:
            return "\n".join(self.stderr_path.read_text().splitlines()[-n:])
        except OSError:
            return ""

    # -- protocol ----------------------------------------------------------------

    def _write(self, obj: dict[str, Any]) -> None:
        assert self.proc is not None and self.proc.stdin is not None
        try:
            self.proc.stdin.write(json.dumps(obj, separators=(",", ":"), default=str) + "\n")
            self.proc.stdin.flush()
        except BrokenPipeError as exc:
            raise ServiceFailure("service closed its input") from exc

    def _read(self) -> dict[str, Any]:
        assert self.proc is not None and self.proc.stdout is not None
        r, _, _ = select.select([self.proc.stdout], [], [], self.timeout_s)
        if not r:
            raise ServiceFailure(f"service timed out after {self.timeout_s}s")
        line = self.proc.stdout.readline()
        if not line:
            raise ServiceFailure(
                f"service exited (code {self.proc.poll()}): {self.stderr_tail(10)}"
            )
        try:
            data: dict[str, Any] = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ServiceFailure(f"protocol garbage: {line[:200]!r}") from exc
        return data

    def handle(
        self, msg: dict[str, Any], now: int, on_provider_call: ProviderHandler
    ) -> tuple[str, dict[str, Any] | None, str | None]:
        """Deliver one message. Returns (outcome, response, error).

        outcome is "handled" or "crashed".
        """
        self._write({"op": "handle", "now": now, "msg": msg})
        while True:
            reply = self._read()
            op = reply.get("op")
            if op == "provider_call":
                result = on_provider_call(reply["method"], reply.get("args") or {})
                if result.get("op") == "crash":
                    self._write({"op": "crash"})
                    assert self.proc is not None
                    try:
                        self.proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.proc.kill()
                    return "crashed", None, None
                self._write(result)
            elif op == "handled":
                return "handled", reply.get("response"), reply.get("error")
            else:
                raise ServiceFailure(f"unexpected protocol message {reply}")

    def snapshot(self) -> dict[str, dict[str, Any]]:
        self._write({"op": "snapshot"})
        reply = self._read()
        tables: dict[str, dict[str, Any]] = reply.get("tables", {})
        return tables
