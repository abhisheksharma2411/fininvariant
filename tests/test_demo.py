import pytest

from fininvariant.demo import run_demo


@pytest.mark.slow
def test_demo_end_to_end(tmp_path):
    assert run_demo(tmp_path) == 0
    assert (tmp_path / "demo_summary.json").exists()
