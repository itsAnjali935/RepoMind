"""Unit tests for evaluation metrics (Recall@k, MRR, fact coverage)."""

from app.evaluation.metrics import (
    compute_case_reciprocal_rank,
    compute_fact_coverage,
    compute_mrr,
    compute_recall_at_k,
)


def test_reciprocal_rank_with_file_and_line_range() -> None:
    retrieved = [
        ("app/other.py", 1, 10),
        ("app/auth.py", 4, 15),
        ("app/orders.py", 1, 20),
    ]
    hit, rr = compute_case_reciprocal_rank(retrieved, "app/auth.py", [10, 12])
    assert hit is True
    assert rr == 0.5

    miss, rr_miss = compute_case_reciprocal_rank(retrieved, "app/auth.py", [100, 120])
    assert miss is False
    assert rr_miss == 0.0


def test_recall_mrr_and_fact_coverage() -> None:
    assert compute_recall_at_k([True, False, True, True]) == 0.75
    assert compute_mrr([1.0, 0.5, 0.0]) == 0.5
    cov = compute_fact_coverage("Session.request calls prepare_request and send.", ["Session.request", "prepare_request", "missing_token"])
    assert cov == round(2 / 3, 4)
