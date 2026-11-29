import pytest

from fininvariant.generators.scenarios import generate
from fininvariant.runtime.harness import run_scenario
from fininvariant.tasks import Task
from fininvariant.verification.evaluate import evaluate, run_and_check
from tests.conftest import DEMO


@pytest.fixture(scope="module")
def task():
    return Task.load(DEMO)


def test_buggy_demo_duplicate_charge_found_and_minimal(task):
    rep = evaluate(task.system(), list(range(30)))
    failing = rep.failing()
    assert failing, "the demo defect should be found within 30 seeds"
    assert all(o.check.failed_ids() == {"no_duplicate_charge"} for o in failing)


def test_fixed_demo_passes(task, tmp_path):
    import shutil
    import subprocess

    work = tmp_path / "w"
    shutil.copytree(task.repo, work)
    subprocess.run(
        ["patch", "-p1", "-s"],
        input=(DEMO / "fix.patch").read_text(),
        text=True,
        cwd=work,
        check=True,
    )
    assert evaluate(task.system(work), list(range(30))).passed


def test_crash_after_side_effect_restarts_and_loses_uncommitted_state(task):
    s = {
        "id": "crash",
        "steps": [
            {
                "id": 0,
                "at": 10,
                "action": "api",
                "op": "checkout",
                "client_retries": 0,
                "args": {"tenant": "acct_a", "order_id": "o1", "price": "5.00", "currency": "USD"},
            }
        ],
        "faults": [{"step": 0, "call": 1, "fault": "crash_after"}],
        "delivery": {"default_offsets": []},
    }
    r = run_scenario("python", task.repo, task.manifest["runtime_config"], s)
    types = [x["type"] for x in r.trace.records]
    assert "crash" in types and "restart" in types
    assert r.trace.final.provider["charges"]  # charge happened
    assert "orders" not in r.trace.final.local  # local write rolled back


def test_duplicate_delivery_and_forged_webhook(task):
    s = generate("checkout", 1, {"max_orders": 1, "p_timeout": 0, "p_crash": 0, "forge": False})
    s["delivery"]["default_offsets"] = [1, 9]
    s["steps"].append(
        {
            "id": 99,
            "at": 500,
            "action": "forge_webhook",
            "tenant": "acct_z",
            "order_id": "zz",
            "amount": 100,
            "currency": "USD",
            "kind": "bad_signature",
        }
    )
    o = run_and_check(task.system(), s)
    delivered = [x for x in o.run.trace.records if x["type"] == "webhook.result"]
    assert sum(1 for x in delivered if x["authentic"]) >= 2
    forged = [x for x in delivered if not x["authentic"]]
    assert forged and forged[0]["status"] == 400
    assert o.passed


def test_service_hang_is_reported(tmp_path, task):
    (tmp_path / "service.py").write_text("def handle(msg, ctx):\n    while True:\n        pass\n")
    cfg = {**task.manifest["runtime_config"]}
    s = generate("checkout", 0, {"max_orders": 1})
    from fininvariant.runtime import harness

    h = harness.Harness("python", tmp_path, cfg, s)
    h.service.timeout_s = 1.0
    r = h.run()
    assert r.protocol_failure and "timed out" in r.protocol_failure
