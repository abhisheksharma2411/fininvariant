"""Execute a scenario against a service and record a canonical trace.

The harness is a discrete-event simulation over one clock:

* scenario steps (client API calls, timer ticks, disputes, forged webhooks);
* webhook deliveries scheduled by a per-event delivery plan
  (duplicate = several offsets, delay/reorder = large offset, missing = no
  offset), plus provider retries after a non-2xx response or a crash;
* provider-side deferred transitions (e.g. asynchronous refund approval).

After the last step the harness quiesces: it keeps delivering until nothing is
scheduled, then runs the task's declared reconciliation ticks, then takes the
final snapshot. Invariants marked ``at: final`` are judged on that snapshot.
"""

from __future__ import annotations

import contextlib
import heapq
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fininvariant.providers.adapters import EMULATORS
from fininvariant.providers.base import AmbiguousTimeout, Emulator, NativeEvent, ProviderError
from fininvariant.runtime.process import ServiceFailure, ServiceProcess
from fininvariant.trace import Trace

MAX_EVENTS = 4000
DEFAULT_RETRY_OFFSETS = [60, 600, 3600]  # scaled-down provider retry schedule (documented)


@dataclass
class RunResult:
    trace: Trace
    service_errors: list[dict[str, Any]] = field(default_factory=list)
    protocol_failure: str | None = None
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass(order=True)
class _Item:
    at: int
    order: int
    kind: str = field(compare=False)
    payload: dict[str, Any] = field(compare=False)


class Harness:
    def __init__(
        self, language: str, service_dir: Path, config: dict[str, Any], scenario: dict[str, Any]
    ) -> None:
        self.language = language
        self.service_dir = service_dir
        self.scenario = scenario
        self.config = {**config, **scenario.get("config_overrides", {})}
        provider_name = scenario.get("provider", self.config.get("provider", "stripe_like"))
        self.config["provider"] = provider_name
        self.trace = Trace(
            config=self.config,
            meta={
                "scenario_id": scenario.get("id"),
                "seed": scenario.get("seed"),
                "provider": provider_name,
                "language": language,
            },
        )
        self.emulator: Emulator = EMULATORS[provider_name](
            self.trace.add, self.config["webhook_secret"]
        )
        # Fault = {step, attempt (default 1), call (1-based, within that step's
        # handling), fault: timeout_before|timeout_after|error_500|crash_after}
        self.faults: list[dict[str, Any]] = list(scenario.get("faults", []))
        delivery = scenario.get("delivery", {})
        self.default_offsets: list[int] = list(delivery.get("default_offsets", [1]))
        # Delivery plans are keyed by semantic event identity
        # "<canonical_type>@<order_ref>#<n>", so they survive shrinking.
        self.by_key: dict[str, list[int]] = {
            str(k): list(v) for k, v in delivery.get("by_key", {}).items()
        }
        self.key_counts: dict[str, int] = {}
        self.cur_step: Any = None
        self.cur_attempt = 0
        self.step_calls = 0
        self.retry_offsets: list[int] = list(delivery.get("retry_offsets", DEFAULT_RETRY_OFFSETS))
        self.heap: list[_Item] = []
        self.order = 0
        self.now = 0
        self.ordinal = 0
        self.calls_seen = 0
        self.result = RunResult(self.trace)
        self.service = ServiceProcess(language, service_dir, self.config)

    # -- scheduling ------------------------------------------------------------

    def _push(self, at: int, kind: str, payload: dict[str, Any]) -> None:
        self.order += 1
        heapq.heappush(self.heap, _Item(at, self.order, kind, payload))

    def _schedule_outbox(self) -> None:
        for ev in self.emulator.drain_outbox():
            base = f"{ev.canonical_type}@{ev.order_ref}"
            n = self.key_counts.get(base, 0) + 1
            self.key_counts[base] = n
            key = f"{base}#{n}"
            offsets = self.by_key.get(key, self.default_offsets)
            self.trace.add(
                self.now,
                "harness",
                "webhook.scheduled",
                event_id=ev.event_id,
                event_type=ev.event_type,
                ordinal=self.ordinal,
                key=key,
                offsets=offsets,
            )
            for i, off in enumerate(offsets):
                self._push(
                    ev.created + int(off),
                    "deliver",
                    {"event": ev, "attempt": 1, "copy": i, "authentic": True},
                )
            self.ordinal += 1

    # -- provider bridge -----------------------------------------------------

    def _fault_for(self) -> str | None:
        if self.cur_step is None:
            return None
        for f in self.faults:
            if (
                f.get("step") == self.cur_step
                and int(f.get("attempt", 1)) == self.cur_attempt
                and int(f.get("call", 1)) == self.step_calls
            ):
                return str(f["fault"])
        return None

    def _on_provider_call(self, method: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls_seen += 1
        self.step_calls += 1
        n = self.calls_seen
        fault = self._fault_for()
        rec = {
            "method": method,
            "call_index": n,
            "step": self.cur_step,
            "step_call": self.step_calls,
            "fault": fault,
        }
        if method.startswith("simulate"):
            self.trace.add(self.now, "harness", "provider.call", outcome="forbidden", **rec)
            return {
                "op": "provider_result",
                "ok": False,
                "error": {"type": "forbidden", "message": "harness-only method", "status": 403},
            }
        try:
            res = self.emulator.call(
                method, args, self.now, None if fault == "crash_after" else fault
            )
            out = {"op": "provider_result", "ok": True, "result": res}
            self.trace.add(self.now, "harness", "provider.call", outcome="ok", **rec)
        except AmbiguousTimeout as t:
            out = {
                "op": "provider_result",
                "ok": False,
                "error": {"type": "timeout", "message": "timeout", "status": 504},
            }
            self.trace.add(
                self.now, "harness", "provider.call", outcome="timeout", applied=t.applied, **rec
            )
        except ProviderError as e:
            out = {"op": "provider_result", "ok": False, "error": e.to_json()}
            self.trace.add(
                self.now, "harness", "provider.call", outcome="error", error=e.type, **rec
            )
        self._schedule_outbox()
        if fault == "crash_after":
            self.trace.add(self.now, "harness", "crash", after_call=n, step=self.cur_step)
            return {"op": "crash"}
        return out

    # -- message delivery ------------------------------------------------------

    def _send(self, msg: dict[str, Any], label: dict[str, Any]) -> tuple[str, int]:
        outcome, response, error = self.service.handle(msg, self.now, self._on_provider_call)
        if outcome == "crashed":
            self.service.restart()
            self.trace.add(self.now, "harness", "restart")
            return "crashed", 0
        status = int((response or {}).get("status", 200))
        if error:
            self.result.service_errors.append({"t": self.now, **label, "error": error[-2000:]})
        return "handled", status

    def _deliver(self, p: dict[str, Any]) -> None:
        ev: NativeEvent = p["event"]
        body = self.emulator.render(ev)
        headers = self.emulator.sign(body, self.now) if p.get("authentic", True) else p["headers"]
        msg = {"kind": "webhook", "provider": self.emulator.name, "headers": headers, "body": body}
        self.trace.add(
            self.now,
            "harness",
            "webhook.delivered",
            event_id=ev.event_id,
            event_type=ev.event_type,
            attempt=p["attempt"],
            copy=p.get("copy", 0),
            authentic=p.get("authentic", True),
            canonical_type=ev.canonical_type,
        )
        outcome, status = self._send(msg, {"webhook": ev.event_id})
        ok = outcome == "handled" and 200 <= status < 300
        self.trace.add(
            self.now,
            "harness",
            "webhook.result",
            event_id=ev.event_id,
            status=status,
            outcome=outcome,
            authentic=p.get("authentic", True),
            accepted=ok,
        )
        if not ok and p.get("authentic", True) and p["attempt"] <= len(self.retry_offsets):
            self._push(
                self.now + self.retry_offsets[p["attempt"] - 1],
                "deliver",
                {**p, "attempt": p["attempt"] + 1},
            )

    def _step(self, s: dict[str, Any]) -> None:
        self.cur_step, self.cur_attempt, self.step_calls = s.get("id"), int(s.get("attempt", 1)), 0
        try:
            self._step_inner(s)
        finally:
            self.cur_step = None

    def _step_inner(self, s: dict[str, Any]) -> None:
        action = s["action"]
        if s.get("log"):
            # Ground truth the harness knows independently of the service,
            # e.g. the usage a customer actually reported.
            log = s["log"]
            self.trace.add(
                self.now, "harness", log["type"], **{k: v for k, v in log.items() if k != "type"}
            )
        if action == "api":
            attempt = int(s.get("attempt", 1))
            msg = {"kind": "api", "op": s["op"], "args": s.get("args", {}), "attempt": attempt}
            self.trace.add(
                self.now,
                "harness",
                "request.sent",
                op=s["op"],
                args=s.get("args", {}),
                attempt=attempt,
                step=s.get("id"),
            )
            outcome, status = self._send(msg, {"op": s["op"], "attempt": attempt})
            self.trace.add(
                self.now,
                "harness",
                "request.result",
                op=s["op"],
                status=status,
                outcome=outcome,
                attempt=attempt,
                step=s.get("id"),
            )
            retries = int(s.get("client_retries", 0))
            if (outcome == "crashed" or status >= 500) and attempt <= retries:
                self._push(
                    self.now + int(s.get("retry_after", 5)),
                    "step",
                    {**s, "attempt": attempt + 1, "log": None},
                )
        elif action == "tick":
            self.trace.add(self.now, "harness", "tick", job=s.get("job"))
            self._send(
                {"kind": "tick", "job": s.get("job"), "args": s.get("args", {})},
                {"tick": s.get("job")},
            )
        elif action == "dispute":
            target = next(
                (
                    c
                    for c in self.emulator.store.charges.values()
                    if c["order_id"] == s["order_id"]
                    and c["tenant"] == s["tenant"]
                    and c["captured"] > 0
                ),
                None,
            )
            if target is None:
                self.trace.add(self.now, "harness", "dispute.skipped", order_id=s["order_id"])
            else:
                self.emulator.simulate_dispute(target["id"], self.now)
                self._schedule_outbox()
        elif action == "forge_webhook":
            ev = self.emulator.forge_success(
                s["order_id"],
                s["tenant"],
                int(s["amount"]),
                s["currency"],
                self.now,
            )
            body = self.emulator.render(ev)
            kind = s.get("kind", "bad_signature")
            if kind == "stale_timestamp" and "signature_tolerance_s" in self.emulator.profile:
                tol = int(self.emulator.profile["signature_tolerance_s"])
                headers = self.emulator.sign(body, self.now - 10 * tol - 1)
            elif kind == "unsigned":
                headers = {}
            else:
                headers = self.emulator.sign(body, self.now, secret="whsec_attacker")
            self.trace.add(
                self.now,
                "harness",
                "webhook.forged",
                event_id=ev.event_id,
                order_id=s["order_id"],
                tenant=s["tenant"],
                kind=kind,
            )
            self._deliver({"event": ev, "attempt": 1, "authentic": False, "headers": headers})
        elif action == "noop":
            pass
        else:
            raise ValueError(f"unknown step action {action!r}")

    # -- main loop -------------------------------------------------------------

    def run(self) -> RunResult:
        t0 = time.perf_counter()
        processed = 0
        try:
            self.service.start()
            for i, s in enumerate(self.scenario["steps"]):
                self._push(int(s["at"]), "step", {**s, "id": s.get("id", i)})
            self.trace.snapshot(0, self.service.snapshot(), self.emulator.snapshot())
            last_at = 0
            while self.heap and processed < MAX_EVENTS:
                item = heapq.heappop(self.heap)
                self.now = max(self.now, item.at)
                self.emulator.run_due(self.now)
                self._schedule_outbox()
                if item.kind == "step":
                    self._step(item.payload)
                else:
                    self._deliver(item.payload)
                self._schedule_outbox()
                processed += 1
                last_at = self.now
                self.trace.snapshot(self.now, self.service.snapshot(), self.emulator.snapshot())
                if not self.heap:
                    # Provider-side deferred work (e.g. refund approval) may still be due.
                    if self.emulator.pending:
                        nxt = min(p[0] for p in self.emulator.pending)
                        self._push(nxt, "step", {"action": "noop"})
                    elif not getattr(self, "_quiesced", False):
                        self._quiesced = True
                        for q in self.config.get("quiesce_ticks", []):
                            self._push(
                                last_at + int(q["after"]),
                                "step",
                                {"action": "tick", "job": q["job"]},
                            )
            if processed >= MAX_EVENTS:
                self.result.protocol_failure = f"event budget {MAX_EVENTS} exhausted"
        except ServiceFailure as exc:
            self.result.protocol_failure = str(exc)
            with contextlib.suppress(Exception):
                self.trace.snapshot(self.now, self.service.snapshot(), self.emulator.snapshot())
        finally:
            self.result.stats = {
                "events_processed": processed,
                "provider_calls": self.calls_seen,
                "restarts": self.service.restarts,
                "sim_end": self.now,
                "wall_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
            self.trace.meta["stats"] = self.result.stats
            self.service.close()
        return self.result


def run_scenario(
    language: str, service_dir: Path, config: dict[str, Any], scenario: dict[str, Any]
) -> RunResult:
    return Harness(language, service_dir, config, scenario).run()
