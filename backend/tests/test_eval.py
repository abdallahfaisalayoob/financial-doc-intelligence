from app.eval.harness import run_eval


def test_eval_meets_quality_bar():
    report, rows = run_eval()
    assert report.n_docs >= 4
    # The deterministic slice should extract these clean samples accurately and
    # route the math-error doc to review (so STP is below 100%).
    assert report.doc_type_accuracy >= 0.9
    assert report.total_exact_match_rate >= 0.9
    assert report.field_prf.f1 >= 0.9
    assert report.stp_rate < 1.0
    assert any(r["review_status"] == "needs_review" for r in rows)
