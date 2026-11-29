"""Canonical execution trace.

A trace has two parts:

* ``records``: an ordered log of what happened. Provider-side records
  (``source == "provider"``) are written by the emulator and are ground truth
  the system under test cannot forge. Harness records describe what the
  harness did (requests sent, webhooks delivered, crashes injected).
* ``snapshots``: the local database of the system under test and the
  provider's state, captured by the harness runtime (not by task code) after
  every step.

Canonical provider record types (provider-independent vocabulary):

    charge.succeeded   charge.failed     capture.succeeded
    refund.succeeded   refund.failed     dispute.created
    usage.accepted

Every monetary field is integer minor units with a ``currency`` field.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fininvariant import TRACE_SCHEMA_VERSION

Tables = dict[str, dict[str, dict[str, Any]]]


@dataclass
class Snapshot:
    seq: int
    t: int
    local: Tables
    provider: Tables


@dataclass
class Trace:
    records: list[dict[str, Any]] = field(default_factory=list)
    snapshots: list[Snapshot] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def add(self, t: int, source: str, type_: str, **attrs: Any) -> dict[str, Any]:
        rec = {"seq": len(self.records), "t": t, "source": source, "type": type_, **attrs}
        self.records.append(rec)
        return rec

    def snapshot(self, t: int, local: Tables, provider: Tables) -> None:
        self.snapshots.append(
            Snapshot(seq=len(self.records), t=t, local=_copy(local), provider=_copy(provider))
        )

    @property
    def final(self) -> Snapshot:
        if not self.snapshots:
            return Snapshot(seq=0, t=0, local={}, provider={})
        return self.snapshots[-1]

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": TRACE_SCHEMA_VERSION,
            "meta": self.meta,
            "config": self.config,
            "records": self.records,
            "snapshots": [asdict(s) for s in self.snapshots],
        }

    def dump(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_json(), indent=1, sort_keys=True, default=str))

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Trace:
        return cls(
            records=list(data["records"]),
            snapshots=[Snapshot(**s) for s in data["snapshots"]],
            config=dict(data.get("config", {})),
            meta=dict(data.get("meta", {})),
        )


def _copy(t: Tables) -> Tables:
    out: Tables = json.loads(json.dumps(t, default=str))
    return out
