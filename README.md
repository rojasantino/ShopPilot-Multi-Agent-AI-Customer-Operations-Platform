# ShopPilot — Multi-Agent AI Customer Operations Platform

Python · FastAPI · Pydantic · LangGraph · PostgreSQL + pgvector · Redis · Streamlit · Docker

A supervisor agent routes customer messages to specialist agents (**order, returns, product, policy/RAG**), a reviewer
checks every reply, and refunds are **never issued by the AI**: agents only create a *pending* request that a human approves.

> Works with **no API key** (rule-based intent + template replies). Add OpenAI or Ollama to improve wording.

## Quick start (Docker)
```bash
cp .env.example .env
make up                       # = docker compose up --build -d
```
| Service | URL |
|---|---|
| Streamlit UI | http://localhost:8501 |
| API docs (Swagger) | http://localhost:8000/docs |
| Health / readiness | `/health`, `/ready` |

First start creates the tables, the HNSW vector index, seeds demo data and ingests the policy documents.

### Try this
1. Sign in as `CUST-001` and send: *"My order is late, and one item is damaged. Can you check the order and tell me if I can return it?"*
   → order looked up, eligibility checked, **no side effect** (it was a question).
2. Send: *"Yes, please start the return for the earbuds, they are damaged"* → a **pending** refund request is created.
3. Open **Approvals** → approve/reject as staff.
4. Open **Vector Explorer** → see the vector table and run a semantic search.
5. Open **Evaluation** → upload labelled messages (or use the built-in / harder sample set) and see
   **TP · FP · TN · FN** cards, precision / recall / F1, a confusion matrix per intent and every miss.

## Run without Docker
```bash
make setup && source .venv/bin/activate
docker compose up -d db redis                       # only the data stores
cd backend && uvicorn app.main:app --reload         # API  :8000
cd frontend && API_URL=http://localhost:8000 streamlit run app.py   # UI :8501
```

## Project structure
```
shoppilot/
├── docker-compose.yml        db (pgvector) · redis · api · ui
├── render.yaml               Render Blueprint (Postgres + API + UI)
├── Makefile                  make up | test | test-int | lint | eval | psql
├── .env.example
├── .github/workflows/ci.yml  lint + tests (real pgvector) + docker build
├── backend/                  FastAPI service
│   ├── Dockerfile · requirements*.txt · pyproject.toml
│   ├── app/
│   │   ├── main.py           app factory, request-id middleware, bootstrap
│   │   ├── core/             config (pydantic-settings), logging, API-key auth
│   │   ├── api/              deps.py (DI) · routes/{chat,admin,health}.py
│   │   ├── schemas/          Pydantic request/response models
│   │   ├── agents/           state · intent · nodes (agents) · composer · reviewer · graph (LangGraph)
│   │   ├── services/         llm · embeddings · chunker · rag · cache (Redis) · return_policy · routing_eval
│   │   ├── repositories/     orders · products · approvals · audit · knowledge (pgvector)
│   │   └── db/               models · session · bootstrap (schema, seed, ingest)
│   ├── data/policies/        fictional policy documents (RAG source)
│   ├── evals/                routing_cases.jsonl · run_routing_eval.py
│   └── tests/                unit + integration/test_pgvector.py
├── frontend/                 Streamlit: app.py (chat) · pages/{Approvals,Vector_Explorer,Evaluation} · samples/
└── docs/                     ARCHITECTURE · VECTORDB · PRODUCTION · MICROSERVICES · RESOURCES
```

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/chat` | Run the multi-agent workflow |
| GET | `/v1/customers/{id}/orders` | Orders for the UI |
| GET | `/v1/approvals?status=pending` | Approval queue |
| POST | `/v1/approvals/{id}/decision` | Human approve / reject |
| GET | `/v1/admin/knowledge` | Rows of the vector table |
| POST | `/v1/admin/knowledge/search` | Semantic search with similarity scores |
| POST | `/v1/eval/routing` | Score routing on uploaded cases (empty body = built-in set): TP/FP/TN/FN + metrics |
| GET | `/v1/eval/routing/cases` | The built-in labelled set |

All `/v1` routes need header `X-API-Key`. Example:
```bash
curl -s localhost:8000/v1/chat -H 'X-API-Key: change-me-dev-key' -H 'Content-Type: application/json' \
  -d '{"customer_id":"CUST-001","message":"Do you have running shoes in stock?"}'
```

## Configuration (`.env`)
| Variable | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `rules` | `rules` \| `openai` \| `ollama` |
| `EMBEDDING_PROVIDER` | `hash` | `sentence-transformers` for real semantic search (see docs/VECTORDB.md) |
| `DATABASE_URL`, `REDIS_URL` | local | compose overrides the hosts |
| `API_KEY` | dev value | **change it** |
| `RETURN_WINDOW_DAYS` | 30 | business rule |
| `AUTO_BOOTSTRAP` | true | set false in production (use migrations) |

Real embeddings in Docker: `API_REQUIREMENTS=requirements-ml.txt EMBEDDING_PROVIDER=sentence-transformers make up`.
Local LLM: `ollama pull llama3.1` then `LLM_PROVIDER=ollama LLM_MODEL=llama3.1`.

## Testing & evaluation
```bash
make test        # fast unit tests (SQLite + fake RAG, no Docker)
make test-int    # 5 tests against real pgvector (retrieval accuracy, index, dimension)
make eval        # routing TP/FP/TN/FN, precision/recall/F1 on evals/routing_cases.jsonl
cd backend && python -m evals.run_routing_eval path/to/cases.jsonl   # any labelled file
```
Routing is scored **one-vs-rest per intent**: every message gets exactly one of TP / FP / TN / FN for each of the
4 intents, so the four counts always add up to `cases × 4`. The CLI, `POST /v1/eval/routing` and the Streamlit
**Evaluation** page share one implementation (`app/services/routing_eval.py`), so they always agree.

Current results: 32 unit tests pass. The built-in 26 cases score **100 % exact match** (the former miss, an order ID
without the word "order", is fixed). The harder `frontend/samples/routing_cases_sample.jsonl` scores **56 %**
and shows the real limits of the keyword rules (synonyms like "parcel", "exchange", "cash on delivery"). Both sets are
small and self-written: treat them as regression guards, not benchmarks.

### Evaluation page
* **Data:** built-in set, the harder sample, or **upload** `.jsonl` / `.json` / `.csv` (`message`, `intents`;
  in CSV separate several intents with `;`). Download the sample file from the sidebar to see the format.
* **Cards:** TP, FP, TN, FN, plus exact match, label accuracy, micro precision / recall / F1. They follow the intent filter.
* **Charts:** outcome bars per intent, a 2×2 confusion matrix per intent, precision / recall / F1, expected-vs-predicted heatmap.
* **Expand / full screen:** every chart has an **⤢ Expand** button (large dialog) and Streamlit's own full-screen icon
  (hover the chart, top-right). **Wide view** in the sidebar puts one chart per row.
* **Tables:** per-intent metrics, case results (misses only by default), CSV / JSON download.

## Status & honesty notes
* Tested directly in a sandbox with real PostgreSQL 16 + pgvector 0.6, FastAPI, LangGraph and Streamlit.
* **Not exercised there:** the Docker images / `docker compose` (no Docker in the sandbox), Redis server (the code falls back to
  in-memory if Redis is unreachable), and live OpenAI/Ollama calls (the rule-based path is what was tested).
* MVP security: shared API key and client-supplied `customer_id`. See **docs/PRODUCTION.md** before exposing this anywhere.

## Deploy to Render
`render.yaml` is a Render Blueprint: a free Postgres (pgvector), the API and the Streamlit UI, all built from the
Dockerfiles.
1. Render dashboard → **New → Blueprint** → connect this GitHub repo → **Apply**.
2. Wait for `shoppilot-api` and `shoppilot-ui` to go live (the first API start creates tables, the vector index and demo data).
3. Open the `shoppilot-ui` URL. If the API did not get `https://shoppilot-api.onrender.com`, set the UI's `API_URL`
   env var to the API's real URL.

Notes: `API_KEY` is generated and shared with the UI automatically. Free instances sleep after ~15 min idle, so the
first request can take ~1 minute; free Postgres expires after 30 days. Redis is optional (in-memory fallback).
Every push to `main` redeploys.

## More
* Architecture & workflows → `docs/ARCHITECTURE.md`
* Vector DB explained (with Tamil section) → `docs/VECTORDB.md`
* Production steps → `docs/PRODUCTION.md` · Microservices → `docs/MICROSERVICES.md` · Links → `docs/RESOURCES.md`
