import json

from hypothesis import given, settings
from hypothesis import strategies as st

from fininvariant.generators.scenarios import duplicate_requests, duplicate_webhooks, generate
from fininvariant.generators.shrink import shrink


@settings(max_examples=50)
@given(st.integers(0, 10**6))
def test_generator_deterministic_and_serialisable(seed):
    a, b = generate("checkout", seed), generate("checkout", seed)
    assert a == b
    json.dumps(a)
    ids = [s["id"] for s in a["steps"]]
    assert len(ids) == len(set(ids))
    assert all(f["step"] in ids for f in a["faults"])


def test_transforms():
    s = generate("checkout", 3)
    d = duplicate_webhooks(s)
    assert d["delivery"]["default_offsets"] == [1, 8]
    r = duplicate_requests(s)
    assert len(r["steps"]) == len(s["steps"]) + sum(x["action"] == "api" for x in s["steps"])


def test_ddmin_finds_single_culprit():
    s = generate("checkout", 11, {"max_orders": 4})
    culprit = s["steps"][-1]["id"]

    def fails(c):
        return any(x["id"] == culprit for x in c["steps"])

    small, used = shrink(s, fails, max_runs=200)
    assert [x["id"] for x in small["steps"]] == [culprit]
    assert used <= 200
