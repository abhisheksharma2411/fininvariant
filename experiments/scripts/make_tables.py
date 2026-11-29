"""Regenerate every number and table the paper prints, from saved results only.

Inputs (tracked):
    experiments/processed/task_validation.json
    experiments/processed/instrument_summary.json
    experiments/raw/instrument.json
    experiments/processed/benchmark_composition.json   (written here when
        private/ is present, read back otherwise, so anyone can rebuild)
    benchmark/invariants/*.yaml

Outputs:
    paper/tables/generated_macros.tex
    paper/tables/tab_bench.tex, tab_rq1.tex, tab_rq5.tex

Nothing here computes a statistic that is not in fininvariant/scoring/stats.py.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fininvariant.reference_model.registry import MODELS  # noqa: E402
from fininvariant.scoring.stats import holm  # noqa: E402
from fininvariant.spec.loader import load_dir, load_file  # noqa: E402

PROC = ROOT / "experiments" / "processed"
TABLES = ROOT / "paper" / "tables"
PRIVATE = ROOT / "private"
ORACLES = [
    ("O1", "Public unit tests"),
    ("O2", "Exception-only oracle"),
    ("O3", "Invariants"),
    ("O4", "Invariants + metamorphic"),
]


def load(name: str) -> dict[str, Any]:
    return json.loads((PROC / name).read_text())


def composition(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "tasks": len(rows),
        "python": sum(r["language"] == "python" for r in rows),
        "typescript": sum(r["language"] == "typescript" for r in rows),
        "providers": len({r["provider"] for r in rows if r["provider"] != "none"}),
        "categories": len({c for r in rows for c in r["categories"]}),
        "valid": sum(r["valid"] for r in rows),
    }


def benchmark_composition(val: dict[str, Any], write: bool) -> dict[str, Any]:
    path = PROC / "benchmark_composition.json"
    private = PRIVATE / "validation_test_split.json"
    if write and private.exists():
        comp = {
            "dev": composition(val["dev"]),
            "test": composition(json.loads(private.read_text())),
            "note": "counts only; test-split task identities and categories stay private",
        }
        path.write_text(json.dumps(comp, indent=1) + "\n")
    return json.loads(path.read_text())


def frac(k: int, n: int) -> str:
    return f"{k}/{n}"


def ci(w: list[float]) -> str:
    return f"[{w[0]:.2f}, {w[1]:.2f}]"


def pval(p: float) -> str:
    return "$<$0.001" if p < 0.001 else f"$=${p:.3f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=TABLES, help="output directory for .tex files")
    out = ap.parse_args().out
    val = load("task_validation.json")
    ins = load("instrument_summary.json")
    raw = json.loads((ROOT / "experiments" / "raw" / "instrument.json").read_text())
    comp = benchmark_composition(val, write=out.resolve() == TABLES.resolve())
    n_inv = len(load_dir(ROOT / "benchmark" / "invariants"))
    dev, test = comp["dev"], comp["test"]
    a = ins["all"]
    n_all = a["tasks"]
    assert n_all == dev["tasks"] + test["tasks"], "instrument and validation disagree on task count"
    assert dev["valid"] == dev["tasks"] and test["valid"] == test["tasks"], "invalid task present"
    # V1 guarantees O3 detection on every valid task; the paper states this.
    assert a["detected"]["O3"] == n_all, "O3 missed a valid task: V1 and the instrument disagree"
    # Qualitative wording in abstract.tex and conclusion.tex depends on these.
    assert 2 * a["detected"]["O1"] < n_all, "conclusion says the public tests catch *few*"
    assert a["detected"]["O2"] == 0, "abstract and conclusion say *no* defect raises"
    assert all(all(v["O3"] for v in c.values()) for c in ins["rq4_matched_classes"].values()), (
        "abstract says matched defects are detected under all three emulators"
    )

    adj = holm({k: a[f"mcnemar_O3_vs_{k}"]["p_exact"] for k in ("O1", "O2")})
    macros: dict[str, str] = {
        "NumInvariants": str(n_inv),
        "NumTasks": str(n_all),
        "NumDevTasks": str(dev["tasks"]),
        "NumTestTasks": str(test["tasks"]),
        "NumPyTasks": str(dev["python"] + test["python"]),
        "NumTsTasks": str(dev["typescript"] + test["typescript"]),
    }
    words = {"O1": "One", "O2": "Two", "O3": "Three", "O4": "Four"}
    for k, _ in ORACLES:
        macros[f"Det{words[k]}"] = str(a["detected"][k])
    for k in ("O1", "O2"):
        m = a[f"mcnemar_O3_vs_{k}"]
        macros[f"McNemarThreeVs{words[k]}OnlyThree"] = str(m["only_O3"])
        macros[f"McNemarThreeVs{words[k]}OnlyOther"] = str(m[f"only_{k}"])
        macros[f"McNemarThreeVs{words[k]}P"] = pval(m["p_exact"])
        macros[f"McNemarThreeVs{words[k]}PHolm"] = pval(adj[k])
    dev_rows = raw["dev_tasks"]
    macros["DevDuplicateCharges"] = str(sum(r["duplicate_charges"] for r in dev_rows))
    macros["DevTasksWithImpact"] = str(sum(bool(r["impact_minor_units"]) for r in dev_rows))
    expose = sorted(r["detecting_scenarios"]["O3"] for r in dev_rows)
    n_scn = {r["scenarios"] for r in dev_rows}
    assert len(n_scn) == 1, "dev tasks use different scenario counts"
    macros["EvalScenarios"] = str(n_scn.pop())
    macros["DevExposeMin"] = str(expose[0])
    macros["DevExposeMedian"] = str(statistics.median(expose)).removesuffix(".0")
    macros["DevExposeMax"] = str(expose[-1])
    macros["DevExposeUnderTen"] = str(sum(x < 10 for x in expose))
    macros["DevMetamorphicAddsScenarios"] = str(
        sum(r["detecting_scenarios"]["O4"] > r["detecting_scenarios"]["O3"] for r in dev_rows)
    )
    macros["DevMetamorphicAddsTasks"] = str(
        sum(r["detected"]["O4"] and not r["detected"]["O3"] for r in dev_rows)
    )
    for lang, word in (("python", "Py"), ("typescript", "Ts")):
        bl = ins["by_language"][lang]
        macros[f"Num{word}TasksMeasured"] = str(bl["tasks"])
        macros[f"DetOne{word}"] = str(bl["detected"]["O1"])
    rq4 = ins["rq4_matched_classes"]
    macros["RQFourClasses"] = str(len(rq4))
    macros["RQFourAllProviders"] = str(
        sum(all(v["O3"] for v in cls.values()) for cls in rq4.values())
    )
    byp = ins["rq4_by_provider"]
    assert all(v["detected_O3"] == v["tasks"] for v in byp.values()), (
        "results.tex says every payments task is detected under its emulator"
    )
    names = {
        "stripe_like": "Stripe-like",
        "paddle_like": "Paddle-like",
        "paypal_like": "PayPal-like",
    }
    macros["RQFourProviders"] = str(len(byp))
    invs = load_dir(ROOT / "benchmark" / "invariants")
    kind = {i: v.kind for i, v in invs.items()}
    subs = load_file(ROOT / "benchmark" / "invariants" / "subscriptions.yaml", set(MODELS))
    macros["NumInvSubscriptions"] = str(len(subs))
    macros["NumInvMetamorphic"] = str(sum(k == "metamorphic" for k in kind.values()))
    violated = {i for r in dev_rows for i in r["starter_failed_invariants"]}
    macros["NumInvViolatedDev"] = str(len(violated))
    nonmeta = [
        {i for i in r["starter_failed_invariants"] if kind[i] != "metamorphic"} for r in dev_rows
    ]
    macros["DevRefOnly"] = str(
        sum(bool(f) and all(kind[i] == "reference" for i in f) for f in nonmeta)
    )
    macros["RQFourByProvider"] = ", ".join(
        f"{names[k]} {v['detected_O3']}/{v['tasks']} [{v['wilson95'][0]:.2f}, {v['wilson95'][1]:.2f}]"
        for k, v in sorted(byp.items(), key=lambda kv: -kv[1]["tasks"])
    )
    suites: dict[str, set[int]] = defaultdict(set)
    for r in dev_rows:
        suites[r["family"]].add(r["public_tests_total"])
    assert all(len(v) == 1 for v in suites.values()), "a family has differing public suites"
    macros["SuitePayments"] = str(suites["payments_py"].pop())
    macros["SuiteInvoicing"] = str(suites["invoicing_ts"].pop())

    out.mkdir(parents=True, exist_ok=True)
    (out / "generated_macros.tex").write_text(
        "% generated by experiments/scripts/make_tables.py; do not edit\n"
        + "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items())
    )

    bench = [
        r"\begin{tabular}{lrr}",
        r"\toprule",
        r" & Dev & Test \\",
        r"\midrule",
        f"Tasks & {dev['tasks']} & {test['tasks']} \\\\",
        f"Python / TypeScript & {dev['python']} / {dev['typescript']} & "
        f"{test['python']} / {test['typescript']} \\\\",
        f"Providers covered & {dev['providers']} & {test['providers']} \\\\",
        f"Categories covered & {dev['categories']} & {test['categories']} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
    ]
    (out / "tab_bench.tex").write_text("\n".join(bench) + "\n")

    d, t = ins["dev"], ins["test"]
    rq1 = [
        r"\begin{tabular}{lrrrr}",
        r"\toprule",
        r"Oracle & Dev & Test & All & 95\% CI \\",
        r"\midrule",
    ]
    for k, label in ORACLES:
        rq1.append(
            f"{label} & {frac(d['detected'][k], d['tasks'])} & "
            f"{frac(t['detected'][k], t['tasks'])} & {frac(a['detected'][k], n_all)} & "
            f"{ci(a['detected_wilson95'][k])} \\\\"
        )
    rq1 += [r"\bottomrule", r"\end{tabular}"]
    (out / "tab_rq1.tex").write_text("\n".join(rq1) + "\n")

    impact: dict[tuple[str, str], int] = defaultdict(int)
    for r in dev_rows:
        for cat, per_cur in r["impact_minor_units_once"].items():
            for cur, amt in per_cur.items():
                impact[(cat, cur)] += amt
    cats = sorted({c for c, _ in impact})
    curs = sorted({c for _, c in impact})
    rq5 = [
        r"\begin{tabular}{l" + "r" * len(curs) + "}",
        r"\toprule",
        "Category & " + " & ".join(curs) + r" \\",
        r"\midrule",
    ]
    efl = ["duplicate_charge", "overbilling", "underbilling", "revenue_leakage"]
    other = [c for c in cats if c not in efl]
    for i, group in enumerate(([c for c in efl if c in cats], other)):
        if i and group:
            rq5.append(r"\midrule")
        for cat in group:
            cells = [f"{impact.get((cat, cur), 0):,}" for cur in curs]
            label = cat.replace("_", " ") + (r"$^\dagger$" if cat not in efl else "")
            rq5.append(label + " & " + " & ".join(cells) + r" \\")
    rq5 += [r"\bottomrule", r"\end{tabular}"]
    (out / "tab_rq5.tex").write_text("\n".join(rq5) + "\n")
    print(json.dumps(macros, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
