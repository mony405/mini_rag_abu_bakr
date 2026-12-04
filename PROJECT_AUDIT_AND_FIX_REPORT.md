# Mini RAG Project — Comprehensive Audit and Fix Report

**Branch:** `tut-12`  
**Date:** 2026-12-04  

---

## 1. Executive Summary

- **Status before audit:** The project could start against PostgreSQL/PGVector with partial uncommitted edits on `tut-12`, but multiple endpoints and workflows failed or crashed at runtime: `GET /api/v1/nlp/index/info/{project_id}` crashed with HTTP `500` (`UndefinedTableError`) before indexing; `POST /api/v1/data/upload/{project_id}` returned the numeric `asset_id` as `file_id` while `POST /api/v1/data/process/{project_id}` looked up `asset_name`; empty chunks were stored and broke embedding calls (`500`); re-pushing vectors created duplicate rows; Cohere embedded search queries as `search_document` instead of `search_query` and truncated long RAG prompts; LLM API failures (such as expired OpenAI credentials or Ollama repeat-limit errors) were swallowed as `None` and surfaced as HTTP `400`; `QdrantDBProvider` and `VectorDBProviderFactory` had async/constructor bugs; and `Settings` rejected omitted optional fields such as `OPENAI_API_KEY`.
- **Status after fixes:** All **7 registered API endpoints** and the **complete RAG workflow** (TXT and PDF upload -> extraction & chunking -> PostgreSQL storage -> Cohere embeddings -> PGVector indexing -> semantic search -> RAG prompt construction -> Cohere answer generation) pass end-to-end.
- **Test summary:** **43 / 43 automated tests pass** (`RUN_LIVE_TESTS=1 .venv/bin/python -m pytest -v`), comprising 21 unit tests, 20 PostgreSQL/PGVector integration tests (with deterministic fake LLM clients), and 2 live Cohere + PGVector + Uvicorn end-to-end tests.

---

## 2. Complete Endpoint Inventory

| Endpoint | Method | Purpose | Test Status | Notes |
|---|---|---|---|---|
| `/api/v1/` | `GET` | Health / app metadata check | Passed (Unit/Integration + Live) | Returns `app_name` and `app_version`. |
| `/api/v1/data/upload/{project_id}` | `POST` | Upload TXT or PDF document | Passed (Integration + Live) | Validates MIME type & size; saves file and `Asset` record; returns `file_id` (`asset_name`) and `asset_id`. |
| `/api/v1/data/process/{project_id}` | `POST` | Extract & chunk uploaded files | Passed (Integration + Live) | Supports single `file_id` or all project files, `do_reset=1`, skips empty files cleanly. |
| `/api/v1/nlp/index/push/{project_id}` | `POST` | Embed chunks & push to vector DB | Passed (Integration + Live) | Paginates chunks deterministically (`ORDER BY chunk_id`), uses real `chunk_id`, prevents duplicates, maps LLM errors to `502`/`503`. |
| `/api/v1/nlp/index/info/{project_id}` | `GET` | Inspect vector collection info | Passed (Integration + Live) | Returns `400` (`vectordb_collection_not_found`) before first push instead of `500`; `200` with `collection_info` after push. |
| `/api/v1/nlp/index/search/{project_id}` | `POST` | Semantic vector similarity search | Passed (Integration + Live) | Validates non-empty `text` and `limit >= 1` (`422` otherwise); embeds query with `search_query`; maps LLM errors to `502`/`503`. |
| `/api/v1/nlp/index/answer/{project_id}` | `POST` | Retrieve context & generate RAG answer | Passed (Integration + Live) | Retrieves chunks, builds prompt via `TemplateParser`, generates answer via Cohere/OpenAI, maps LLM errors to `502`/`503`. |

---

## 3. Bugs Discovered, Root Causes, and Exact Fixes

### Bug 1: `GET /api/v1/nlp/index/info/{project_id}` crashed with HTTP 500 before indexing
- **Location:** `src/stores/vectordb/providers/PGVectorProvider.py` (`get_collection_info`), `src/routes/nlp.py` (`get_project_info`), `src/models/enums/ResponseEnums.py` (`ResponseSignal`).
- **Root cause:** `PGVectorProvider.get_collection_info` ran `SELECT COUNT(*) FROM {collection_name}` without checking whether the table existed yet, raising `asyncpg.exceptions.UndefinedTableError`.
- **Impact:** Calling `/api/v1/nlp/index/info/{project_id}` on a new or reset project returned `500 Internal Server Error`.
- **Fix:** Added an `is_collection_existed` check in `PGVectorProvider.get_collection_info` returning `None` when absent; updated `get_project_info` in `src/routes/nlp.py` to return HTTP `400` with `ResponseSignal.VECTORDB_COLLECTION_NOT_FOUND.value` when `None`, and `ResponseSignal.VECTORDB_COLLECTION_RETRIEVED.value` with `"collection_info"` when present.

### Bug 2: `upload` returned numeric `asset_id` as `file_id`, breaking `process`
- **Location:** `src/routes/data.py` (`upload_data`).
- **Root cause:** `upload_data` returned `"file_id": str(asset_record.asset_id)`, whereas `process_endpoint` queries `AssetModel.get_asset_record(asset_project_id=..., asset_name=process_request.file_id)`.
- **Impact:** Passing the `file_id` returned by `/upload` into `/process` always failed with `400 {"signal": "no_file_found_with_this_id"}`.
- **Fix:** Changed `upload_data` to return `"file_id": asset_record.asset_name` and `"asset_id": asset_record.asset_id`.

### Bug 3: Empty trailing chunks stored in PostgreSQL crashed vector indexing
- **Location:** `src/controllers/ProcessController.py` (`process_simpler_splitter`), `src/routes/data.py` (`process_endpoint`).
- **Root cause:** `if len(current_chunk) >= 0:` was always `True`, appending an empty `Document(page_content="")` whenever a document was empty or ended right at `chunk_size`. Sending `""` to the embedding API caused an upstream `400` (`500` in FastAPI).
- **Fix:** Changed the condition to `if len(current_chunk.strip()) > 0:`, skipped files yielding zero chunks in `process_endpoint` (`continue`), and returned `400` (`PROCESSING_FAILED`) if `no_files == 0`.

### Bug 4: Re-pushing chunks (`do_reset=0`) created duplicate vectors in PGVector
- **Location:** `src/stores/vectordb/providers/PGVectorProvider.py` (`insert_one`, `insert_many`).
- **Root cause:** `insert_one` and `insert_many` ran `INSERT INTO {collection_name} ...` without deleting existing rows for the same `chunk_id`.
- **Impact:** Re-running `/api/v1/nlp/index/push/{project_id}` with `do_reset=0` doubled vector rows and caused duplicate search results.
- **Fix:** Added `DELETE FROM {collection_name} WHERE chunk_id = :chunk_id` (in `insert_one`) and `WHERE chunk_id = ANY(:chunk_ids)` (in `insert_many`) inside the same transaction before inserting.

### Bug 5: Unstable chunk pagination during indexing
- **Location:** `src/models/ChunkModel.py` (`get_project_chunks`).
- **Root cause:** `OFFSET ... LIMIT ...` was executed without an `ORDER BY` clause.
- **Impact:** Multi-page indexing (`> 50` chunks) could skip or duplicate chunks across pages.
- **Fix:** Added `.order_by(DataChunk.chunk_id)` to `get_project_chunks`, and fixed `session.excute` typo in `get_chunk` (`session.execute`).

### Bug 6: Missing request validation on `/search`, `/answer`, and `/process`
- **Location:** `src/routes/schemas/nlp.py` (`SearchRequest`), `src/routes/schemas/data.py` (`ProcessRequest`), `src/controllers/DataController.py` (`validate_uploaded_file`).
- **Root cause:** `SearchRequest` allowed empty `text=""` and negative `limit=-1` (causing `LIMIT must not be negative` `500` in PostgreSQL). `ProcessRequest` allowed `chunk_size <= 0` and `overlap_size < 0`. `DataController.validate_uploaded_file` compared `file.size > ...` without checking `file.size is not None`.
- **Fix:** Added `Field(..., min_length=1)` and `Field(default=5, ge=1)` on `SearchRequest`; `Field(default=100, ge=1)` and `Field(default=20, ge=0)` on `ProcessRequest`; and `file.size is not None` guard in `DataController`.

### Bug 7: Cohere query embedding type mismatch and RAG prompt truncation
- **Location:** `src/stores/llm/providers/CoHereProvider.py` (`embed_text`, `generate_text`).
- **Root cause:** `embed_text` compared `document_type == DocumentTypeEnum.QUERY` (a `str` against an `Enum` member, always `False`) and passed `CoHereEnums.DOCUMENT` (`Enum`) instead of `.value`. Additionally, `generate_text` passed `message=self.process_text(prompt)`, truncating full RAG prompts (chunks + footer question) at `default_input_max_characters` (1024 chars).
- **Impact:** Search queries were embedded with `search_document` instead of `search_query` (degrading similarity scores), and RAG questions were truncated when retrieved context exceeded ~900 chars.
- **Fix:** Compared `document_type == DocumentTypeEnum.QUERY.value` and used `CoHereEnums.QUERY.value` / `CoHereEnums.DOCUMENT.value`. Passed raw `prompt` to `self.client.chat(message=prompt, ...)` in `generate_text` (matching `OpenAIProvider.generate_text`).

### Bug 8: LLM provider exceptions swallowed as `None`, returning HTTP 400
- **Location:** `src/stores/llm/LLMErrors.py` (new), `src/stores/llm/providers/CoHereProvider.py`, `src/stores/llm/providers/OpenAIProvider.py`, `src/controllers/NLPController.py`, `src/routes/nlp.py`.
- **Root cause:** External SDK exceptions (invalid API keys, rate limits, connection failures, upstream 500s) were either uncaught (`500`) or caught and converted to `None`, making `/push`, `/search`, and `/answer` return `400 Bad Request`.
- **Fix:** Added `LLMProviderError` (`LLMAuthenticationError` -> `502`, `LLMRateLimitError` -> `503`, `LLMUnavailableError` -> `503`, `LLMUpstreamError` -> `502`), mapped Cohere and OpenAI SDK exceptions in both providers, and caught `LLMProviderError` in `src/routes/nlp.py` to return the appropriate `502`/`503` status with `"signal"` and `"error"` (never logging or exposing API keys). Also checked `vectors` length in `NLPController.index_into_vector_db`.

### Bug 9: `Settings` validation failed when `OPENAI_API_KEY` or optional fields were omitted
- **Location:** `src/helpers/config.py`, `src/main.py`, `.env_example`.
- **Root cause:** `Settings` declared `OPENAI_API_KEY: str` twice (required on line 7, `= None` on line 22) and used `str = None` / `int = None` without `Optional[...]`, which Pydantic v2 rejects when `None` is passed. `.env_example` also had `FILE_ALLOWED_TYPE` (missing `S`), an unclosed quote on `DEFAULT_LANG`, and missing `VECTOR_DB_PGVEC_INDEX_THRESHOLD`.
- **Fix:** Removed the duplicate `OPENAI_API_KEY: str`, annotated optional fields with `Optional[...]`, defaulted `VECTOR_DB_PATH: str = "qdrant_db"`, added explicit backend checks in `src/main.py` lifespan, and updated `.env_example`.

### Bug 10: `PGVectorProvider` minor query bugs (`DOT` ops & `list_all_collection`)
- **Location:** `src/stores/vectordb/VectorDBEnums.py`, `src/stores/vectordb/providers/PGVectorProvider.py`.
- **Root cause:** `PgVectorDistanceMethodEnums.DOT` was `"vector_l2_ops"` instead of `"vector_ip_ops"`. `PGVectorProvider.list_all_collection` queried `tablename LIKE 'pgvector'` without `%` and did not match `collection_%` tables created by `NLPController`.
- **Fix:** Updated `DOT` to `"vector_ip_ops"` and `list_all_collection` to query `{"prefix": "collection_%"}`.

### Bug 11: `QdrantDBProvider`, `VectorDBProviderFactory`, `ProjectModel`, and `TemplateParser` bugs
- **Location:** `src/stores/vectordb/providers/QdrantDBProvider.py`, `src/stores/vectordb/VectorDBProviderFactory.py`, `src/models/ProjectModel.py`, `src/stores/llm/templates/template_parser.py`.
- **Root cause:**
  - `VectorDBProviderFactory.create("QDRANT")` passed `qdrant_db_client=` instead of `db_client=` (`TypeError`).
  - `QdrantDBProvider` missed `await` on `is_collection_existed` / `delete_collection`, called removed `upload_records()` in `insert_one`, and raised on missing collections in `get_collection_info` / `search_by_vector`.
  - `ProjectModel.get_all_projects` chained `.scalars().all()` directly onto an unawaited coroutine.
  - `TemplateParser.set_language(None)` continued into `os.path.join(..., None)` (`TypeError`), and `TemplateParser.get` fallback re-checked `self.language` instead of `self.default_language`.
- **Fix:** Fixed all four components so Qdrant, pagination, and template fallback work cleanly.

### Bug 12: Test cleanup FK violation & hanging background Uvicorn test management
- **Location:** `tests/conftest.py`, `pytest.ini`.
- **Root cause:** `cleanup_project` hardcoded `collection_{SETTINGS.EMBEDDING_MODEL_SIZE}_{project_id}` instead of discovering actual `collection_%_{project_id}` tables in `pg_tables`, causing `ForeignKeyViolationError` when a test used another dimension. Live shell verification used `kill -INT $PID; wait $PID`, which hung because non-interactive bash background jobs ignore `SIGINT`. Running `pytest` without `pytest.ini` also scanned `docker/mongodb/journal` (`PermissionError`).
- **Fix:** Updated `cleanup_project` to query `pg_tables` for all `collection_%_{project_id}` tables and drop them before deleting `chunks`, `assets`, `projects`, and files; added `run_live_server()` using `subprocess.Popen` + `SIGTERM` (`proc.terminate()`) + bounded `proc.wait(timeout=10)` in `finally`; added `pytest.ini` (`testpaths = tests`).

---

## 4. Provider Architecture Before and After Migration

- **Before:** Configured for OpenAI embeddings (`text-embedding-3-small`, 1536 dimensions — failing with `401 expired_secret_key`) and Ollama (`qwen2.5:3b` via `OPENAI_API_URL=http://localhost:11434/v1/` — intermittently failing with `prediction aborted, token repeat limit reached`), with `CoHereProvider.py` having query/document enum and prompt truncation bugs.
- **After:** Cohere is the primary provider for **both** generation and embeddings (`GENERATION_BACKEND="COHERE"`, `EMBEDDING_BACKEND="COHERE"`), with PostgreSQL + PGVector (`VECTOR_DB_BACKEND="PGVECTOR"`). `OpenAIProvider.py` and `QdrantDBProvider.py` remain intact as working optional alternatives. No Ollama-specific code or dependencies exist in `src/` or `requirements.txt`.

---

## 5. Selected Cohere Models & Verified Dimensions

Verified directly against the Cohere API (`cohere==7.1.1`) using `c.models.list()`, `c.embed()`, and `c.chat()`:

| Role | Model ID | Verified Dimension / Endpoints | Notes |
|---|---|---|---|
| **Embedding (Selected)** | `embed-multilingual-light-v3.0` | **384** (`embed`) | Fast, supports English & Arabic (matches `en`/`ar` templates). |
| Embedding (Alternative) | `embed-multilingual-v3.0` | **1024** (`embed`) | Higher-capacity multilingual alternative. |
| **Generation (Selected)** | `command-r-08-2024` | `chat`, `generate`, `summarize` | Verified live with RAG prompts; supports `chat_history` + system prompt. |
| Generation (Alternatives) | `command-a-03-2025`, `command-r7b-12-2024` | `chat` | Also verified working with the configured Cohere key. |

### PGVector Dimension Compatibility & Existing Data
- `NLPController.create_collection_name` names tables `collection_{EMBEDDING_MODEL_SIZE}_{project_id}` (e.g., `collection_384_1` for Cohere 384-d vs `collection_1536_1` for OpenAI 1536-d).
- Different dimensions are stored in separate PGVector tables, so vectors from different models are never mixed.
- Existing `project_id=1` in PostgreSQL currently has `3` assets and `18` chunks in `chunks`, and no `collection_*` vector table yet. To index `project_id=1` with the new Cohere 384-d model, run `POST /api/v1/nlp/index/push/1` with `{"do_reset": 1}` after updating `.env`.

---

## 6. Required `.env` Configuration Changes

Your `.env` file was **not** modified by this audit. Update your local `.env` to switch from OpenAI/Ollama to Cohere:

```env
GENERATION_BACKEND="COHERE"
EMBEDDING_BACKEND="COHERE"

GENERATION_MODEL_ID="command-r-08-2024"
EMBEDDING_MODEL_ID="embed-multilingual-light-v3.0"
EMBEDDING_MODEL_SIZE=384

VECTOR_DB_BACKEND="PGVECTOR"
VECTOR_DB_DISTANCE_METHOD="cosine"
```
*(Keep your existing `COHERE_API_KEY` and PostgreSQL settings in `.env`.)*

---

## 7. Files Modified / Added

| File | Reason |
|---|---|
| `src/stores/llm/LLMErrors.py` *(new)* | Added `LLMProviderError` hierarchy (`502`/`503`) for upstream auth, rate-limit, availability, and API errors. |
| `src/stores/llm/providers/CoHereProvider.py` | Fixed `search_query` vs `search_document` detection, removed prompt truncation in `generate_text`, mapped SDK errors to `LLMProviderError`. |
| `src/stores/llm/providers/OpenAIProvider.py` | Mapped OpenAI SDK errors to `LLMProviderError`. |
| `src/routes/nlp.py` | Handled missing collection in `/index/info`, caught `LLMProviderError` in `/push`, `/search`, `/answer`, used `chunk.chunk_id` and `app.state`. |
| `src/routes/data.py` | Returned `asset_name` as `file_id` from `/upload`, skipped empty files in `/process`, used `app.state`. |
| `src/routes/schemas/nlp.py` & `src/routes/schemas/data.py` | Added Pydantic `Field` validation (`min_length=1`, `ge=1`, `ge=0`). |
| `src/controllers/ProcessController.py` | Replaced `>= 0` empty-chunk bug with `len(current_chunk.strip()) > 0`. |
| `src/controllers/DataController.py` | Guarded `file.size is not None` in `validate_uploaded_file`. |
| `src/controllers/NLPController.py` | Fixed `DocumentTypeEnum.QUERY.value`, `query_vector` arg, async `answer_rag_question`, validated embedding output length. |
| `src/models/ChunkModel.py` & `src/models/ProjectModel.py` | Fixed `execute` typos, added `ORDER BY chunk_id` pagination, fixed `get_all_projects` await. |
| `src/models/enums/ResponseEnums.py` | Added `VECTORDB_COLLECTION_NOT_FOUND`. |
| `src/helpers/config.py` & `src/main.py` & `.env_example` | Removed duplicate `OPENAI_API_KEY`, added `Optional[...]` annotations, validated backend creation on startup, updated `.env_example` to Cohere defaults. |
| `src/stores/vectordb/VectorDBEnums.py` & `PGVectorProvider.py` | Fixed `DOT` ops (`vector_ip_ops`), `get_collection_info` missing-table check, idempotent `insert_one`/`insert_many`, `list_all_collection` prefix. |
| `src/stores/vectordb/VectorDBProviderFactory.py` & `QdrantDBProvider.py` | Fixed `db_client` kwarg, missing `await`s, `upsert()` API, and missing-collection handling. |
| `src/stores/llm/templates/template_parser.py` | Fixed `None` language crash and `default_language` fallback path. |
| `pytest.ini`, `tests/conftest.py`, `tests/test_units.py`, `tests/test_api_workflow.py`, `tests/test_live_rag.py`, `tests/fixtures/sample_doc.txt` | Added automated unit, DB/API integration, regression, and live Cohere + PGVector + Uvicorn E2E test suite with FK-safe cleanup and `SIGTERM` process management. |

---

## 8–11. Test Results

All tests were executed after the final edit using `RUN_LIVE_TESTS=1 .venv/bin/python -m pytest -v`: **43 passed, 0 failed**.

| Category | Scope & Execution Mode | Result |
|---|---|---|
| **A. Unit Tests** (`tests/test_units.py`) | Chunking, Pydantic validation, `TemplateParser` (`en`/`ar`/fallback), Cohere `search_query`/`search_document` & prompt non-truncation (mocked), `LLMProviderError` mapping (mocked), `LLMProviderFactory`, `Settings` without `OPENAI_API_KEY`, `DataController`, `VectorDBProviderFactory`, `QdrantDBProvider` lifecycle. | **21 / 21 Passed** |
| **B. DB & API Integration** (`tests/test_api_workflow.py`) | Real FastAPI lifespan + real PostgreSQL + real PGVector (with deterministic fake LLM clients): all 7 endpoints, TXT & PDF ingestion, `>50`-chunk pagination, duplicate-free re-push, `do_reset=1`, error cases (`400`/`422`/`502`/`503`), and mismatched-dimension `cleanup_project` FK regression test. | **20 / 20 Passed** |
| **C. Live Provider Tests** (`tests/test_live_rag.py::test_live_cohere_provider_embeddings_and_generation`) | Real Cohere API (`embed-multilingual-light-v3.0` 384-d + `command-r-08-2024`). **No mocks/fakes.** | **1 / 1 Passed** |
| **D. Live End-to-End RAG** (`tests/test_live_rag.py::test_live_e2e_rag_txt_and_pdf_with_clean_shutdown`) | Real Uvicorn server (`SIGTERM` shutdown) + real PostgreSQL/PGVector + real Cohere embeddings & generation for both **TXT** and **PDF** workflows, verifying grounded answers and clean DB/file cleanup. **No mocks/fakes.** | **1 / 1 Passed** |

---

## 12. Remaining Limitations / Notes

- **OpenAI API key in `.env`:** The `OPENAI_API_KEY` currently in `.env` is expired (`401 expired_secret_key`). Switching `.env` to `COHERE` avoids this completely; if you ever switch back to `OPENAI`, supply a fresh key.
- **Cohere trial rate limits:** Your Cohere key may be subject to trial monthly/per-minute limits; `LLMRateLimitError` (`503`) handles rate limits cleanly if hit.

---

## 13. Exact Commands to Start and Test

1. **Ensure PostgreSQL/PGVector is running** (via Docker Desktop):
   ```bash
   docker compose -f docker/docker-compose.yml up -d pgvector
   ```
2. **Start the FastAPI server** (from `/home/mony/mini_rag_abu_bakr`):
   ```bash
   .venv/bin/uvicorn src.main:app --host 127.0.0.1 --port 5000
   ```
3. **Run unit & DB integration tests (no API quota used):**
   ```bash
   .venv/bin/python -m pytest -v
   ```
4. **Run the full suite including live Cohere + PGVector E2E tests:**
   ```bash
   RUN_LIVE_TESTS=1 .venv/bin/python -m pytest -v
   ```

---

## 14. Manual Actions Required

1. Update `.env` with the Cohere configuration shown in **Section 6** (`GENERATION_BACKEND="COHERE"`, `EMBEDDING_BACKEND="COHERE"`, `GENERATION_MODEL_ID="command-r-08-2024"`, `EMBEDDING_MODEL_ID="embed-multilingual-light-v3.0"`, `EMBEDDING_MODEL_SIZE=384`).
2. If you want to index your existing `project_id=1` chunks into PGVector under the new 384-d Cohere embeddings, start the server and call:
   ```bash
   curl -X POST http://127.0.0.1:5000/api/v1/nlp/index/push/1 \
     -H "Content-Type: application/json" \
     -d '{"do_reset": 1}'
   ```
