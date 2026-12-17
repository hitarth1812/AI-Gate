"""0.5.3 round 2 (Part 3, performance budget): `bench/bench.py --against REF --budget 20` fails when a timed hook scenario is more than
20% slower than REF in BOTH median and p95 (one noisy statistic does not fail a shared CI runner), and still hard-fails when a
scenario makes more git calls or reads more blobs. Without --budget the gates are the strict ones of 0.5.x (unchanged)."""
import importlib.util

from conftest import ROOT

spec = importlib.util.spec_from_file_location("bench", ROOT / "bench" / "bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def row(med, p95, git=6, blobs=1):
    return {"median_ms": med, "p95_ms": p95, "counters": {"git_calls": git, "blobs_read": blobs}}


def res(old, new, name="B"):
    return {name: {"old": old, "new": new}}


def test_a_budget_fails_when_median_and_p95_are_both_over(monkeypatch):
    fails = bench.against_gates(res(row(100, 120), row(125, 150)), budget=20)
    assert fails and "B" in fails[0] and "20" in fails[0]


def test_a_budget_ignores_one_noisy_statistic():
    assert bench.against_gates(res(row(100, 120), row(125, 124)), budget=20) == []      # median up 25%, p95 +3%
    assert bench.against_gates(res(row(100, 120), row(104, 160)), budget=20) == []      # p95 up 33%, median +4%


def test_a_budget_passes_a_small_change():
    assert bench.against_gates(res(row(100, 120), row(112, 130)), budget=20) == []


def test_the_hard_counters_still_fail_under_a_budget():
    fails = bench.against_gates(res(row(100, 120), row(100, 120, git=7)), budget=20)
    assert fails and "git_calls rose from 6 to 7" in fails[0]


def test_the_startup_row_is_covered_and_informational_rows_are_not():
    assert bench.against_gates(res(row(100, 120), row(130, 160), "startup"), budget=20)
    assert bench.against_gates(res(row(100, 120), row(130, 160), "startup-direct"), budget=20) == []
    assert bench.against_gates(res(row(100, 120), row(130, 160), "G"), budget=20) == []      # G is informational


def test_without_a_budget_the_strict_gates_are_unchanged():
    assert bench.against_gates(res(row(100, 120), row(108, 125), "A"))                       # +8% > the 5% limit for A
    assert bench.against_gates(res(row(100, 120), row(108, 125), "A"), budget=20) == []      # inside a 20% budget


def integrity_run(old_median, new_median, a_new=100, **extra):
    """A run with row A and the paired A-integrity row (old and new build on the same repository)."""
    out = {"A": {"old": row(100, 110), "new": row(a_new, a_new + 10)},
           "A-integrity": {"old": row(old_median, old_median + 10), "new": row(new_median, new_median + 10)}}
    out.update(extra)
    return out


def test_the_integrity_row_may_cost_five_ms_over_the_old_build_on_the_same_repository_and_no_more():
    assert bench.against_gates(integrity_run(100, 105)) == []                            # exactly +5 ms
    fails = bench.against_gates(integrity_run(100, 105.5))
    assert len(fails) == 1 and "A-integrity" in fails[0] and "5 ms" in fails[0]
    assert bench.against_gates(integrity_run(100, 105.5), budget=20)                     # a budget never loosens the 5 ms
    assert bench.against_gates(integrity_run(100, 130), budget=20)


def test_the_integrity_row_is_not_compared_with_row_a_which_is_another_repository():
    assert bench.against_gates(integrity_run(300, 303, a_new=100)) == []                 # 200 ms above A, but +3 ms paired
    assert bench.against_gates(integrity_run(50, 56, a_new=100))                         # below A, but +6 ms paired: too slow
    assert bench.against_gates({"A-integrity": {"old": row(100, 110), "new": row(103, 112)}}) == []   # no A row needed


def test_the_integrity_rows_keep_the_hard_counters_but_cold_and_agent_are_recorded_only():
    fails = bench.against_gates({"A-integrity": {"old": row(100, 110), "new": row(101, 112, git=7)}})
    assert fails and "git_calls rose from 6 to 7" in fails[0]
    fails = bench.against_gates({"A-integrity": {"old": row(100, 110), "new": row(101, 112, blobs=2)}})
    assert fails and "blobs_read rose from 1 to 2" in fails[0]
    recorded = {"A-integrity-cold": {"old": row(100, 110), "new": row(500, 510, git=9)},
                "A-integrity-agent": {"old": row(100, 110), "new": row(500, 510)}}
    assert bench.against_gates(integrity_run(100, 101, **recorded)) == []
    assert set(bench.INTEGRITY_ROWS) == {"A-integrity", "A-integrity-cold", "A-integrity-agent"}
    assert not set(bench.INTEGRITY_ROWS) & set(bench.AGAINST_MEASURES)
