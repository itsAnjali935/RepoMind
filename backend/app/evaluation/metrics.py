"""Retrieval and verification evaluation metrics: Recall@k, MRR, citation validity, abstention."""

import re


def ranges_overlap(start_a: int, end_a: int, start_b: int, end_b: int) -> bool:
    return max(start_a, start_b) <= min(end_a, end_b)


def compute_case_reciprocal_rank(
    retrieved_items: list[tuple[str, int, int]],
    expected_file: str | None,
    expected_line_range: list[int] | None = None,
) -> tuple[bool, float]:
    """Compute (hit_at_k, reciprocal_rank) for a single retrieval query."""
    if not expected_file:
        return False, 0.0

    norm_expected = expected_file.strip().lstrip("./").replace("\\", "/")
    exp_start = expected_line_range[0] if expected_line_range and len(expected_line_range) == 2 else None
    exp_end = expected_line_range[1] if expected_line_range and len(expected_line_range) == 2 else None

    for rank, (file_path, start_line, end_line) in enumerate(retrieved_items, start=1):
        norm_got = file_path.strip().lstrip("./").replace("\\", "/")
        if norm_got != norm_expected:
            continue
        if exp_start is not None and exp_end is not None:
            if not ranges_overlap(start_line, end_line, exp_start, exp_end):
                continue
        return True, 1.0 / rank

    return False, 0.0


def compute_recall_at_k(hits: list[bool]) -> float:
    if not hits:
        return 0.0
    return round(sum(1 for h in hits if h) / len(hits), 4)


def compute_mrr(reciprocal_ranks: list[float]) -> float:
    if not reciprocal_ranks:
        return 0.0
    return round(sum(reciprocal_ranks) / len(reciprocal_ranks), 4)


def compute_fact_coverage(answer: str, expected_facts: list[str]) -> float | None:
    if not expected_facts:
        return None
    lower_answer = answer.lower()
    matched = 0
    for fact in expected_facts:
        tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9_]+", fact) if len(t) >= 3]
        if not tokens:
            continue
        present = sum(1 for t in tokens if t in lower_answer)
        if present / len(tokens) >= 0.5:
            matched += 1
    return round(matched / len(expected_facts), 4)
