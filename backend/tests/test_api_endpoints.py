"""End-to-end API tests using FastAPI TestClient."""

import json
from pathlib import Path


def _seed_indexed_repo(test_context: dict, sample_repo_dir: Path) -> str:
    client = test_context["client"]
    container = test_context["container"]
    SessionTesting = test_context["session_factory"]
    Repository = test_context["Repository"]

    create_resp = client.post(
        "/api/repositories",
        json={"url": "https://github.com/example/sample-app"},
    )
    assert create_resp.status_code == 201
    repo_id = create_resp.json()["id"]

    with SessionTesting() as db:
        repo = db.get(Repository, repo_id)
        assert repo is not None
        container.indexing_service.index_local_directory(
            db=db,
            repo=repo,
            local_path=sample_repo_dir,
            commit_sha="deadbeef1234",
        )
    return repo_id


def test_health_and_dependencies_endpoints(test_context: dict) -> None:
    client = test_context["client"]
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database_status"] == "connected"

    dep_res = client.get("/health/dependencies")
    assert dep_res.status_code == 200
    assert dep_res.json()["overall_status"] == "ok"


def test_repository_registration_validation_and_explorer(test_context: dict, sample_repo_dir: Path) -> None:
    client = test_context["client"]

    # Reject localhost/SSRF URL
    bad_res = client.post("/api/repositories", json={"url": "http://127.0.0.1/internal/repo"})
    assert bad_res.status_code == 422

    repo_id = _seed_indexed_repo(test_context, sample_repo_dir)

    repo_res = client.get(f"/api/repositories/{repo_id}")
    assert repo_res.status_code == 200
    assert repo_res.json()["indexed_files_count"] == 3
    assert repo_res.json()["indexed_chunks_count"] >= 3

    files_res = client.get(f"/api/repositories/{repo_id}/files")
    assert files_res.status_code == 200
    file_paths = [f["file_path"] for f in files_res.json()]
    assert "app/auth.py" in file_paths
    assert "app/orders.py" in file_paths

    detail_res = client.get(f"/api/repositories/{repo_id}/files/app/auth.py")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert "def verify_token" in detail["content"]
    assert any(ref["source_file"] == "app/orders.py" for ref in detail["related_references"])

    # Prevent path traversal
    trav_res = client.get(f"/api/repositories/{repo_id}/files/../../etc/passwd")
    assert trav_res.status_code in {404, 422}


def test_chat_qa_citation_verification_and_history(test_context: dict, sample_repo_dir: Path) -> None:
    client = test_context["client"]
    fake_llm = test_context["fake_llm"]
    repo_id = _seed_indexed_repo(test_context, sample_repo_dir)

    fake_llm.response_factory = lambda _p: json.dumps(
        {
            "answer": "`authenticate_request` delegates token checks to `verify_token`.",
            "confirmed_findings": ["authenticate_request calls verify_token"],
            "hypotheses": [],
            "citations": [
                {
                    "file_path": "app/auth.py",
                    "start_line": 4,
                    "end_line": 8,
                    "snippet": "def verify_token(token: str, secret: str) -> bool:",
                    "claim": "verify_token validates token and secret",
                }
            ],
            "insufficient_evidence": False,
            "uncertainty_reason": None,
        }
    )

    chat_res = client.post(
        "/api/chat",
        json={"repository_id": repo_id, "question": "Where is authentication implemented?"},
    )
    assert chat_res.status_code == 200
    payload = chat_res.json()
    assert payload["evidence_label"] == "strong_evidence"
    assert len(payload["citations"]) == 1
    assert payload["citations"][0]["verified"] is True
    assert payload["citations"][0]["file_path"] == "app/auth.py"

    hist_res = client.get(f"/api/chat/history?repository_id={repo_id}")
    assert hist_res.status_code == 200
    assert len(hist_res.json()) == 1


def test_bug_investigation_and_evaluation_endpoints(test_context: dict, sample_repo_dir: Path) -> None:
    client = test_context["client"]
    fake_llm = test_context["fake_llm"]
    repo_id = _seed_indexed_repo(test_context, sample_repo_dir)

    fake_llm.response_factory = lambda _p: json.dumps(
        {
            "root_cause_summary": "verify_token raises ValueError when secret or token is empty.",
            "answer": "In `app/auth.py`, `verify_token` raises `ValueError` on empty inputs.",
            "confirmed_findings": ["verify_token raises ValueError if not token or not secret"],
            "hypotheses": [
                {
                    "title": "Missing Bearer token in Authorization header",
                    "explanation": "If header is empty, token becomes empty string.",
                    "status": "inferred_hypothesis",
                    "supporting_files": ["app/auth.py"],
                }
            ],
            "diagnostic_steps": ["Inspect Authorization header value before authenticate_request."],
            "citations": [
                {
                    "file_path": "app/auth.py",
                    "start_line": 4,
                    "end_line": 8,
                    "snippet": "raise ValueError(\"Missing token or secret\")",
                    "claim": "Raises ValueError on missing token or secret",
                }
            ],
            "insufficient_evidence": False,
            "uncertainty_reason": None,
        }
    )

    inv_res = client.post(
        "/api/investigations",
        json={
            "repository_id": repo_id,
            "bug_description": "Order submission crashes with ValueError",
            "stack_trace": 'File "app/auth.py", line 7, in verify_token\nValueError: Missing token or secret',
        },
    )
    assert inv_res.status_code == 202
    inv_id = inv_res.json()["id"]

    # BackgroundTasks runs synchronously inside TestClient
    get_inv = client.get(f"/api/investigations/{inv_id}")
    assert get_inv.status_code == 200
    inv_data = get_inv.json()
    assert inv_data["status"] == "completed"
    assert "ValueError" in inv_data["root_cause_summary"]
    assert len(inv_data["citations"]) == 1

    # Evaluation starts empty ("Not evaluated") then runs cleanly
    empty_eval = client.get(f"/api/evaluation/results?repository_id={repo_id}")
    assert empty_eval.status_code == 200
    assert empty_eval.json() == []

    eval_res = client.post("/api/evaluation/run", json={"repository_id": repo_id, "top_k": 5})
    assert eval_res.status_code == 200
    eval_data = eval_res.json()
    assert eval_data["total_cases"] >= 3
    assert 0.0 <= eval_data["recall_at_k"] <= 1.0
    assert 0.0 <= eval_data["mrr"] <= 1.0
    assert eval_data["abstention_accuracy"] == 1.0
