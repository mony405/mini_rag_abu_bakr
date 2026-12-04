"""
Integration tests: every API endpoint + the complete RAG workflows, executed
against the real FastAPI app, the real PostgreSQL database and the real
PGVector provider. Only the LLM clients are replaced by deterministic fakes
(see conftest.py) so these tests need no API keys.

Requires: PostgreSQL/PGVector running (docker compose) and VECTOR_DB_BACKEND=PGVECTOR.
"""
import io

import pytest
from fastapi.testclient import TestClient

from tests.conftest import (FakeEmbeddingClient, FakeGenerationClient, cleanup_project,
                            db_fetch, postgres_available)
from src.helpers.config import get_settings
from src.stores.llm.LLMErrors import LLMAuthenticationError, LLMRateLimitError, LLMUnavailableError

pytestmark = pytest.mark.skipif(not postgres_available(), reason="PostgreSQL is not reachable")

SETTINGS = get_settings()
SIZE = SETTINGS.EMBEDDING_MODEL_SIZE

# dedicated project ids so real data is never touched
P_MAIN, P_MULTI, P_EMPTY, P_NOFILES, P_NOINDEX, P_PAGING, P_PDF = 990001, 990002, 990003, 990004, 990005, 990006, 990007
ALL_TEST_PROJECTS = [P_MAIN, P_MULTI, P_EMPTY, P_NOFILES, P_NOINDEX, P_PAGING, P_PDF]


def collection(project_id):
    return f"collection_{SIZE}_{project_id}"


@pytest.fixture(scope="module")
def client():
    if SETTINGS.VECTOR_DB_BACKEND != "PGVECTOR":
        pytest.skip("integration tests target the PGVECTOR backend")
    for p in ALL_TEST_PROJECTS:
        cleanup_project(p)
    from src.main import app
    with TestClient(app) as c:          # runs the FastAPI lifespan (startup/shutdown)
        app.state.embedding_client = FakeEmbeddingClient(embedding_size=SIZE)
        app.state.generation_client = FakeGenerationClient()
        c.app_state = app.state
        yield c
    for p in ALL_TEST_PROJECTS:
        cleanup_project(p)


def upload(client, project_id, path=None, content=None, name="doc.txt", ctype="text/plain"):
    data = open(path, "rb").read() if path else content
    return client.post(f"/api/v1/data/upload/{project_id}",
                       files={"file": (name, io.BytesIO(data), ctype)})


# --------------------------------------------------------------------------- #
def test_welcome(client):
    r = client.get("/api/v1/")
    assert r.status_code == 200
    assert r.json() == {"app_name": SETTINGS.APP_NAME, "app_version": SETTINGS.APP_VERSION}


def test_startup_initialised_state(client):
    st = client.app_state
    for attr in ["db_engine", "db_client", "generation_client", "embedding_client",
                 "vectordb_client", "template_parser"]:
        assert getattr(st, attr, None) is not None, attr
    assert st.vectordb_client.default_vector_size == SIZE
    assert db_fetch("SELECT extname FROM pg_extension WHERE extname='vector'")


# --------------------------------------------------------------------------- #
def test_complete_rag_workflow(client, sample_doc_path):
    import os
    emb = client.app_state.embedding_client
    gen = client.app_state.generation_client

    # ---- A. ingestion: upload ------------------------------------------------
    r = upload(client, P_MAIN, path=sample_doc_path, name="sample doc.txt")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["signal"] == "file_upload_success"
    file_id, asset_id = body["file_id"], body["asset_id"]
    assert file_id.endswith("_sample_doc.txt")          # cleaned + random prefix

    saved = os.path.join("src", "assets", "files", str(P_MAIN), file_id)
    assert os.path.exists(saved)
    assert open(saved, "rb").read() == open(sample_doc_path, "rb").read()

    asset = db_fetch("SELECT * FROM assets WHERE asset_id=$1", asset_id)[0]
    assert asset["asset_name"] == file_id
    assert asset["asset_project_id"] == P_MAIN
    assert asset["asset_type"] == "file"
    assert asset["asset_size"] == os.path.getsize(sample_doc_path)
    assert db_fetch("SELECT 1 FROM projects WHERE project_id=$1", P_MAIN)

    # ---- A. ingestion: process using the file_id returned by upload ----------
    r = client.post(f"/api/v1/data/process/{P_MAIN}",
                    json={"file_id": file_id, "chunk_size": 200, "overlap_size": 0})
    assert r.status_code == 200, r.text
    n = r.json()["inserted_chunks"]
    assert r.json()["processed_files"] == 1 and n > 1

    chunks = db_fetch("SELECT * FROM chunks WHERE chunk_project_id=$1 ORDER BY chunk_id", P_MAIN)
    assert len(chunks) == n
    assert [c["chunk_order"] for c in chunks] == list(range(1, n + 1))
    assert all(c["chunk_asset_id"] == asset_id for c in chunks)
    assert all(c["chunk_text"].strip() for c in chunks)
    source_lines = [l.strip() for l in open(sample_doc_path).read().split("\n") if len(l.strip()) > 1]
    assert "\n".join(c["chunk_text"] for c in chunks).split("\n") == source_lines

    # ---- B. indexing ----------------------------------------------------------
    r = client.get(f"/api/v1/nlp/index/info/{P_MAIN}")
    assert r.status_code == 400 and r.json()["signal"] == "vectordb_collection_not_found"

    emb.calls.clear()
    r = client.post(f"/api/v1/nlp/index/push/{P_MAIN}", json={"do_reset": 1})
    assert r.status_code == 200, r.text
    assert r.json() == {"signal": "insert into vectordb success", "inserted_items_count": n}
    assert all(c["document_type"] == "document" for c in emb.calls)

    vecs = db_fetch(f"SELECT chunk_id, text, vector_dims(vector) AS d FROM {collection(P_MAIN)} ORDER BY chunk_id")
    assert [v["chunk_id"] for v in vecs] == [c["chunk_id"] for c in chunks]   # real chunk ids
    assert [v["text"] for v in vecs] == [c["chunk_text"] for c in chunks]
    assert all(v["d"] == SIZE for v in vecs)

    # pushing again without reset must not duplicate vectors
    r = client.post(f"/api/v1/nlp/index/push/{P_MAIN}", json={"do_reset": 0})
    assert r.status_code == 200
    cnt = db_fetch(f"SELECT COUNT(*) c, COUNT(DISTINCT chunk_id) d FROM {collection(P_MAIN)}")[0]
    assert (cnt["c"], cnt["d"]) == (n, n)

    r = client.get(f"/api/v1/nlp/index/info/{P_MAIN}")
    assert r.status_code == 200
    info = r.json()
    assert info["signal"] == "vectordb_collection_retrieved"
    assert info["collection_info"]["record_count"] == n
    assert info["collection_info"]["table_info"]["tablename"] == collection(P_MAIN)

    # ---- C. semantic search ---------------------------------------------------
    emb.calls.clear()
    r = client.post(f"/api/v1/nlp/index/search/{P_MAIN}",
                    json={"text": "When does harvest season begin in September?", "limit": 2})
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert r.json()["signal"] == "vectordb_search_success"
    assert len(results) == 2
    assert "Harvest season" in results[0]["text"]
    assert results[0]["score"] >= results[1]["score"]
    assert emb.calls[0]["document_type"] == "query"
    assert len(emb.calls[0]["texts"]) == 1

    # ---- D. RAG answer --------------------------------------------------------
    question = "Who founded the orchard and in which year was it founded?"
    r = client.post(f"/api/v1/nlp/index/answer/{P_MAIN}", json={"text": question, "limit": 2})
    assert r.status_code == 200, r.text
    ans = r.json()
    assert ans["signal"] == "rag_answer_success"
    assert ans["answer"] == "FAKE_ANSWER"
    assert "Amira Haddad" in ans["full_prompt"]           # retrieved context is in the prompt
    assert "## Document No: 1" in ans["full_prompt"]
    assert question in ans["full_prompt"]
    assert ans["chat_history"][0]["role"] == "system"
    assert gen.last_prompt == ans["full_prompt"]          # the prompt really went to the LLM

    # ---- reset on re-processing ---------------------------------------------
    old_ids = {c["chunk_id"] for c in chunks}
    r = client.post(f"/api/v1/data/process/{P_MAIN}", json={"chunk_size": 200, "do_reset": 1})
    assert r.status_code == 200 and r.json()["inserted_chunks"] == n
    new_chunks = db_fetch("SELECT chunk_id FROM chunks WHERE chunk_project_id=$1", P_MAIN)
    assert len(new_chunks) == n and old_ids.isdisjoint({c["chunk_id"] for c in new_chunks})
    assert not db_fetch("SELECT 1 FROM pg_tables WHERE tablename=$1", collection(P_MAIN))

    r = client.post(f"/api/v1/nlp/index/push/{P_MAIN}", json={"do_reset": 0})
    assert r.status_code == 200 and r.json()["inserted_items_count"] == n


def test_indexing_pagination_covers_every_chunk_once(client):
    # > 50 chunks forces several pages in /index/push (page_size=50)
    content = "\n".join(f"line number {i} talks about topic {i}" for i in range(130)).encode()
    assert upload(client, P_PAGING, content=content, name="many.txt").status_code == 200
    r = client.post(f"/api/v1/data/process/{P_PAGING}", json={"chunk_size": 1})
    assert r.status_code == 200 and r.json()["inserted_chunks"] == 130
    r = client.post(f"/api/v1/nlp/index/push/{P_PAGING}", json={"do_reset": 1})
    assert r.status_code == 200 and r.json()["inserted_items_count"] == 130
    db_ids = sorted(c["chunk_id"] for c in db_fetch("SELECT chunk_id FROM chunks WHERE chunk_project_id=$1", P_PAGING))
    vec_ids = sorted(v["chunk_id"] for v in db_fetch(f"SELECT chunk_id FROM {collection(P_PAGING)}"))
    assert vec_ids == db_ids


def test_process_all_files_skips_empty_file(client, sample_doc_path):
    assert upload(client, P_MULTI, path=sample_doc_path).status_code == 200
    assert upload(client, P_MULTI, content=b"", name="empty.txt").status_code == 200
    r = client.post(f"/api/v1/data/process/{P_MULTI}", json={"chunk_size": 200})
    assert r.status_code == 200, r.text
    assert r.json()["processed_files"] == 1
    assert not db_fetch("SELECT 1 FROM chunks WHERE chunk_project_id=$1 AND btrim(chunk_text)=''", P_MULTI)
    r = client.post(f"/api/v1/nlp/index/push/{P_MULTI}", json={"do_reset": 1})
    assert r.status_code == 200


def test_process_only_empty_file_fails_cleanly(client):
    r = upload(client, P_EMPTY, content=b"", name="empty.txt")
    r = client.post(f"/api/v1/data/process/{P_EMPTY}", json={"file_id": r.json()["file_id"]})
    assert r.status_code == 400 and r.json()["signal"] == "processing_failed"
    assert not db_fetch("SELECT 1 FROM chunks WHERE chunk_project_id=$1", P_EMPTY)


# ------------------------------ error cases -------------------------------- #
def test_upload_rejects_unsupported_type(client):
    r = upload(client, P_NOFILES, content=b"a,b", name="x.csv", ctype="text/csv")
    assert r.status_code == 400 and r.json()["signal"] == "file_type_not_supported"


def test_upload_rejects_too_large_file(client):
    big = b"a" * (SETTINGS.FILE_MAX_SIZE * 1048576 + 1)
    r = upload(client, P_NOFILES, content=big, name="big.txt")
    assert r.status_code == 400 and r.json()["signal"] == "file_size_exceeded"


def test_upload_missing_file_field(client):
    assert client.post(f"/api/v1/data/upload/{P_NOFILES}").status_code == 422


def test_invalid_project_id(client):
    assert client.get("/api/v1/nlp/index/info/abc").status_code == 422
    assert client.post("/api/v1/data/process/abc", json={}).status_code == 422


def test_process_unknown_file_id(client):
    r = client.post(f"/api/v1/data/process/{P_NOFILES}", json={"file_id": "does_not_exist.txt"})
    assert r.status_code == 400 and r.json()["signal"] == "no_file_found_with_this_id"


def test_process_project_without_files(client):
    r = client.post(f"/api/v1/data/process/{P_NOFILES}", json={})
    assert r.status_code == 400 and r.json()["signal"] == "not_found_files"


def test_process_invalid_chunk_size(client):
    assert client.post(f"/api/v1/data/process/{P_NOFILES}", json={"chunk_size": 0}).status_code == 422


def test_search_validation(client):
    url = f"/api/v1/nlp/index/search/{P_MAIN}"
    assert client.post(url, json={"text": ""}).status_code == 422
    assert client.post(url, json={"text": "x", "limit": 0}).status_code == 422
    assert client.post(url, json={"text": "x", "limit": -1}).status_code == 422
    assert client.post(url, json={"limit": 2}).status_code == 422


def test_search_and_answer_on_unindexed_project(client):
    r = client.post(f"/api/v1/nlp/index/search/{P_NOINDEX}", json={"text": "anything"})
    assert r.status_code == 400 and r.json()["signal"] == "vectordb_search_error"
    r = client.post(f"/api/v1/nlp/index/answer/{P_NOINDEX}", json={"text": "anything"})
    assert r.status_code == 400 and r.json()["signal"] == "rag_answer_error"
    r = client.get(f"/api/v1/nlp/index/info/{P_NOINDEX}")
    assert r.status_code == 400 and r.json()["signal"] == "vectordb_collection_not_found"


def test_push_reports_error_when_embedding_fails(client, monkeypatch):
    emb = client.app_state.embedding_client
    monkeypatch.setattr(emb, "embed_text", lambda *a, **k: None)
    r = client.post(f"/api/v1/nlp/index/push/{P_MAIN}", json={"do_reset": 0})
    assert r.status_code == 400 and r.json()["signal"] == "insert into vectordb error"


def test_answer_reports_error_when_generation_fails(client, monkeypatch):
    gen = client.app_state.generation_client
    monkeypatch.setattr(gen, "generate_text", lambda *a, **k: None)
    r = client.post(f"/api/v1/nlp/index/answer/{P_MAIN}", json={"text": "orchard founder"})
    assert r.status_code == 400 and r.json()["signal"] == "rag_answer_error"


def test_pdf_upload_process_index_search_answer(client):
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Cobalt Harbor is an old lighthouse built in 1924.\nIts beacon is visible for 18 nautical miles.")
    pdf_bytes = doc.tobytes()
    doc.close()

    r = upload(client, P_PDF, content=pdf_bytes, name="harbor.pdf", ctype="application/pdf")
    assert r.status_code == 200, r.text
    file_id = r.json()["file_id"]
    assert file_id.endswith("_harbor.pdf")

    r = client.post(f"/api/v1/data/process/{P_PDF}", json={"file_id": file_id, "chunk_size": 200})
    assert r.status_code == 200 and r.json()["inserted_chunks"] >= 1

    r = client.post(f"/api/v1/nlp/index/push/{P_PDF}", json={"do_reset": 1})
    assert r.status_code == 200 and r.json()["inserted_items_count"] >= 1

    r = client.post(f"/api/v1/nlp/index/search/{P_PDF}", json={"text": "When was Cobalt Harbor built?", "limit": 2})
    assert r.status_code == 200
    assert "1924" in r.json()["results"][0]["text"]

    r = client.post(f"/api/v1/nlp/index/answer/{P_PDF}", json={"text": "When was Cobalt Harbor built?", "limit": 2})
    assert r.status_code == 200
    assert "1924" in r.json()["full_prompt"]


def test_push_search_answer_map_llm_provider_errors(client, monkeypatch):
    emb = client.app_state.embedding_client
    gen = client.app_state.generation_client

    def raise_auth(*a, **k):
        raise LLMAuthenticationError("bad key")

    def raise_rate(*a, **k):
        raise LLMRateLimitError("rate limited")

    def raise_unavail(*a, **k):
        raise LLMUnavailableError("offline")

    monkeypatch.setattr(emb, "embed_text", raise_auth)
    r = client.post(f"/api/v1/nlp/index/push/{P_MAIN}", json={"do_reset": 0})
    assert r.status_code == 502 and r.json()["signal"] == "insert into vectordb error"

    monkeypatch.setattr(emb, "embed_text", raise_rate)
    r = client.post(f"/api/v1/nlp/index/search/{P_MAIN}", json={"text": "orchard"})
    assert r.status_code == 503 and r.json()["signal"] == "vectordb_search_error"

    monkeypatch.undo()
    monkeypatch.setattr(gen, "generate_text", raise_unavail)
    r = client.post(f"/api/v1/nlp/index/answer/{P_MAIN}", json={"text": "orchard founder"})
    assert r.status_code == 503 and r.json()["signal"] == "rag_answer_error"


def test_cleanup_project_handles_mismatched_dimension_collection(client):
    """Regression test: cleanup_project must drop vector tables of ANY dimension."""
    p_tmp = 990999
    cleanup_project(p_tmp)
    try:
        assert upload(client, p_tmp, content=b"hello world\nsecond line", name="tmp.txt").status_code == 200
        assert client.post(f"/api/v1/data/process/{p_tmp}", json={"chunk_size": 200}).status_code == 200
        chunk_id = db_fetch("SELECT chunk_id FROM chunks WHERE chunk_project_id=$1 LIMIT 1", p_tmp)[0]["chunk_id"]

        # Create a collection whose dimension (4) does NOT match .env's EMBEDDING_MODEL_SIZE
        mismatched_table = f"collection_4_{p_tmp}"
        db_fetch(
            f'CREATE TABLE "{mismatched_table}" ('
            "id bigserial PRIMARY KEY, text text, vector vector(4), "
            "metadata jsonb DEFAULT '{}', chunk_id integer REFERENCES chunks(chunk_id))"
        )
        db_fetch(
            f'INSERT INTO "{mismatched_table}" (text, vector, chunk_id) VALUES ($1, $2, $3)',
            "hello world", "[1,0,0,0]", chunk_id,
        )

        cleanup_project(p_tmp)

        assert not db_fetch("SELECT 1 FROM pg_tables WHERE tablename=$1", mismatched_table)
        assert not db_fetch("SELECT 1 FROM chunks WHERE chunk_project_id=$1", p_tmp)
        assert not db_fetch("SELECT 1 FROM assets WHERE asset_project_id=$1", p_tmp)
        assert not db_fetch("SELECT 1 FROM projects WHERE project_id=$1", p_tmp)
    finally:
        cleanup_project(p_tmp, collection_names=[f"collection_4_{p_tmp}"])
