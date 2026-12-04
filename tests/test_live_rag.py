"""
Live provider & end-to-end server tests using real Cohere generation +
real Cohere embeddings + real PostgreSQL/PGVector + real Uvicorn process.

Run explicitly with:
    RUN_LIVE_TESTS=1 .venv/bin/python -m pytest tests/test_live_rag.py -v
"""
import io
import os

import fitz
import httpx
import pytest

from src.helpers.config import get_settings
from src.stores.llm.providers.CoHereProvider import CoHereProvider
from src.stores.llm.LLMEnums import DocumentTypeEnum
from tests.conftest import cleanup_project, db_fetch, postgres_available, run_live_server

RUN_LIVE = os.getenv("RUN_LIVE_TESTS") == "1"
SETTINGS = get_settings()

pytestmark = [
    pytest.mark.skipif(not RUN_LIVE, reason="Set RUN_LIVE_TESTS=1 to run live Cohere API tests"),
    pytest.mark.skipif(not postgres_available(), reason="PostgreSQL is not reachable"),
    pytest.mark.skipif(not (SETTINGS.COHERE_API_KEY and SETTINGS.COHERE_API_KEY.strip()),
                       reason="COHERE_API_KEY is not configured"),
]

COHERE_GEN_MODEL = "command-r-08-2024"
COHERE_EMB_MODEL = "embed-multilingual-light-v3.0"
COHERE_EMB_SIZE = 384


def test_live_cohere_provider_embeddings_and_generation():
    provider = CoHereProvider(api_key=SETTINGS.COHERE_API_KEY)
    provider.set_embedding_model(COHERE_EMB_MODEL, COHERE_EMB_SIZE)
    provider.set_generation_model(COHERE_GEN_MODEL)

    doc_vecs = provider.embed_text(["Zephyr Orchard was founded in 1987."],
                                   document_type=DocumentTypeEnum.DOCUMENT.value)
    query_vecs = provider.embed_text("When was Zephyr Orchard founded?",
                                     document_type=DocumentTypeEnum.QUERY.value)
    assert len(doc_vecs) == 1 and len(doc_vecs[0]) == COHERE_EMB_SIZE
    assert len(query_vecs) == 1 and len(query_vecs[0]) == COHERE_EMB_SIZE

    answer = provider.generate_text(
        prompt="Context: Zephyr Orchard was founded in 1987 by Amira Haddad.\nQuestion: Who founded it?",
        chat_history=[provider.construct_prompt("Answer concisely using only the context.", provider.enums.SYSTEM.value)],
    )
    assert answer and "Amira" in answer


def test_live_e2e_rag_txt_and_pdf_with_clean_shutdown(sample_doc_path):
    p_txt, p_pdf = 990101, 990102
    cleanup_project(p_txt)
    cleanup_project(p_pdf)

    env_overrides = {
        "GENERATION_BACKEND": "COHERE",
        "EMBEDDING_BACKEND": "COHERE",
        "GENERATION_MODEL_ID": COHERE_GEN_MODEL,
        "EMBEDDING_MODEL_ID": COHERE_EMB_MODEL,
        "EMBEDDING_MODEL_SIZE": str(COHERE_EMB_SIZE),
        "VECTOR_DB_BACKEND": "PGVECTOR",
    }

    try:
        with run_live_server(env_overrides=env_overrides) as (base_url, proc):
            # 1. Base health endpoint
            r = httpx.get(f"{base_url}/api/v1/", timeout=5.0)
            assert r.status_code == 200

            # 2. TXT end-to-end RAG workflow
            assert httpx.get(f"{base_url}/api/v1/nlp/index/info/{p_txt}", timeout=5.0).status_code == 400

            with open(sample_doc_path, "rb") as f:
                r = httpx.post(
                    f"{base_url}/api/v1/data/upload/{p_txt}",
                    files={"file": ("sample_doc.txt", f, "text/plain")},
                    timeout=10.0,
                )
            assert r.status_code == 200
            file_id = r.json()["file_id"]

            r = httpx.post(
                f"{base_url}/api/v1/data/process/{p_txt}",
                json={"file_id": file_id, "chunk_size": 200, "overlap_size": 0, "do_reset": 1},
                timeout=10.0,
            )
            assert r.status_code == 200
            n_chunks = r.json()["inserted_chunks"]
            assert n_chunks >= 2

            r = httpx.post(f"{base_url}/api/v1/nlp/index/push/{p_txt}", json={"do_reset": 1}, timeout=30.0)
            assert r.status_code == 200 and r.json()["inserted_items_count"] == n_chunks

            vecs = db_fetch(
                f"SELECT chunk_id, vector_dims(vector) AS d FROM collection_{COHERE_EMB_SIZE}_{p_txt}"
            )
            assert len(vecs) == n_chunks and all(v["d"] == COHERE_EMB_SIZE for v in vecs)

            r = httpx.get(f"{base_url}/api/v1/nlp/index/info/{p_txt}", timeout=5.0)
            assert r.status_code == 200
            assert r.json()["collection_info"]["record_count"] == n_chunks

            r = httpx.post(
                f"{base_url}/api/v1/nlp/index/search/{p_txt}",
                json={"text": "When does harvest season begin?", "limit": 2},
                timeout=20.0,
            )
            assert r.status_code == 200
            assert "September" in r.json()["results"][0]["text"]

            r = httpx.post(
                f"{base_url}/api/v1/nlp/index/answer/{p_txt}",
                json={"text": "Who founded Zephyr Orchard and when?", "limit": 3},
                timeout=30.0,
            )
            assert r.status_code == 200
            ans = r.json()
            assert ans["signal"] == "rag_answer_success"
            assert "Amira Haddad" in ans["answer"]
            assert "1987" in ans["answer"]
            assert "Amira Haddad" in ans["full_prompt"]

            # 3. PDF end-to-end RAG workflow
            pdf = fitz.open()
            page = pdf.new_page()
            page.insert_text(
                (72, 72),
                "Cobalt Harbor is a historic lighthouse built in 1924.\nIts beacon shines for 18 nautical miles.",
            )
            pdf_bytes = pdf.tobytes()
            pdf.close()

            r = httpx.post(
                f"{base_url}/api/v1/data/upload/{p_pdf}",
                files={"file": ("harbor.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
                timeout=10.0,
            )
            assert r.status_code == 200
            pdf_file_id = r.json()["file_id"]

            r = httpx.post(
                f"{base_url}/api/v1/data/process/{p_pdf}",
                json={"file_id": pdf_file_id, "chunk_size": 200, "do_reset": 1},
                timeout=10.0,
            )
            assert r.status_code == 200 and r.json()["inserted_chunks"] >= 1

            r = httpx.post(f"{base_url}/api/v1/nlp/index/push/{p_pdf}", json={"do_reset": 1}, timeout=30.0)
            assert r.status_code == 200

            r = httpx.post(
                f"{base_url}/api/v1/nlp/index/answer/{p_pdf}",
                json={"text": "In what year was Cobalt Harbor built?", "limit": 2},
                timeout=30.0,
            )
            assert r.status_code == 200
            assert "1924" in r.json()["answer"]

        # Context manager exited -> uvicorn must already be terminated cleanly
        assert proc.poll() is not None
    finally:
        cleanup_project(p_txt)
        cleanup_project(p_pdf)
