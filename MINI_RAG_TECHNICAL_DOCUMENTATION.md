# Mini RAG — Comprehensive Technical Documentation

> **Repository:** `mini_rag_abu_bakr`
> **Branch:** `tut-12` | **Latest Commit:** `32c0ff5` (`2026-11-24`)
> **Document Scope:** Complete codebase analysis, architecture, API reference, database schema, provider integrations, known issues, and testing roadmap based strictly on the current repository state.

---

## Table of Contents

1. [PART 1 — Project Overview](#part-1--project-overview)
2. [PART 2 — Complete Project Structure](#part-2--complete-project-structure)
3. [PART 3 — Architecture & Data Flow](#part-3--architecture--data-flow)
4. [PART 4 — API Documentation](#part-4--api-documentation)
5. [PART 5 — Database Architecture](#part-5--database-architecture)
6. [PART 6 — Providers & External Integrations](#part-6--providers--external-integrations)
7. [PART 7 — Configuration & Environment](#part-7--configuration--environment)
8. [PART 8 — Current Development Status & Known Issues](#part-8--current-development-status--known-issues)
9. [PART 9 — Endpoint Testing & Debugging Roadmap](#part-9--endpoint-testing--debugging-roadmap)
10. [PART 10 — Final Handover Document](#part-10--final-handover-document)

---

## PART 1 — Project Overview

### 1. What is Mini RAG?
**Mini RAG** (`mini-rag`, version `0.1`) is a modular FastAPI-based backend service that implements a **Retrieval-Augmented Generation (RAG)** pipeline. It allows users to upload documents (`.txt` and `.pdf`) organized by numeric `project_id`, split them into text chunks, persist metadata and chunks in PostgreSQL, generate vector embeddings, index those embeddings in a vector database (`pgvector` on PostgreSQL or local `Qdrant`), perform semantic similarity search, and generate grounded natural-language answers using an LLM.

### 2. What Problem Does This Project Solve?
Standard LLMs cannot natively reason over private, domain-specific, or newly uploaded documents without exceeding context limits or hallucinating. Mini RAG solves this by:
- Accepting raw user documents per project.
- Parsing and chunking text into manageable segments.
- Converting chunks into dense vector embeddings.
- Retrieving only the top-$k$ semantically relevant chunks for a user's query.
- Injecting those retrieved chunks into a structured prompt template so the LLM answers strictly from the provided context.

### 3. Main Purpose of the Application
The application serves as an educational/minimal production-style RAG backend demonstrating:
- Clean separation of concerns (**Routes → Controllers → Models / Providers**).
- Swappable LLM/Embedding providers (**OpenAI / OpenAI-compatible** and **Cohere**) via a Factory + Abstract Interface pattern.
- Swappable Vector DB backends (**PGVector** and **Qdrant**) via a Factory + Abstract Interface pattern.
- Multilingual prompt templating (**English** and **Arabic**).
- Async PostgreSQL persistence using SQLAlchemy 2.x (`asyncpg`) and Alembic migrations.

### 4. What Does RAG Mean in the Context of This Project?
In `mini_rag_abu_bakr`, RAG consists of two pipelines:
1. **Indexing Pipeline:** Upload file → store on disk & register `Asset` in PostgreSQL → load & split into `DataChunk` records in PostgreSQL → embed chunks via `embedding_client` → store vectors + text + metadata in `vectordb_client` (currently `PGVectorProvider` creating per-project tables `collection_{vector_size}_{project_id}`).
2. **Retrieval & Generation Pipeline:** Receive user query → embed query via `embedding_client` → vector similarity search in `vectordb_client` returning `RetrievedDocument(text, score)` list → format system/document/footer prompts via `TemplateParser` → generate final answer via `generation_client`.

### 5. Main Features
- **Project Auto-Provisioning:** Projects are automatically retrieved or created in PostgreSQL when referenced by `project_id: int` in data or NLP routes.
- **File Upload & Validation:** Supports `text/plain` (`.txt`) and `application/pdf` (`.pdf`), enforces max file size (`FILE_MAX_SIZE` MB), sanitizes filenames, and stores files under `src/assets/files/{project_id}/`.
- **Document Processing & Chunking:** Uses LangChain's `TextLoader`, `PyMuPDFLoader`, and `RecursiveCharacterTextSplitter` to split documents into overlapping chunks stored in PostgreSQL `chunks` table.
- **Vector Indexing:** Batched embedding generation and insertion into PGVector (with optional HNSW/IVFFlat index creation above `VECTOR_DB_PGVEC_INDEX_THRESHOLD`) or Qdrant.
- **Semantic Search:** Vector similarity search returning top-$k$ `RetrievedDocument` items with similarity scores.
- **RAG Question Answering:** Retrieves relevant chunks, builds localized prompts (`en` / `ar`), and calls an LLM chat completion endpoint. *(Note: Several runtime bugs currently prevent `/index/push`, `/index/search`, and `/index/answer` from working out-of-the-box — see [PART 8](#part-8--current-development-status--known-issues)).*

### 6. Expected User Workflow
1. **Health Check:** `GET /api/v1/` confirms the API is running and returns `app_name` and `app_version`.
2. **Upload Document:** `POST /api/v1/data/upload/{project_id}` uploads a `.txt` or `.pdf` file.
3. **Process & Chunk:** `POST /api/v1/data/process/{project_id}` extracts text, splits it into chunks, and saves them to PostgreSQL `chunks`.
4. **Index Vectors:** `POST /api/v1/nlp/index/push/{project_id}` embeds all project chunks and inserts them into the vector database.
5. **Inspect Index (Optional):** `GET /api/v1/nlp/index/info/{project_id}` inspects collection/table metadata and record count.
6. **Semantic Search:** `POST /api/v1/nlp/index/search/{project_id}` retrieves the top-$k$ matching chunks.
7. **RAG Answer:** `POST /api/v1/nlp/index/answer/{project_id}` retrieves matching chunks and generates an LLM answer.

### 7. Technologies & Frameworks Used
| Technology | Version (`requirements.txt`) | Purpose |
|---|---|---|
| **FastAPI** | `0.141.1` | Async web framework & OpenAPI routing |
| **Uvicorn** | `0.52.4` | ASGI server |
| **Pydantic / pydantic-settings** | `2.13.4` / `2.15.0` | Request validation & `.env` configuration management |
| **SQLAlchemy** | `2.1.5` | Async ORM & core SQL execution (`AsyncSession`) |
| **asyncpg** | `0.32.0` | Async PostgreSQL driver used at runtime |
| **psycopg2 / psycopg** | `2.9.13` / `3.3.6` | Sync PostgreSQL drivers (used by Alembic) |
| **Alembic** | `1.20.0` | Database schema migrations |
| **pgvector** | `0.5.1` | PostgreSQL vector similarity extension & Python bindings |
| **qdrant-client** | `1.19.1` | Local/embedded Qdrant vector DB client (legacy/alternative backend) |
| **OpenAI SDK** | `3.19.2` | Chat completions & embeddings (also used for Ollama via `base_url`) |
| **Cohere SDK** | `7.1.1` | Alternative LLM & embedding provider |
| **LangChain / langchain-community / PyMuPDF** | `1.3.18` / `0.4.2` / `1.28.2` | Document loaders (`TextLoader`, `PyMuPDFLoader`) & text splitting |
| **aiofiles** | `25.1.0` | Async file I/O for uploaded files |
| **motor** | `3.7.1` | Legacy MongoDB async driver (still in `requirements.txt`; no longer used at runtime) |
| **nltk** | `3.10.4` | Listed in `requirements.txt` (not directly imported in `src/`) |

### 8. Overall Architecture

```mermaid
flowchart TB
    Client["HTTP Client (Postman / curl)"] --> FastAPI["FastAPI App (src/main.py)"]

    subgraph Routes["Routes Layer (src/routes/)"]
        BaseRoute["base.py (/api/v1/)"]
        DataRoute["data.py (/api/v1/data/*)"]
        NLPRoute["nlp.py (/api/v1/nlp/*)"]
    end

    FastAPI --> BaseRoute
    FastAPI --> DataRoute
    FastAPI --> NLPRoute

    subgraph Controllers["Controllers Layer (src/controllers/)"]
        DataCtrl["DataController"]
        ProjCtrl["ProjectController"]
        ProcCtrl["ProcessController"]
        NLPCtrl["NLPController"]
    end

    DataRoute --> DataCtrl
    DataRoute --> ProcCtrl
    DataRoute --> NLPCtrl
    NLPRoute --> NLPCtrl

    subgraph Models["Data Models Layer (src/models/)"]
        ProjModel["ProjectModel"]
        AssetModel["AssetModel"]
        ChunkModel["ChunkModel"]
    end

    DataRoute --> ProjModel
    DataRoute --> AssetModel
    DataRoute --> ChunkModel
    NLPRoute --> ProjModel
    NLPRoute --> ChunkModel

    subgraph Stores["Providers / Stores Layer (src/stores/)"]
        LLMFactory["LLMProviderFactory"]
        VDBFactory["VectorDBProviderFactory"]
        Templates["TemplateParser (en / ar)"]
    end

    NLPCtrl --> LLMFactory
    NLPCtrl --> VDBFactory
    NLPCtrl --> Templates

    subgraph Infra["External & Storage Infrastructure"]
        PG[("PostgreSQL + pgvector\n(Docker: pgvector:0.8.7-pg18)")]
        Qdrant[("Qdrant Local\n(src/assets/database/qdrant_db)")]
        Disk[("Local Filesystem\n(src/assets/files/{project_id}/)")]
        OpenAI["OpenAI API / Ollama\n(generation_client & embedding_client)"]
        Cohere["Cohere API\n(optional)"]
    end

    ProjModel --> PG
    AssetModel --> PG
    ChunkModel --> PG
    VDBFactory --> PG
    VDBFactory --> Qdrant
    DataCtrl --> Disk
    ProcCtrl --> Disk
    LLMFactory --> OpenAI
    LLMFactory --> Cohere
```

---

## PART 2 — Complete Project Structure

### Directory Tree (excluding `.venv/`, `__pycache__/`, and `docker/mongodb/` binary data)

```text
mini_rag_abu_bakr/
├── .env                                  # Active local environment variables (DO NOT COMMIT)
├── .env_example                          # Template environment file (contains minor typos/omissions)
├── .gitignore                            # Standard Python/venv/.env ignore rules
├── .vscode/
│   └── settings.json                     # VS Code Pylance setting
├── README.md                             # Basic setup instructions (partially outdated)
├── requirements.txt                      # Python package dependencies
├── docker/
│   ├── .env                              # Active Docker Compose credentials
│   ├── .env.example                      # Template Docker Compose credentials
│   ├── .gitignore                        # Ignores docker/mongodb and docker/.env
│   └── docker-compose.yml                # Defines mongodb and pgvector services
└── src/
    ├── main.py                           # FastAPI app, lifespan startup/shutdown, router registration
    ├── assets/
    │   ├── .gitignore                    # Ignores files/ and database/
    │   ├── database/
    │   │   └── qdrant_db/                # Local Qdrant storage (legacy/unused when VECTOR_DB_BACKEND=PGVECTOR)
    │   │       ├── meta.json
    │   │       └── collection/collection_1/
    │   └── files/                        # Uploaded documents grouped by project_id (1/, 2/, ...)
    ├── controllers/
    │   ├── __init__.py                   # Re-exports DataController, ProjectController, ProcessController, NLPController
    │   ├── BaseController.py             # Base paths (assets/files, assets/database), random string helper
    │   ├── DataController.py             # File type/size validation, filename sanitization, unique path generation
    │   ├── NLPController.py              # Collection naming, indexing, semantic search, RAG answer generation
    │   ├── ProcessController.py          # LangChain loaders (TXT/PDF) and RecursiveCharacterTextSplitter
    │   └── ProjectController.py          # Resolves/creates per-project file directory
    ├── helpers/
    │   ├── __init__.py                   # Empty
    │   └── config.py                     # Pydantic BaseSettings (`Settings`) and `get_settings()`
    ├── models/
    │   ├── __init__.py                   # Re-exports ResponseSignal, ProcessingEnum
    │   ├── BaseDataModel.py              # Base class holding `db_client` and `app_settings`
    │   ├── ProjectModel.py               # Async SQLAlchemy CRUD for `projects`
    │   ├── AssetModel.py                 # Async SQLAlchemy CRUD for `assets`
    │   ├── ChunkModel.py                 # Async SQLAlchemy CRUD for `chunks`
    │   ├── db_schemes/
    │   │   ├── __init__.py               # Re-exports Asset, Project, DataChunk, RetrievedDocument from minirag
    │   │   └── minirag/
    │   │       ├── __init__.py           # Empty
    │   │       ├── README.md             # Alembic usage notes
    │   │       ├── alembic.ini           # Alembic config (contains hardcoded local DB URL)
    │   │       ├── alembic/
    │   │       │   ├── env.py            # Alembic migration runner targeting SQLAlchemyBase.metadata
    │   │       │   └── versions/
    │   │       │       └── 1c4f587c01ff_initial_commit.py  # Creates projects, assets, chunks tables
    │   │       └── schemes/
    │   │           ├── __init__.py       # Exports SQLAlchemyBase, Asset, Project, DataChunk, RetrievedDocument
    │   │           ├── minirag_base.py   # `declarative_base()` -> `SQLAlchemyBase`
    │   │           ├── project.py        # `Project` ORM model
    │   │           ├── asset.py          # `Asset` ORM model
    │   │           └── datachunk.py      # `DataChunk` ORM model + `RetrievedDocument` Pydantic schema
    │   └── enums/
    │       ├── __init__.py               # Empty
    │       ├── AssetTypeEnum.py          # `AssetTypeEnum.FILE = "file"`
    │       ├── DataBaseEnum.py           # Legacy collection/table name enum (`projects`, `chunks`, `assets`)
    │       ├── ProcessingEnum.py         # Supported extensions (`.txt`, `.pdf`)
    │       └── ResponseEnums.py          # `ResponseSignal` status strings
    ├── routes/
    │   ├── __init__.py                   # Empty
    │   ├── base.py                       # `GET /api/v1/` health/info route
    │   ├── data.py                       # `POST /api/v1/data/upload/{project_id}`, `POST /api/v1/data/process/{project_id}`
    │   ├── nlp.py                        # `POST /index/push`, `GET /index/info`, `POST /index/search`, `POST /index/answer`
    │   └── schemas/
    │       ├── __init__.py               # Empty
    │       ├── data.py                   # `ProcessRequest`
    │       └── nlp.py                    # `PushRequest`, `SearchRequest`
    └── stores/
        ├── llm/
        │   ├── __init__.py               # Empty
        │   ├── LLMEnums.py               # `LLMEnums`, `OpenAIEnums`, `CoHereEnums`, `DocumentTypeEnum`
        │   ├── LLMInterface.py           # Abstract base class for LLM/embedding providers
        │   ├── LLMProviderFactory.py     # Factory creating `OpenAIProvider` or `CoHereProvider`
        │   ├── providers/
        │   │   ├── __init__.py           # Exports `OpenAIProvider`, `CoHereProvider`
        │   │   ├── OpenAIProvider.py     # OpenAI / Ollama-compatible chat & OpenAI embeddings
        │   │   └── CoHereProvider.py     # Cohere chat & embed implementation
        │   └── templates/
        │       ├── __init__.py           # Empty
        │       ├── template_parser.py    # `TemplateParser` loading locale prompt templates
        │       └── locales/
        │           ├── __init__.py       # Empty
        │           ├── en/
        │           │   ├── __init__.py   # Empty
        │           │   └── rag.py        # English RAG templates (`system_prompt`, `document_prompt`, `footer_prompt`)
        │           └── ar/
        │               ├── __init__.py   # Empty
        │               └── rag.py        # Arabic RAG templates
        └── vectordb/
            ├── __init__.py               # Empty
            ├── VectorDBEnums.py          # `VectorDBEnums`, `DistanceMethodEnums`, `PgVector*` enums
            ├── VectorDBInterface.py      # Abstract base class for vector DB providers
            ├── VectorDBProviderFactory.py # Factory creating `QdrantDBProvider` or `PGVectorProvider`
            └── providers/
                ├── __init__.py           # Exports `QdrantDBProvider`, `PGVectorProvider`
                ├── PGVectorProvider.py   # Active PostgreSQL pgvector provider
                └── QdrantDBProvider.py   # Legacy/alternative local Qdrant provider (has bugs)
```

### Detailed File Responsibilities & Status

| File | Responsibility | Key Classes / Functions | Depends On | Depended On By | Status |
|---|---|---|---|---|---|
| `src/main.py` | App entrypoint, lifespan init/teardown, router mounting | `lifespan(app)`, `app` | `config`, `routes.*`, `LLMProviderFactory`, `VectorDBProviderFactory`, `TemplateParser`, `sqlalchemy.ext.asyncio` | Uvicorn ASGI server | **Active** (1 shutdown bug) |
| `src/helpers/config.py` | Loads `.env` into typed settings | `Settings`, `get_settings()` | `pydantic_settings` | `main.py`, `BaseController`, `BaseDataModel`, `routes/base.py`, `routes/data.py` | **Active** (duplicate field) |
| `src/routes/base.py` | Health/welcome endpoint | `base_router`, `welcome()` | `config` | `main.py` | **Active** |
| `src/routes/data.py` | File upload & chunking endpoints | `data_router`, `upload_data()`, `process_endpoint()` | `DataController`, `ProcessController`, `NLPController`, `ProjectModel`, `AssetModel`, `ChunkModel` | `main.py` | **Active** (1 `app.state` bug + `file_id` mismatch) |
| `src/routes/nlp.py` | Indexing, info, search, RAG answer endpoints | `nlp_router`, `index_project()`, `get_project_info()`, `search_index()`, `answer_rag()` | `ProjectModel`, `ChunkModel`, `NLPController`, `schemas.nlp`, `tqdm` | `main.py` | **Active** (multiple confirmed bugs) |
| `src/controllers/BaseController.py` | Shared filesystem paths & ID generator | `BaseController`, `generate_random_string()`, `get_database_path()` | `config`, `os`, `random` | All controllers, `VectorDBProviderFactory` | **Active** |
| `src/controllers/ProjectController.py` | Manages per-project upload folders | `ProjectController`, `get_project_path()` | `BaseController` | `DataController`, `ProcessController` | **Active** |
| `src/controllers/DataController.py` | Validates uploads & generates unique file paths | `DataController`, `validate_uploaded_file()`, `generate_unique_filepath()`, `get_clean_file_name()` | `BaseController`, `ProjectController`, `ResponseSignal` | `routes/data.py` | **Active** |
| `src/controllers/ProcessController.py` | Loads `.txt`/`.pdf` and splits into chunks | `ProcessController`, `get_file_loader()`, `get_file_content()`, `process_file_content()` | `BaseController`, `ProjectController`, `ProcessingEnum`, `langchain_community`, `langchain_text_splitters` | `routes/data.py` | **Active** |
| `src/controllers/NLPController.py` | Orchestrates vector indexing, search, & RAG | `NLPController`, `create_collection_name()`, `index_into_vector_db()`, `search_vector_db_collection()`, `answer_rag_question()` | `BaseController`, `db_schemes`, `DocumentTypeEnum` | `routes/data.py`, `routes/nlp.py` | **Active** (multiple confirmed bugs) |
| `src/models/ProjectModel.py` | Async DB operations for `projects` | `ProjectModel`, `create_project()`, `get_project_or_create_one()`, `get_all_projects()` | `BaseDataModel`, `Project` | `routes/data.py`, `routes/nlp.py` | **Active** (`get_all_projects` broken) |
| `src/models/AssetModel.py` | Async DB operations for `assets` | `AssetModel`, `create_asset()`, `get_all_project_assets()`, `get_asset_record()` | `BaseDataModel`, `Asset` | `routes/data.py` | **Active** (unused legacy `bson`/`pymongo` imports) |
| `src/models/ChunkModel.py` | Async DB operations for `chunks` | `ChunkModel`, `creat_chunk()`, `get_chunk()`, `insert_many_chunks()`, `delete_chunks_by_project_id()`, `get_project_chunks()`, `get_total_chunks_count()` | `BaseDataModel`, `DataChunk` | `routes/data.py`, `routes/nlp.py` | **Active** (`excute` typo in 2 methods) |
| `src/stores/llm/providers/OpenAIProvider.py` | OpenAI / Ollama generation & OpenAI embeddings | `OpenAIProvider` | `LLMInterface`, `OpenAIEnums`, `openai.OpenAI` | `LLMProviderFactory` | **Active** |
| `src/stores/llm/providers/CoHereProvider.py` | Cohere chat & embed provider | `CoHereProvider` | `LLMInterface`, `CoHereEnums`, `cohere.Client` | `LLMProviderFactory` | **Implemented / Standby** (enum bug in `embed_text`) |
| `src/stores/llm/templates/template_parser.py` | Loads localized prompt templates | `TemplateParser`, `set_language()`, `get()` | `locales.{lang}.rag` | `main.py`, `NLPController` | **Active** (2 minor bugs) |
| `src/stores/vectordb/providers/PGVectorProvider.py` | PostgreSQL `pgvector` table/index/vector ops | `PGVectorProvider` | `VectorDBInterface`, `VectorDBEnums`, `sqlalchemy.sql.text`, `RetrievedDocument` | `VectorDBProviderFactory` | **Active** (primary backend) |
| `src/stores/vectordb/providers/QdrantDBProvider.py` | Local Qdrant file-based vector DB ops | `QdrantDBProvider` | `VectorDBInterface`, `qdrant_client`, `RetrievedDocument` | `VectorDBProviderFactory` | **Legacy / Alternative** (broken factory arg & missing `await`s) |
| `src/models/enums/DataBaseEnum.py` | Enum of collection/table names | `DataBaseEnum` | `enum.Enum` | Imported by `ProjectModel`, `AssetModel`, `ChunkModel` (unused inside them) | **Legacy** |

---

## PART 3 — Architecture & Data Flow

### A. Application Startup (`src/main.py`)
1. FastAPI is initialized with `app = FastAPI(lifespan=lifespan)`.
2. Routers are mounted: `base.base_router`, `data.data_router`, `nlp.nlp_router`.
3. On startup, `lifespan(app)`:
   - Loads `Settings` via `get_settings()`.
   - Builds `postgres_conn = f"postgresql+asyncpg://{POSTGRES_USERNAME}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_MAIN_DATABASE}"`.
   - Creates `app.state.db_engine = create_async_engine(postgres_conn)` and `app.state.db_client = sessionmaker(app.state.db_engine, class_=AsyncSession, expire_on_commit=False)`.
   - Instantiates `LLMProviderFactory(settings)` and `VectorDBProviderFactory(config=settings, db_client=app.state.db_client)`.
   - Creates `app.state.generation_client` using `GENERATION_BACKEND` and calls `.set_generation_model(GENERATION_MODEL_ID)`.
   - Creates `app.state.embedding_client` using `EMBEDDING_BACKEND` and calls `.set_embedding_model(EMBEDDING_MODEL_ID, EMBEDDING_MODEL_SIZE)`.
   - Creates `app.state.vectordb_client` using `VECTOR_DB_BACKEND` and runs `await app.state.vectordb_client.connect()`.
   - Creates `app.state.template_parser = TemplateParser(language=PRIMARY_LANG, default_language=DEFAULT_LANG)`.
4. On shutdown:
   - Calls `app.state.db_engine.dispose()` *(missing `await` — confirmed bug)*.
   - Calls `await app.state.vectordb_client.disconnect()`.

### B. Project Management
There are no dedicated `/projects` CRUD endpoints. Instead, every route in `src/routes/data.py` and `src/routes/nlp.py` accepts `project_id: int` and calls:
```python
project_model = await ProjectModel.create_instance(db_client=request.app.state.db_client)
project = await project_model.get_project_or_create_one(project_id=project_id)
```
If `projects.project_id` does not exist, `ProjectModel.get_project_or_create_one()` inserts a new `Project(project_id=project_id)` row into PostgreSQL.

### C. Data Ingestion & Chunking Flow
1. **Upload (`POST /api/v1/data/upload/{project_id}`):**
   - `DataController.validate_uploaded_file(file)` checks `file.content_type` against `FILE_ALLOWED_TYPES` and `file.size` against `FILE_MAX_SIZE * 1048576`.
   - `DataController.generate_unique_filepath()` creates `src/assets/files/{project_id}/{32-char-random}_{cleaned_filename}` and returns `(file_path, file_id)` where `file_id` is the random-prefixed filename.
   - File bytes are streamed asynchronously via `aiofiles` in `FILE_DEFAULT_CHUNK_SIZE` (512 KB) chunks.
   - `AssetModel.create_asset()` inserts an `Asset` row with `asset_name = file_id`, `asset_type = "file"`, `asset_size = os.path.getsize(file_path)`.
2. **Process (`POST /api/v1/data/process/{project_id}`):**
   - Resolves target files: either a single file matching `Asset.asset_name == process_request.file_id` or all `Asset` rows for `project_id` with `asset_type == "file"`.
   - If `do_reset == 1`, deletes the vector collection and deletes all `DataChunk` rows for `project_id`. *(Currently crashes due to `request.app.vectordb_client` typo and `session.excute` typo.)*
   - For each file, `ProcessController.get_file_content(file_id)` uses `TextLoader` (`.txt`) or `PyMuPDFLoader` (`.pdf`).
   - `ProcessController.process_file_content()` splits text using LangChain's `RecursiveCharacterTextSplitter(chunk_size, chunk_overlap)`.
   - `ChunkModel.insert_many_chunks()` batch-inserts `DataChunk` rows into PostgreSQL (`chunks` table).

### D. NLP / RAG Pipeline

```mermaid
sequenceDiagram
    participant C as Client
    participant R as nlp_router (src/routes/nlp.py)
    participant N as NLPController
    participant CM as ChunkModel (PostgreSQL)
    participant E as embedding_client (OpenAI)
    participant V as vectordb_client (PGVector)
    participant T as TemplateParser
    participant G as generation_client (OpenAI/Ollama)

    Note over C,V: 1. Indexing Flow (POST /api/v1/nlp/index/push/{project_id})
    C->>R: PushRequest(do_reset)
    R->>V: create_collection(collection_{size}_{project_id})
    loop Paginated Chunks (page_size=50)
        R->>CM: get_project_chunks(project_id, page_no)
        R->>N: index_into_vector_db(project, chunks, chunks_ids)
        N->>E: embed_text(texts, document_type="document")
        E-->>N: vectors (List[List[float]])
        N->>V: insert_many(collection_name, texts, metadata, vectors, record_ids)
    end

    Note over C,G: 2. RAG Answer Flow (POST /api/v1/nlp/index/answer/{project_id})
    C->>R: SearchRequest(text, limit)
    R->>N: answer_rag_question(project, query, limit)
    N->>N: search_vector_db_collection(project, query, limit)
    N->>E: embed_text(query, document_type="query")
    E-->>N: query vector
    N->>V: search_by_vector(collection_name, vector, limit)
    V-->>N: List[RetrievedDocument(text, score)]
    N->>T: get("rag", "system_prompt" / "document_prompt" / "footer_prompt")
    N->>G: generate_text(prompt=full_prompt, chat_history=chat_history)
    G-->>N: answer string
    N-->>R: (answer, full_prompt, chat_history)
    R-->>C: JSONResponse
```

---

## PART 4 — API Documentation

All endpoints are prefixed with `/api/v1`. There is **no authentication/authorization** middleware implemented.

### Summary Table

| Category | Method | Full Path | Router | Controller / Model | Status |
|---|---|---|---|---|---|
| Base / Health | `GET` | `/api/v1/` | `src/routes/base.py` | `get_settings` | Working |
| Data / Assets | `POST` | `/api/v1/data/upload/{project_id}` | `src/routes/data.py` | `DataController`, `ProjectModel`, `AssetModel` | Working (returns `asset_id` as `file_id`, causing mismatch with `/process`) |
| Data / Assets | `POST` | `/api/v1/data/process/{project_id}` | `src/routes/data.py` | `ProcessController`, `NLPController`, `AssetModel`, `ChunkModel` | Working when `do_reset=0` and `file_id` is omitted or `asset_name`; **Broken** when `do_reset=1` |
| NLP / Indexing | `POST` | `/api/v1/nlp/index/push/{project_id}` | `src/routes/nlp.py` | `NLPController`, `ProjectModel`, `ChunkModel` | **Broken** (`request.app.vectordb_client` & FK constraint on `chunk_id`) |
| NLP / Indexing | `GET` | `/api/v1/nlp/index/info/{project_id}` | `src/routes/nlp.py` | `NLPController`, `ProjectModel` | Partially working (wrong response signal/key; returns `null` if table doesn't exist) |
| Search | `POST` | `/api/v1/nlp/index/search/{project_id}` | `src/routes/nlp.py` | `NLPController`, `ProjectModel` | **Broken** (`DocumentTypeEnum.DOCUMENT.QUERY` & `vector=vectors`) |
| RAG / Answer | `POST` | `/api/v1/nlp/index/answer/{project_id}` | `src/routes/nlp.py` | `NLPController`, `ProjectModel` | **Broken** (sync/async mismatch + search bugs) |

---

### 1. Base / Health

#### `GET /api/v1/`
- **Router:** `src/routes/base.py` → `welcome(app_settings: Settings = Depends(get_settings))`
- **Purpose:** Returns application name and version from `.env`.
- **Parameters:** None.
- **Response (`200 OK`):**
  ```json
  {
    "app_name": "mini-rag",
    "app_version": "0.1"
  }
  ```

---

### 2. Data / Assets

#### `POST /api/v1/data/upload/{project_id}`
- **Router:** `src/routes/data.py` → `upload_data(request, project_id: int, file: UploadFile, app_settings)`
- **Purpose:** Validates and saves an uploaded `.txt` or `.pdf` file to `src/assets/files/{project_id}/` and records it in `assets`.
- **Path Parameters:** `project_id` (`int`, required).
- **Body:** `multipart/form-data` with field `file` (binary file).
- **Database Operations:**
  - `ProjectModel.get_project_or_create_one(project_id)`
  - `AssetModel.create_asset(Asset(...))`
- **Success Response (`200 OK`):**
  ```json
  {
    "signal": "file_upload_success",
    "file_id": "1"
  }
  ```
  *(Note: `file_id` returned here is `str(asset_record.asset_id)`, NOT `asset_record.asset_name`.)*
- **Error Responses (`400 Bad Request`):**
  - Unsupported MIME type: `{"signal": "file_type_not_supported"}`
  - Exceeds `FILE_MAX_SIZE`: `{"signal": "file_size_exceeded"}`
  - Write exception: `{"signal": "file_upload_failed"}`

#### `POST /api/v1/data/process/{project_id}`
- **Router:** `src/routes/data.py` → `process_endpoint(request, project_id: int, process_request: ProcessRequest)`
- **Purpose:** Loads uploaded file(s), splits them into chunks, and inserts `DataChunk` rows into PostgreSQL.
- **Path Parameters:** `project_id` (`int`, required).
- **Request Body (`application/json` — `src/routes/schemas/data.py`):**
  ```json
  {
    "file_id": null,
    "chunk_size": 100,
    "overlap_size": 20,
    "do_reset": 0
  }
  ```
  - `file_id` (`str`, optional, default `None`): Must match `assets.asset_name` (the random-prefixed filename on disk), NOT the integer `asset_id` returned by `/upload`.
  - `chunk_size` (`int`, optional, default `100`).
  - `overlap_size` (`int`, optional, default `20`).
  - `do_reset` (`int`, optional, default `0`): If `1`, attempts to delete vector collection and existing chunks.
- **Success Response (`200 OK`):**
  ```json
  {
    "signal": "processing success",
    "inserted_chunks": 42,
    "processed_files": 1
  }
  ```
- **Error Responses (`400 Bad Request`):**
  - `{"signal": "no_file_found_with_this_id"}`
  - `{"signal": "not_found_files"}`
  - `{"signal": "processing_failed"}`

---

### 3. NLP / Indexing

#### `POST /api/v1/nlp/index/push/{project_id}`
- **Router:** `src/routes/nlp.py` → `index_project(request, project_id: int, push_request: PushRequest)`
- **Purpose:** Creates/resets the project's vector collection, paginates through `chunks` (50 per page), generates embeddings, and inserts them into the vector DB.
- **Path Parameters:** `project_id` (`int`, required).
- **Request Body (`application/json` — `src/routes/schemas/nlp.py`):**
  ```json
  {
    "do_reset": 0
  }
  ```
- **Intended Success Response (`200 OK`):**
  ```json
  {
    "signal": "insert into vectordb success",
    "inserted_items_count": 42
  }
  ```
- **Error Responses (`400 Bad Request`):** `{"signal": "project_not_found"}`, `{"signal": "insert into vectordb error"}`.
- **Current Status:** **Broken** (`request.app.vectordb_client` `AttributeError` and `chunk_id` FK violation in `PGVectorProvider`).

#### `GET /api/v1/nlp/index/info/{project_id}`
- **Router:** `src/routes/nlp.py` → `get_project_info(request, project_id: int)`
- **Purpose:** Returns metadata and row count for `collection_{default_vector_size}_{project_id}`.
- **Path Parameters:** `project_id` (`int`, required).
- **Actual Response (`200 OK`):**
  ```json
  {
    "signal": "insert into vectordb success",
    "inserted_items_count": {
      "table_info": {
        "schemaname": "public",
        "tablename": "collection_1536_1",
        "tableowner": "postgres",
        "tablespace": null,
        "hasindexes": false
      },
      "record_count": 42
    }
  }
  ```
- **Inconsistency:** Uses `ResponseSignal.INSERT_INTO_VECTORDB_SUCCESS` and key `"inserted_items_count"` instead of `ResponseSignal.VECTORDB_COLLECTION_RETRIEVED` and `"collection_info"`. Also fails with SQL `UndefinedTableError` if the collection table has not been created yet (because `SELECT COUNT(*) FROM {collection_name}` runs before checking `table_info`).

---

### 4. Search & RAG Answer

#### `POST /api/v1/nlp/index/search/{project_id}`
- **Router:** `src/routes/nlp.py` → `search_index(request, project_id: int, search_request: SearchRequest)`
- **Purpose:** Embeds `search_request.text` and retrieves top `limit` matching chunks from the vector DB.
- **Request Body (`application/json` — `src/routes/schemas/nlp.py`):**
  ```json
  {
    "text": "What is WSL?",
    "limit": 5
  }
  ```
- **Intended Success Response (`200 OK`):**
  ```json
  {
    "signal": "vectordb_search_success",
    "results": [
      {
        "text": "...",
        "score": 0.87
      }
    ]
  }
  ```
- **Error Response (`400 Bad Request`):** `{"signal": "vectordb_search_error"}`.
- **Current Status:** **Broken** (`DocumentTypeEnum.DOCUMENT.QUERY` `AttributeError` and `vector=vectors` nested list bug).

#### `POST /api/v1/nlp/index/answer/{project_id}`
- **Router:** `src/routes/nlp.py` → `answer_rag(request, project_id: int, search_request: SearchRequest)`
- **Purpose:** Performs semantic search, builds localized RAG prompts (`system_prompt`, `document_prompt`, `footer_prompt`), and generates an LLM answer.
- **Request Body (`application/json`):** Same `SearchRequest` (`text`, `limit`).
- **Intended Success Response (`200 OK`):**
  ```json
  {
    "signal": "rag_answer_success",
    "answer": "...",
    "full_prompt": "...",
    "chat_history": [
      {"role": "system", "content": "..."},
      {"role": "user", "content": "..."}
    ]
  }
  ```
- **Error Response (`400 Bad Request`):** `{"signal": "rag_answer_error"}`.
- **Current Status:** **Broken** (`await` on synchronous `answer_rag_question`, missing `await` on `search_vector_db_collection`, plus search bugs).

### Missing / Unexposed Endpoints
- No `GET/POST/DELETE` endpoints for **Projects** (even though `ProjectModel.get_all_projects` exists).
- No `GET/DELETE` endpoints for **Assets** (even though `AssetModel.get_all_project_assets` exists).
- No `DELETE /api/v1/nlp/index/{project_id}` endpoint (even though `NLPController.reset_vector_db_collection` exists).

---

## PART 5 — Database Architecture

### 1. Database Technology & Connection Configuration
- **RDBMS:** PostgreSQL 18 with `pgvector` 0.8.7 (`pgvector/pgvector:0.8.7-pg18-bookworm` in `docker/docker-compose.yml`).
- **Runtime Driver:** `asyncpg` via `postgresql+asyncpg://{POSTGRES_USERNAME}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_MAIN_DATABASE}` (`src/main.py`).
- **Migration Driver:** Sync `postgresql://...` in `src/models/db_schemes/minirag/alembic.ini`.
- **Session Management:** `sessionmaker(app.state.db_engine, class_=AsyncSession, expire_on_commit=False)` stored on `app.state.db_client` and passed into `ProjectModel`, `AssetModel`, `ChunkModel`, and `PGVectorProvider`.

### 2. SQLAlchemy Models & Tables (`src/models/db_schemes/minirag/schemes/`)

#### `projects` (`project.py`)
| Column | SQLAlchemy Type | Constraints |
|---|---|---|
| `project_id` | `Integer` | `PRIMARY KEY`, `autoincrement=True` |
| `project_uuid` | `UUID(as_uuid=True)` | `UNIQUE`, `NOT NULL`, `default=uuid.uuid4` |
| `created_at` | `DateTime(timezone=True)` | `NOT NULL`, `server_default=func.now()` |
| `updated_at` | `DateTime(timezone=True)` | `NULL`, `onupdate=func.now()` |

#### `assets` (`asset.py`)
| Column | SQLAlchemy Type | Constraints / Indexes |
|---|---|---|
| `asset_id` | `Integer` | `PRIMARY KEY`, `autoincrement=True` |
| `asset_uuid` | `UUID(as_uuid=True)` | `UNIQUE`, `NOT NULL`, `default=uuid.uuid4` |
| `asset_type` | `String` | `NOT NULL`, Index `ix_asset_type` |
| `asset_name` | `String` | `NOT NULL` |
| `asset_size` | `Integer` | `NOT NULL` |
| `asset_config` | `JSONB` | `NULL` |
| `asset_project_id` | `Integer` | `FOREIGN KEY (projects.project_id)`, `NOT NULL`, Index `ix_asset_projet_id` *(typo in index name)* |

#### `chunks` (`datachunk.py`)
| Column | SQLAlchemy Type | Constraints / Indexes |
|---|---|---|
| `chunk_id` | `Integer` | `PRIMARY KEY`, `autoincrement=True` |
| `chunk_uuid` | `UUID(as_uuid=True)` | `UNIQUE`, `NOT NULL`, `default=uuid.uuid4` |
| `chunk_text` | `String` | `NOT NULL` |
| `chunk_metadata` | `JSONB` | `NULL` |
| `chunk_order` | `Integer` | `NOT NULL` |
| `chunk_project_id` | `Integer` | `FOREIGN KEY (projects.project_id)`, `NOT NULL`, Index `ix_chunk_project_id` |
| `chunk_asset_id` | `Integer` | `FOREIGN KEY (assets.asset_id)`, `NOT NULL`, Index `ix_chunk_asset_id` |
| `created_at` | `DateTime(timezone=True)` | `NOT NULL`, `server_default=func.now()` |
| `updated_at` | `DateTime(timezone=True)` | `NULL`, `onupdate=func.now()` |

#### Dynamic Vector Tables (`PGVectorProvider.create_collection`)
For each project, `PGVectorProvider` dynamically creates a table named `collection_{default_vector_size}_{project_id}` (e.g., `collection_1536_1`) via raw SQL:

| Column | PostgreSQL Type | Constraints |
|---|---|---|
| `id` | `bigserial` | `PRIMARY KEY` |
| `text` | `text` | Nullable |
| `vector` | `vector({embedding_size})` | Nullable |
| `metadata` | `jsonb` | `DEFAULT '{}'` |
| `chunk_id` | `integer` | `FOREIGN KEY (chunks.chunk_id)` |

### 3. Entity-Relationship Diagram

```mermaid
erDiagram
    PROJECTS ||--o{ ASSETS : "has"
    PROJECTS ||--o{ CHUNKS : "has"
    ASSETS ||--o{ CHUNKS : "contains"
    CHUNKS ||--o| PGVECTOR_COLLECTION : "indexed in (FK chunk_id)"

    PROJECTS {
        int project_id PK
        uuid project_uuid UK
        timestamptz created_at
        timestamptz updated_at
    }

    ASSETS {
        int asset_id PK
        uuid asset_uuid UK
        string asset_type
        string asset_name
        int asset_size
        jsonb asset_config
        int asset_project_id FK
    }

    CHUNKS {
        int chunk_id PK
        uuid chunk_uuid UK
        string chunk_text
        jsonb chunk_metadata
        int chunk_order
        int chunk_project_id FK
        int chunk_asset_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    PGVECTOR_COLLECTION {
        bigint id PK
        text text
        vector vector
        jsonb metadata
        int chunk_id FK
    }
```

### 4. Alembic Migration State
- **Config:** `src/models/db_schemes/minirag/alembic.ini` and `alembic/env.py`.
- **Current Revision:** `1c4f587c01ff_initial_commit.py` (`2026-10-20`), which creates `projects`, `assets`, `chunks`, and their indexes. No subsequent migrations exist. Dynamic vector tables are **not** managed by Alembic; they are created at runtime by `PGVectorProvider.create_collection`.

---

## PART 6 — Providers & External Integrations

### 1. LLM & Embedding Providers (`src/stores/llm/`)
- **Interface:** `LLMInterface` (`src/stores/llm/LLMInterface.py`) defines `set_generation_model`, `set_embedding_model`, `generate_text`, `embed_text`, `construct_prompt`.
- **Factory:** `LLMProviderFactory` (`src/stores/llm/LLMProviderFactory.py`) instantiates `OpenAIProvider` (`"OPENAI"`) or `CoHereProvider` (`"COHERE"`).

#### OpenAI Provider (`src/stores/llm/providers/OpenAIProvider.py`) — **Active**
- Initializes **two separate clients**:
  - `self.generation_client = OpenAI(api_key=..., base_url=self.api_url if ... else None)` — supports OpenAI or local OpenAI-compatible servers such as Ollama (`http://localhost:11434/v1/` with `qwen2.5:3b` in `.env`).
  - `self.embedding_client = OpenAI(api_key=...)` — intentionally omits `base_url` so embeddings always hit OpenAI's API (`text-embedding-3-small`, `1536` dimensions).
- `generate_text()` appends the user prompt to `chat_history` and calls `self.generation_client.chat.completions.create(model=..., messages=chat_history, max_completion_tokens=..., temperature=...)`.
- `embed_text()` accepts `str` or `List[str]` and calls `self.embedding_client.embeddings.create(model=..., input=text)`.

#### Cohere Provider (`src/stores/llm/providers/CoHereProvider.py`) — **Standby / Unused**
- Uses `cohere.Client(api_key=self.api_key)` for `client.chat()` and `client.embed(embedding_types=['float'])`.
- Has an enum comparison bug in `embed_text()` (`document_type == DocumentTypeEnum.QUERY` instead of `.value`).

#### Prompt Templates (`src/stores/llm/templates/`)
- `TemplateParser` loads Python `string.Template` objects from `locales/en/rag.py` or `locales/ar/rag.py` (`system_prompt`, `document_prompt`, `footer_prompt`).

### 2. Vector Database Providers (`src/stores/vectordb/`)
- **Interface:** `VectorDBInterface` (`src/stores/vectordb/VectorDBInterface.py`).
- **Factory:** `VectorDBProviderFactory` (`src/stores/vectordb/VectorDBProviderFactory.py`).

#### PGVector Provider (`src/stores/vectordb/providers/PGVectorProvider.py`) — **Active**
- `connect()` executes `CREATE EXTENSION IF NOT EXISTS vector`.
- Stores vectors in per-project PostgreSQL tables (`collection_{default_vector_size}_{project_id}`).
- Automatically builds an HNSW index (`CREATE INDEX ... USING hnsw (vector vector_cosine_ops)`) when `records_count >= self.index_threshold` (`100`).
- `search_by_vector()` executes cosine similarity (`1 - (vector <=> :vector) as score`) and returns `List[RetrievedDocument]`.

#### Qdrant Provider (`src/stores/vectordb/providers/QdrantDBProvider.py`) — **Legacy / Unused**
- File-based `QdrantClient(path=...)` pointing to `src/assets/database/qdrant_db/` (which still contains an old `collection_1` directory from earlier tutorials).
- Currently **not active** (`VECTOR_DB_BACKEND="PGVECTOR"` in `.env`), and **broken** if enabled due to a keyword argument mismatch in `VectorDBProviderFactory` (`qdrant_db_client=` vs `db_client=`) and missing `await` calls on async methods.

#### MongoDB (`docker/docker-compose.yml`, `requirements.txt`) — **Legacy**
- `mongodb` service (`mongo:7-jammy` on host port `27007`) is still defined in `docker/docker-compose.yml`, and `motor==3.7.1` remains in `requirements.txt`.
- MongoDB connection logic was removed from `src/main.py` and models in commit `cbe6222` (`tut-11`). Only stale `from bson.objectid import ObjectId` and `from pymongo import InsertOne` imports remain in `AssetModel.py` and `ChunkModel.py`.

---

## PART 7 — Configuration & Environment

Environment variables are loaded by `Settings` (`src/helpers/config.py`) from `.env` at the project root.

| Variable | Purpose | Required? | Default in `Settings` | Used In |
|---|---|---|---|---|
| `APP_NAME` | Application display name | Yes | — | `routes/base.py` |
| `APP_VERSION` | Application version string | Yes | — | `routes/base.py` |
| `FILE_ALLOWED_TYPES` | Allowed MIME types list | Yes | — | `DataController.py` |
| `FILE_MAX_SIZE` | Max upload size in MB | Yes | — | `DataController.py` |
| `FILE_DEFAULT_CHUNK_SIZE` | Async upload read chunk size (bytes) | Yes | — | `routes/data.py` |
| `POSTGRES_USERNAME` | PostgreSQL username | Yes | — | `main.py` |
| `POSTGRES_PASSWORD` | PostgreSQL password (`<POSTGRES_PASSWORD>`) | Yes | — | `main.py`, `docker-compose.yml` |
| `POSTGRES_HOST` | PostgreSQL hostname | Yes | — | `main.py` |
| `POSTGRES_PORT` | PostgreSQL port | Yes | — | `main.py` |
| `POSTGRES_MAIN_DATABASE` | PostgreSQL database name | Yes | — | `main.py` |
| `GENERATION_BACKEND` | LLM provider (`"OPENAI"` or `"COHERE"`) | Yes | — | `main.py`, `LLMProviderFactory.py` |
| `EMBEDDING_BACKEND` | Embedding provider (`"OPENAI"` or `"COHERE"`) | Yes | — | `main.py`, `LLMProviderFactory.py` |
| `OPENAI_API_KEY` | OpenAI API key (`<OPENAI_API_KEY>`) | No (shadowed) | `None` | `LLMProviderFactory.py` |
| `OPENAI_API_URL` | Optional custom OpenAI-compatible base URL (e.g. Ollama) | No | `None` | `LLMProviderFactory.py` |
| `COHERE_API_KEY` | Cohere API key (`<COHERE_API_KEY>`) | No | `None` | `LLMProviderFactory.py` |
| `GENERATION_MODEL_ID_LITERAL` | Optional allowed generation model list | No | `None` | Config metadata only |
| `GENERATION_MODEL_ID` | Chat completion model ID | No | `None` | `main.py` |
| `EMBEDDING_MODEL_ID` | Embedding model ID | No | `None` | `main.py` |
| `EMBEDDING_MODEL_SIZE` | Embedding vector dimensionality (e.g. `1536`) | No | `None` | `main.py`, `VectorDBProviderFactory.py` |
| `INPUT_DEFAULT_MAX_CHARACTERS` | Max chars before truncation in `process_text` | No | `None` | `LLMProviderFactory.py` |
| `GENERATION_DEFAULT_MAX_TOKENS` | Max output tokens for LLM generation | No | `None` | `LLMProviderFactory.py` |
| `GENERATION_DEFAULT_TEMPERATURE` | Sampling temperature | No | `None` | `LLMProviderFactory.py` |
| `VECTOR_DB_BACKEND_LITERAL` | Optional allowed vector DB list | No | `None` | Config metadata only |
| `VECTOR_DB_BACKEND` | Vector DB backend (`"PGVECTOR"` or `"QDRANT"`) | Yes | — | `main.py`, `VectorDBProviderFactory.py` |
| `VECTOR_DB_PATH` | Subdir under `src/assets/database/` for Qdrant | Yes | — | `VectorDBProviderFactory.py` |
| `VECTOR_DB_DISTANCE_METHOD` | Similarity metric (`"cosine"` or `"dot"`) | No | `None` | `VectorDBProviderFactory.py` |
| `VECTOR_DB_PGVEC_INDEX_THRESHOLD` | Min rows before HNSW index creation | No | `100` | `VectorDBProviderFactory.py` |
| `DEFAULT_LANG` | Fallback template language | No | `"en"` | `main.py`, `TemplateParser` |
| `PRIMARY_LANG` | Primary template language | No | `"en"` | `main.py`, `TemplateParser` |

### Configuration Inconsistencies
- **`.env_example` typos & omissions:** Uses `FILE_ALLOWED_TYPE` (missing `S`), omits closing quote on `DEFAULT_LANG = "en`, and omits `VECTOR_DB_PGVEC_INDEX_THRESHOLD`, `GENERATION_MODEL_ID_LITERAL`, `VECTOR_DB_BACKEND_LITERAL`.
- **`src/helpers/config.py` duplicate field:** `OPENAI_API_KEY` is declared twice (line 7 as `str` and line 22 as `str = None`).
- **`alembic.ini` hardcoded credentials:** `sqlalchemy.url` contains a hardcoded PostgreSQL connection string instead of reading from `.env`.
- **Docker Compose:** `docker/docker-compose.yml` exposes `pgvector` on port `5432` (no `POSTGRES_DB` env var set, so `minirag` DB must be created manually in PostgreSQL if not already created) and `mongodb` on `27007:27017`. There is **no `Dockerfile`** for the Python API; the app runs locally via Uvicorn.

---

## PART 8 — Current Development Status & Known Issues

### Git Status & Recent History
- **Current Branch:** `tut-12` (clean working tree, no uncommitted changes).
- **Latest Commit:** `32c0ff5` (*"fix: correct spelling of 'execute' in AssetModel; update SQL query in ChunkModel to count by chunk_id; adjust project_id reference in data route"*).
- **Recent Progression:**
  - `tut-10` (`4710f45`, `82ef624`, `c84fa49`): Added `answer_rag_question`, multilingual `TemplateParser`, split `OpenAIProvider` into `generation_client` + `embedding_client`, added `pgvector` to `docker-compose.yml`.
  - `tut-11` (`0fadc6c` → `f784d2e`): Migrated from MongoDB/Motor/Beanie-style Pydantic schemas to PostgreSQL + SQLAlchemy async + Alembic (`projects`, `assets`, `chunks`).
  - `tut-12` (`80b581e` → `32c0ff5`): Added `PGVectorProvider`, converted `VectorDBInterface` & `NLPController` to async, and partially fixed `execute` typos in `AssetModel`.

### Feature Completion Matrix

| Feature | Status | Notes |
|---|---|---|
| FastAPI App & Lifespan Startup | **Implemented** | Shutdown `db_engine.dispose()` missing `await` |
| Health Check (`GET /api/v1/`) | **Implemented** | Working |
| File Upload (`POST /api/v1/data/upload/{project_id}`) | **Implemented** | Returns `asset_id` as `file_id`, inconsistent with `/process` |
| Document Processing (`POST /api/v1/data/process/{project_id}`) | **Partially Working** | Fails when `do_reset=1` |
| Vector Indexing (`POST /api/v1/nlp/index/push/{project_id}`) | **Broken** | `AttributeError` on `request.app` + FK violation on `chunk_id` |
| Index Info (`GET /api/v1/nlp/index/info/{project_id}`) | **Partially Working** | Wrong response signal/key; crashes if table doesn't exist yet |
| Semantic Search (`POST /api/v1/nlp/index/search/{project_id}`) | **Broken** | Invalid enum access + nested vector list |
| RAG Answer (`POST /api/v1/nlp/index/answer/{project_id}`) | **Broken** | Sync/async mismatch + search bugs |
| Qdrant Backend | **Broken / Legacy** | Factory kwarg mismatch + missing `await`s |

### Confirmed Bugs

| # | File & Location | Symbol / Function | Description & Root Cause |
|---|---|---|---|
| 1 | `src/routes/nlp.py:58-60` | `index_project()` | Uses `request.app.vectordb_client` and `request.app.embedding_client` instead of `request.app.state.*`. Raises `AttributeError`. |
| 2 | `src/routes/data.py:164` | `process_endpoint()` | Uses `request.app.vectordb_client` instead of `request.app.state.vectordb_client` when `do_reset == 1`. Raises `AttributeError`. |
| 3 | `src/routes/nlp.py:78` & `PGVectorProvider.py:124` | `index_project()` / `create_collection()` | Passes sequential `chunks_ids = list(range(idx, ...))` starting at `0`, violating `FOREIGN KEY (chunk_id) REFERENCES chunks(chunk_id)` (since `chunks.chunk_id` starts at `1` and may have gaps). Should pass `[c.chunk_id for c in page_chunks]`. |
| 4 | `src/routes/nlp.py:191` & `NLPController.py:88-96` | `answer_rag()` / `answer_rag_question()` | `answer_rag_question` is `def` (sync), but `nlp.py` awaits it (`TypeError`). Inside `answer_rag_question`, `self.search_vector_db_collection(...)` is `async def` but called without `await`, returning a coroutine (`TypeError` on `len()`). |
| 5 | `src/controllers/NLPController.py:67` | `search_vector_db_collection()` | Calls `DocumentTypeEnum.DOCUMENT.QUERY.value`; `DocumentTypeEnum` has no `.QUERY` on `.DOCUMENT`. Should be `DocumentTypeEnum.QUERY.value`. |
| 6 | `src/controllers/NLPController.py:80` | `search_vector_db_collection()` | Passes `vector=vectors` (`List[List[float]]`) instead of `vector=query_vector` (`List[float]`) to `search_by_vector()`. |
| 7 | `src/models/ChunkModel.py:30,48` | `get_chunk()`, `delete_chunks_by_project_id()` | Typo `await session.excute(...)` instead of `execute`. Raises `AttributeError`. |
| 8 | `src/models/ProjectModel.py:48,59` | `get_all_projects()` | Typo `await session.excute(...)` and `.scalars().all()` chained onto unawaited coroutine. |
| 9 | `src/main.py:45` | `lifespan()` | `app.state.db_engine.dispose()` is called without `await` (`AsyncEngine.dispose()` is async). |
| 10 | `src/routes/data.py:81` vs `116` | `upload_data()` / `process_endpoint()` | `upload_data` returns `str(asset_record.asset_id)` as `file_id`, but `process_endpoint` queries `Asset.asset_name == process_request.file_id`. |
| 11 | `src/stores/vectordb/VectorDBProviderFactory.py:15` | `create()` | Passes `qdrant_db_client=...` to `QdrantDBProvider`, which expects `db_client=...` (`TypeError`). |
| 12 | `src/stores/vectordb/providers/QdrantDBProvider.py:46,54,56,74,118` | `delete_collection`, `create_collection`, `insert_one`, `insert_many` | Calls `async def` methods (`self.is_collection_existed`, `self.delete_collection`) without `await`. Also `insert_one` passes `id=[record_id]` (list) instead of scalar. |
| 13 | `src/stores/llm/templates/template_parser.py:15,31` | `set_language()`, `get()` | `set_language(None)` passes `None` to `os.path.join()`; `get()` fallback path on line 31 uses `self.language` instead of `self.default_language`. |
| 14 | `src/stores/llm/providers/CoHereProvider.py:79-81` | `embed_text()` | Compares `document_type == DocumentTypeEnum.QUERY` (Enum vs `str`) and passes `CoHereEnums` Enum instead of `.value`. |
| 15 | `src/stores/vectordb/providers/PGVectorProvider.py:59` | `list_all_collection()` | Uses `LIKE :prefix` without `%` wildcard, and `NLPController` names tables `collection_*`, not `pgvector*`. |
| 16 | `src/routes/nlp.py:129-130` | `get_project_info()` | Returns `INSERT_INTO_VECTORDB_SUCCESS` and `"inserted_items_count"` instead of `VECTORDB_COLLECTION_RETRIEVED` / `"collection_info"`. |

### Potential Issues
- **`PGVectorProvider.search_by_vector` (`PGVectorProvider.py:280`):** Hardcodes cosine distance operator `<=>` even if `VECTOR_DB_DISTANCE_METHOD="dot"` (which creates a `vector_l2_ops` index).
- **`PGVectorProvider.get_collection_info` (`PGVectorProvider.py:74`):** Runs `SELECT COUNT(*) FROM {collection_name}` before checking if `table_data` exists in `pg_tables`, which raises a SQL error if the collection hasn't been created yet.
- **Nested `session.begin()` + extra `session.commit()` (`ProjectModel.py`, `AssetModel.py`, `ChunkModel.py`, `PGVectorProvider.py`):** `ProjectModel.get_project_or_create_one()` opens `async with session.begin():` and then calls `self.create_project()`, which opens a separate session; several methods also call `await session.commit()` right after exiting `async with session.begin():` (which already auto-commits).
- **In-place mutation of `chat_history` (`OpenAIProvider.py:65`):** `generate_text()` appends the user message to the caller's `chat_history` list in-place.
- **Legacy `motor`/`bson`/`pymongo` imports (`AssetModel.py`, `ChunkModel.py`):** Dead imports that would fail if `motor` is removed from `requirements.txt`.

---

## PART 9 — Endpoint Testing & Debugging Roadmap

Run tests in strict dependency order. Assume the server runs at `http://localhost:8000` (`uvicorn src.main:app --reload` from project root).

### Step 1: Environment & Dependency Verification
- Verify `.env` exists and has valid `<POSTGRES_PASSWORD>`, `<OPENAI_API_KEY>`, and `VECTOR_DB_BACKEND="PGVECTOR"`.
- If using `OPENAI_API_URL=http://localhost:11434/v1/`, verify Ollama is running with `qwen2.5:3b` pulled.

### Step 2: Database & Alembic Connectivity
- Start Docker services: `cd docker && docker compose up -d pgvector`.
- Ensure database `minirag` exists in PostgreSQL.
- Verify Alembic state from `src/models/db_schemes/minirag/`: `alembic current` / `alembic upgrade head`.

### Step 3: Application Startup
- Start FastAPI: `uvicorn src.main:app --reload --host 0.0.0.0 --port 8000`.
- **Inspect if it fails:** `lifespan` in `src/main.py` — check PostgreSQL connection, `CREATE EXTENSION IF NOT EXISTS vector`, and `OPENAI_API_KEY` / `Settings` validation.

### Step 4: Health / Base Endpoint
- **Request:**
  ```bash
  curl -X GET http://localhost:8000/api/v1/
  ```
- **Expected (`200 OK`):** `{"app_name": "mini-rag", "app_version": "0.1"}`.

### Step 5: Upload Document
- **Request:**
  ```bash
  curl -X POST http://localhost:8000/api/v1/data/upload/1 \
    -F "file=@/path/to/sample.txt"
  ```
- **Headers:** `Content-Type: multipart/form-data` (auto-set by `-F` / Postman form-data).
- **Expected (`200 OK`):** `{"signal": "file_upload_success", "file_id": "<asset_id>"}`.
- **Failure points:** `400 file_type_not_supported` (check `FILE_ALLOWED_TYPES`), `400 file_size_exceeded`, PostgreSQL connection/table missing.

### Step 6: Process & Chunk Document
- **Request (recommended: omit `file_id` to process all project files, due to Bug #10):**
  ```bash
  curl -X POST http://localhost:8000/api/v1/data/process/1 \
    -H "Content-Type: application/json" \
    -d '{"chunk_size": 100, "overlap_size": 20, "do_reset": 0}'
  ```
- **Expected (`200 OK`):** `{"signal": "processing success", "inserted_chunks": <int>, "processed_files": <int>}`.
- **Failure points:** Passing `do_reset: 1` will currently crash (Bugs #2 & #7). Passing the integer `file_id` from `/upload` will return `400 no_file_found_with_this_id` (Bug #10).

### Step 7: Push Chunks to Vector DB *(Blocked until Bugs #1 & #3 are fixed)*
- **Request:**
  ```bash
  curl -X POST http://localhost:8000/api/v1/nlp/index/push/1 \
    -H "Content-Type: application/json" \
    -d '{"do_reset": 0}'
  ```
- **Expected (`200 OK`):** `{"signal": "insert into vectordb success", "inserted_items_count": <int>}`.
- **Failure points:** Currently crashes with `AttributeError` (`request.app.vectordb_client`) and FK violation (`chunk_id=0`). Also verify `embedding_client` has internet/valid OpenAI key.

### Step 8: Get Vector Index Info *(Run after Step 7 succeeds)*
- **Request:**
  ```bash
  curl -X GET http://localhost:8000/api/v1/nlp/index/info/1
  ```
- **Expected (`200 OK`):** JSON containing `table_info` and `record_count` under `"inserted_items_count"`.

### Step 9: Semantic Search *(Blocked until Bugs #5 & #6 are fixed)*
- **Request:**
  ```bash
  curl -X POST http://localhost:8000/api/v1/nlp/index/search/1 \
    -H "Content-Type: application/json" \
    -d '{"text": "your search query", "limit": 5}'
  ```
- **Expected (`200 OK`):** `{"signal": "vectordb_search_success", "results": [{"text": "...", "score": 0.85}]}`.

### Step 10: RAG Question Answering *(Blocked until Bugs #4, #5, #6 are fixed)*
- **Request:**
  ```bash
  curl -X POST http://localhost:8000/api/v1/nlp/index/answer/1 \
    -H "Content-Type: application/json" \
    -d '{"text": "your question", "limit": 5}'
  ```
- **Expected (`200 OK`):** `{"signal": "rag_answer_success", "answer": "...", "full_prompt": "...", "chat_history": [...]}`.

---

## PART 10 — Final Handover Document

- **Project Purpose:** Minimal FastAPI RAG backend supporting `.txt`/`.pdf` ingestion, chunking, embedding, vector search, and LLM-based Q&A per numeric `project_id`.
- **Current Architecture:** Layered FastAPI (`src/routes/` → `src/controllers/` → `src/models/` + `src/stores/`).
- **Main Technologies:** FastAPI `0.141.1`, SQLAlchemy `2.1.5` (`asyncpg`), Alembic `1.20.0`, PostgreSQL 18 + `pgvector` `0.8.7`, OpenAI SDK `3.19.2`, LangChain `1.3.18` / PyMuPDF `1.28.2`.
- **Important Files:** `src/main.py`, `src/helpers/config.py`, `src/routes/{base,data,nlp}.py`, `src/controllers/NLPController.py`, `src/models/{ProjectModel,AssetModel,ChunkModel}.py`, `src/stores/vectordb/providers/PGVectorProvider.py`, `src/stores/llm/providers/OpenAIProvider.py`.
- **Current Database & Vector DB:** PostgreSQL (`minirag`) via `asyncpg`; `PGVectorProvider` (`VECTOR_DB_BACKEND="PGVECTOR"`) storing vectors in `collection_{size}_{project_id}` tables. Qdrant and MongoDB are legacy/inactive.
- **Current Embedding Provider & Model:** `OpenAIProvider` (`EMBEDDING_BACKEND="OPENAI"`) using `text-embedding-3-small` (`1536` dims). Generation uses `OpenAIProvider` pointed at `OPENAI_API_URL` (`qwen2.5:3b` via local Ollama in `.env`).
- **Implemented Endpoints:** `GET /api/v1/`, `POST /api/v1/data/upload/{project_id}`, `POST /api/v1/data/process/{project_id}`, `POST /api/v1/nlp/index/push/{project_id}`, `GET /api/v1/nlp/index/info/{project_id}`, `POST /api/v1/nlp/index/search/{project_id}`, `POST /api/v1/nlp/index/answer/{project_id}`.
- **Branch & Commit:** `tut-12` @ `32c0ff5` (clean working tree).
- **Last Known Status:** In the middle of migrating vector search and RAG to async `PGVectorProvider` (`tut-12`). Upload and non-reset processing work; `/index/push`, `/index/search`, `/index/answer`, and `do_reset=1` have confirmed runtime bugs.
- **Recommended Next Steps (Priority Order):**
  1. Fix `request.app.state.*` references in `src/routes/nlp.py:58-60` and `src/routes/data.py:164`.
  2. Pass actual `[c.chunk_id for c in page_chunks]` in `src/routes/nlp.py:78-85` to satisfy the `chunks(chunk_id)` foreign key in `PGVectorProvider`.
  3. Fix `answer_rag_question` (`async def` + `await self.search_vector_db_collection(...)`) and `search_vector_db_collection` (`DocumentTypeEnum.QUERY.value` + `vector=query_vector`) in `src/controllers/NLPController.py`.
  4. Fix `session.excute` typos in `src/models/ChunkModel.py` and `src/models/ProjectModel.py`, and `await app.state.db_engine.dispose()` in `src/main.py`.
  5. Align `upload_data` `file_id` return value with `process_endpoint` (`asset_name` vs `asset_id`) and run the Part 9 roadmap end-to-end.
