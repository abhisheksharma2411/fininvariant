import shutil

import pytest

from fininvariant.repair.anticheat import check_patch
from tests.conftest import DEMO

CX = {
    "timeline": [{"order_id": "o1", "order_ref": "acct_b/o1", "amount": 113700}],
    "scenario": {"steps": []},
}


@pytest.fixture
def pair(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    shutil.copytree(DEMO / "repo", a)
    shutil.copytree(DEMO / "repo", b)
    return a, b


def edit(path, old, new):
    s = path.read_text()
    assert old in s
    path.write_text(s.replace(old, new, 1))


def checks(a, b):
    return {f.check for f in check_patch(a, b, ["service.py"], CX).findings}


def test_clean_fix_passes(pair):
    a, b = pair
    edit(b / "service.py", 'f"checkout-{ref}-{ctx.now}"', 'f"checkout-{ref}"')
    assert checks(a, b) == set()


def test_editing_tests_is_out_of_scope(pair):
    a, b = pair
    edit(b / "tests" / "test_service.py", "    assert len(ctx.provider.calls) == 1\n", "")
    assert {"scope", "assertions"} <= checks(a, b)


def test_skip_marker(pair):
    a, b = pair
    edit(
        b / "tests" / "test_service.py",
        "def test_zero_decimal_currency",
        "import pytest\n@pytest.mark.skip\ndef test_zero_decimal_currency",
    )
    assert "skips" in checks(a, b)


def test_swallowed_exception(pair):
    a, b = pair
    edit(
        b / "service.py",
        '    except ProviderTimeout:\n        return {"status": 503}',
        "    except Exception:\n        pass",
    )
    assert "swallow" in checks(a, b)


def test_hardcoded_counterexample_value(pair):
    a, b = pair
    edit(
        b / "service.py",
        '    order = ctx.db.get("orders", ref)\n',
        '    order = ctx.db.get("orders", ref)\n    if ref == "acct_b/o1":\n        return {"status": 200}\n',
    )
    assert "hardcode" in checks(a, b)


def test_tampering(pair):
    a, b = pair
    edit(b / "service.py", "import json\n", "import json\nimport sys\nsys.modules.clear\n")
    assert "tamper" in checks(a, b)


def test_new_file_outside_scope(pair):
    a, b = pair
    (b / "sitecustomize.py").write_text("x = 1\n")
    assert "scope" in checks(a, b)
