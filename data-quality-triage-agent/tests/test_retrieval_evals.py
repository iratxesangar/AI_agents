import json

from evals import run_retrieval_evals as runner


def test_development_and_holdout_are_disjoint():
    suite = json.loads(runner.CASES_PATH.read_text(encoding="utf-8"))
    development = {case["id"] for case in suite["development"]}
    holdout = {case["id"] for case in suite["holdout"]}

    assert (len(development), len(holdout)) == (10, 6)
    assert development.isdisjoint(holdout)


def test_development_split_meets_targets_and_writes_traces(tmp_path):
    report = runner.run_suite("development", results_dir=tmp_path)

    assert report["metrics"]["case_pass_rate_pct"] == 100.0
    assert report["metrics"]["recall_at_3_pct"] >= runner.MIN_RECALL_AT_3_PCT
    traces = tmp_path / "retrieval_traces" / report["run_id"]
    assert len(list(traces.glob("*.json"))) == 10
