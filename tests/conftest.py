import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "examples" / "demo-checkout"


def pytest_collection_modifyitems(config, items):
    if shutil.which("node") is None:
        skip = pytest.mark.skip(reason="node not installed")
        for it in items:
            if "node" in it.keywords:
                it.add_marker(skip)
