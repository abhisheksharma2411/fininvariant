from experiments.scripts.provenance import OUTPUT_DIRS, parse_porcelain_z


def test_first_record_keeps_its_first_character() -> None:
    # Regression: stripping the whole output removed the leading space of the
    # first record, so "experiments/..." became "xperiments/..." and escaped
    # the output-directory exclusion.
    out = " M experiments/processed/x.json\0 M fininvariant/money.py\0?? new.txt\0"
    assert parse_porcelain_z(out) == [
        "experiments/processed/x.json",
        "fininvariant/money.py",
        "new.txt",
    ]


def test_rename_source_is_not_reported_as_a_path() -> None:
    out = "R  b.py\0a.py\0 M c.py\0"
    assert parse_porcelain_z(out) == ["b.py", "c.py"]


def test_outputs_are_excluded() -> None:
    paths = parse_porcelain_z(" M experiments/raw/r.json\0 M paper/main.tex\0 M scripts/s.py\0")
    assert [p for p in paths if not p.startswith(OUTPUT_DIRS)] == ["scripts/s.py"]


def test_empty() -> None:
    assert parse_porcelain_z("") == []


def test_private_digest_changes_with_content_and_ignores_caches(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from experiments.scripts.provenance import private_inputs_sha256

    assert private_inputs_sha256(tmp_path / "absent") is None
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "t.patch").write_text("a")
    first = private_inputs_sha256(tmp_path)
    (tmp_path / "reference" / "__pycache__").mkdir()
    (tmp_path / "reference" / "__pycache__" / "x.pyc").write_text("noise")
    assert private_inputs_sha256(tmp_path) == first
    (tmp_path / "reference" / "t.patch").write_text("b")
    assert private_inputs_sha256(tmp_path) != first
