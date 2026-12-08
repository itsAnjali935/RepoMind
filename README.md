# RepoMind — Agentic Codebase Intelligence & Bug Investigation System

RepoMind is a local-first, full-stack codebase intelligence and bug investigation workbench. It ingests public Python GitHub repositories, parses AST structures with line-level precision, indexes code into **Qdrant** (`BAAI/bge-small-en-v1.5`) and **BM25** (`rank-bm25`), orchestrates multi-step reasoning with **LangGraph** and **Ollama**, and deterministically verifies every source citation before presenting results in a developer-focused React dashboard.

---

## Architecture

```mermaid
flowchart LR
    UI["React + TypeScript + Monaco UI"] -->|REST / JSON| API["FastAPI Backend"]
    API --> SQLite["SQLite (Repos, Files, Chunks, History, Evals)"]
    API --> Ingest["Ingestion Pipeline (URL Validator, Git Clone, Python AST, Chunker)"]
    Ingest --> Emb["BAAI/bge-small-en-v1.5 (384-d)"]
    Emb --> Qdrant["Qdrant Vector DB"]
    Ingest --> BM25["rank-bm25 Keyword Index"]

    API --> Agent["LangGraph Agent Workflow"]
    Agent --> Hybrid["Hybrid Retriever (Dense + BM25 + RRF)"]
    Hybrid --> Qdrant
    Hybrid --> BM25
    Agent --> LLM["LLMProvider Interface -> Ollama"]
    Agent --> Verifier["Deterministic Evidence & Citation Verifier"]
    Verifier --> SQLite
```

### Core Capabilities

- **Secure Public Repository Ingestion**: Strict `https://github.com/<owner>/<repo>` validation rejecting private IPs, localhost, credentials in URLs, custom ports, and non-GitHub redirects. Shallow git clone with hooks disabled (`core.hooksPath` emptied) and zero execution of repository code.
- **Python AST Parsing & Line-Accurate Chunking**: Extracts functions, async functions, classes, methods, imports, and static call relationships (`statically_observed`) while keeping 1-based line numbers exact. Designed with an extensible `LanguageParser` registry for future JavaScript/TypeScript support.
- **Hybrid Retrieval (Dense + BM25 + RRF)**: Combines semantic similarity in Qdrant (`384`-dimensional `BAAI/bge-small-en-v1.5`, Cosine distance) with code-aware BM25 tokenization via Reciprocal Rank Fusion (`1 / (k + rank)`) and line-overlap deduplication.
- **LangGraph Investigation Workflow**:
  1. `classify_request`: Distinguishes general code, architecture, dependency, and bug investigation requests; extracts stack-trace file/symbol hints.
  2. `retrieve_code`: Executes repository- and commit-SHA-scoped hybrid retrieval.
  3. `analyze_dependencies`: Separates statically observed AST call edges from import-level inferred links.
  4. `formulate_hypotheses`: Grounds bug investigation leads from stack trace frames and retrieved symbols.
  5. `generate_answer`: Calls local Ollama through the `LLMProvider` interface, isolating repo code inside `<untrusted_repository_code>` tags.
  6. `verify_evidence`: Deterministically checks cited file existence, line-range bounds, and snippet overlap against indexed files.
  7. `route_after_verification`: Allows at most 2 retrieval attempts before returning a clear uncertainty notice when evidence is insufficient.
- **Reproducible Evaluation**: Computes `Recall@k`, `MRR`, deterministic citation validity rate, and out-of-scope abstention accuracy without fabricated metrics.

---

## Project Structure

```text
RepoMind/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routes (health, repositories, chat, investigations, evaluation, settings)
│   │   ├── agent/          # LangGraph state, nodes, prompts, deterministic verifier
│   │   ├── evaluation/     # Recall@k, MRR, sample_benchmark.json, evaluation runner
│   │   ├── ingestion/      # URL SSRF validator, git loader, file filter, AST parser, chunker
│   │   ├── retrieval/      # BGE embeddings, Qdrant adapter, BM25, RRF hybrid search
│   │   ├── services/       # Repository, indexing, chat/investigation, and LLM provider services
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── dependencies.py
│   │   ├── exceptions.py
│   │   ├── main.py
│   │   ├── models.py
│   │   └── schemas.py
│   ├── scripts/
│   │   └── run_evaluation.py
│   ├── tests/
│   ├── .env.example
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/     # Layout, CodeViewerModal (Monaco), EvidenceBadge, UI primitives
│   │   ├── context/        # RepoContext
│   │   ├── lib/            # Typed API client & utilities
│   │   ├── pages/          # Overview, Ask Codebase, Bug Investigator, Explorer, Evaluation, Settings
│   │   └── types/
│   ├── .env.example
│   ├── Dockerfile
│   ├── nginx.conf
│   └── package.json
├── .github/workflows/ci.yml
└── docker-compose.yml
```

---

## Local Development Setup

### Prerequisites

- **Python 3.11+** (tested on Python 3.12)
- **Node.js 20+** and **npm**
- **Git**
- **Docker** (for Qdrant)
- **Ollama** (for local LLM inference, no paid API keys required)

### 1. Start Qdrant

```bash
docker compose up -d qdrant
```

### 2. Start Ollama & Pull Default Model

Install Ollama from [ollama.com](https://ollama.com), then run:

```bash
ollama serve
ollama pull qwen2.5-coder:3b
```

*(You can override `OLLAMA_MODEL` in `backend/.env` or from the Settings page.)*

### 3. Start the FastAPI Backend

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

> Note: On first indexing or query, `sentence-transformers` will download `BAAI/bge-small-en-v1.5` (~130 MB) to your local HuggingFace cache.

### 4. Start the React Frontend

```bash
cd frontend
npm install
cp .env.example .env   # On Windows PowerShell: Copy-Item .env.example .env
npm run dev
```

Open `http://localhost:5173`.

### Full Stack via Docker Compose

If Ollama is running on your host (`ollama serve`), you can launch Qdrant, Backend, and Frontend together:

```bash
docker compose up --build
```

Then open `http://localhost:3000`.

---

## Environment Variables

### Backend (`backend/.env.example`)

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/repomind.db` | SQLite metadata & history store |
| `REPOS_WORKSPACE_DIR` | `./data/repos` | Cloned repository workspace |
| `QDRANT_URL` | `http://localhost:6333` | Qdrant HTTP endpoint |
| `QDRANT_COLLECTION_NAME` | `repomind_chunks` | Qdrant collection (384-d, Cosine) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama HTTP endpoint |
| `OLLAMA_MODEL` | `qwen2.5-coder:3b` | Default local instruction/code model |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | SentenceTransformer embedding model |
| `EMBEDDING_DIMENSION` | `384` | Vector dimension matching BGE-small |
| `RETRIEVAL_TOP_K` | `8` | Final hybrid results passed to agent |
| `RRF_K` | `60` | Reciprocal Rank Fusion constant |
| `MAX_REPO_SIZE_MB` | `50` | Maximum working-tree size per repo |
| `MAX_FILES_PER_REPO` | `1000` | Maximum indexed files per repo |
| `AGENT_MAX_RETRIEVAL_ATTEMPTS` | `2` | Max LangGraph retrieval retries |

### Frontend (`frontend/.env.example`)

| Variable | Default | Description |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | Backend API base URL (Vite proxy handles `/api` in dev) |

---

## API Reference & Examples

OpenAPI docs are served automatically at `http://localhost:8000/docs`.

### Endpoints

- `GET /health` — Application health and database/Qdrant/Ollama summary.
- `GET /health/dependencies` — Detailed Qdrant, Ollama, and embedding diagnostics with setup hints.
- `POST /api/repositories` — Register a validated public GitHub HTTPS URL.
- `POST /api/repositories/{repo_id}/index` — Trigger background cloning, AST parsing, and indexing.
- `GET /api/repositories` — List registered repositories and live stats.
- `GET /api/repositories/{repo_id}` — Repository details and indexing metrics.
- `GET /api/repositories/{repo_id}/files` — List indexed files and AST symbol metadata.
- `GET /api/repositories/{repo_id}/files/{file_path}` — Source content, symbols, calls, and cross-file references.
- `POST /api/chat` — Run LangGraph Q&A over an indexed repository.
- `GET /api/chat/history` — Recent persisted queries.
- `POST /api/investigations` — Start an asynchronous bug investigation.
- `GET /api/investigations/{investigation_id}` — Poll investigation status and structured report.
- `POST /api/evaluation/run` — Execute benchmark evaluation and persist metrics.
- `GET /api/evaluation/results` — Retrieve stored evaluation runs.
- `GET /api/settings` / `PATCH /api/settings` — Inspect or update runtime retrieval parameters.

### Example Requests

**Register and index a repository:**
```bash
curl -X POST http://localhost:8000/api/repositories \
  -H "Content-Type: application/json" \
  -d '{"url": "https://github.com/pallets/click"}'

curl -X POST http://localhost:8000/api/repositories/<repo_id>/index
```

**Ask a codebase question:**
```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{
    "repository_id": "<repo_id>",
    "question": "Where are CLI options parsed and validated?"
  }'
```

**Start a bug investigation:**
```bash
curl -X POST http://localhost:8000/api/investigations \
  -H "Content-Type: application/json" \
  -d '{
    "repository_id": "<repo_id>",
    "bug_description": "Command raises BadParameter when default value is None",
    "stack_trace": "File \"src/click/core.py\", line 2200, in type_cast_value\nclick.exceptions.BadParameter"
  }'
```

---

## Evaluation Methodology

1. **Benchmark Schema (`backend/app/evaluation/sample_benchmark.json`)**: Each test case defines `question`, `expected_source_file`, optional `expected_line_range`, `expected_answer_facts`, and `sufficient_evidence_exists` (`true` or `false` for abstention checks).
2. **Metrics Computed**:
   - **Recall@k**: Fraction of positive cases where the expected file (and line range when specified) appears in the top-`k` hybrid results.
   - **MRR (Mean Reciprocal Rank)**: Mean of `1 / rank` for the first matching chunk.
   - **Citation Validity Rate**: Deterministic verification that retrieved snippets match actual repository file paths and line bounds.
   - **Abstention Accuracy**: Whether negative/out-of-scope probes correctly avoid false-positive grounding.
3. **CLI Execution**:
   ```bash
   cd backend
   python scripts/run_evaluation.py --repo-id <repo_id> --top-k 8
   ```

---

## Testing

```bash
cd backend
pytest -v
ruff check app tests

cd ../frontend
npm run lint
npm run build
```

---

## Known Limitations & Future Improvements

- **Language Scope**: Currently parses Python files via `ast` and indexes documentation/config files as windowed chunks; JavaScript/TypeScript Tree-sitter parsers can be added via `get_parser_for_language()` in `app/ingestion/python_parser.py`.
- **Static vs. Dynamic Call Resolution**: Python `ast` captures syntactic call names (`statically_observed`), which cannot resolve dynamic dispatch, decorators, or runtime monkey-patching without execution.
- **Semantic Entailment**: Deterministic verification validates file existence, line bounds, and lexical snippet overlap; deep semantic entailment between a natural-language claim and code behavior remains an LLM-assisted judgment and is explicitly labeled as such.
- **Future Enhancements**:
  - Tree-sitter grammars for TypeScript, JavaScript, and Go.
  - Token-by-token SSE streaming for `/api/chat`.
  - Background job queue (e.g., Celery/ARQ) for multi-worker production deployments.

## 👩‍💻 Developed By

**Anjali Kumari**
