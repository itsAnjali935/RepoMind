"""CLI runner for executing RepoMind evaluation benchmarks against an indexed repository."""

import argparse
import json
import sys
from pathlib import Path

# Allow running directly as `python scripts/run_evaluation.py` from backend/
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal, init_db
from app.dependencies import get_container
from app.schemas import EvaluationCaseInput, EvaluationRunRequest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RepoMind retrieval & citation evaluation.")
    parser.add_argument("--repo-id", required=True, help="Indexed repository ID")
    parser.add_argument("--benchmark-json", default=None, help="Optional path to benchmark JSON")
    parser.add_argument("--top-k", type=int, default=8, help="Retrieval top-k")
    parser.add_argument("--llm-check", action="store_true", help="Include end-to-end LLM check")
    args = parser.parse_args()

    init_db()
    container = get_container()

    cases = None
    if args.benchmark_json:
        raw = json.loads(Path(args.benchmark_json).read_text(encoding="utf-8"))
        cases = [EvaluationCaseInput.model_validate(c) for c in raw.get("cases", [])]

    with SessionLocal() as db:
        result = container.evaluation_service.run_evaluation(
            db,
            EvaluationRunRequest(
                repository_id=args.repo_id,
                top_k=args.top_k,
                run_llm_quality_check=args.llm_check,
                cases=cases,
            ),
        )
        print(json.dumps(result.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
