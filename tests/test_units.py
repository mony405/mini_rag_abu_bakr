"""Unit tests: no database, no network."""
import asyncio
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from cohere.errors import TooManyRequestsError, UnauthorizedError
from pydantic import ValidationError

from src.controllers.ProcessController import ProcessController, Document
from src.controllers.DataController import DataController
from src.routes.schemas.nlp import SearchRequest
from src.routes.schemas.data import ProcessRequest
from src.stores.llm.templates.template_parser import TemplateParser
from src.stores.llm.providers.CoHereProvider import CoHereProvider
from src.stores.llm.providers.OpenAIProvider import OpenAIProvider
from src.stores.llm.LLMProviderFactory import LLMProviderFactory
from src.stores.llm.LLMEnums import DocumentTypeEnum
from src.stores.llm.LLMErrors import (
    LLMAuthenticationError,
    LLMRateLimitError,
    LLMUnavailableError,
    LLMUpstreamError,
)
from src.stores.vectordb.VectorDBEnums import PgVectorDistanceMethodEnums
from src.stores.vectordb.VectorDBProviderFactory import VectorDBProviderFactory
from src.stores.vectordb.providers.QdrantDBProvider import QdrantDBProvider
from src.stores.vectordb.providers.PGVectorProvider import PGVectorProvider
from src.helpers.config import Settings, get_settings


# ---------------------------- chunking --------------------------------------
def _splitter():
    # bypass __init__ (which creates a project folder on disk)
    return ProcessController.__new__(ProcessController)


def test_splitter_never_produces_empty_chunks():
    pc = _splitter()
    # 30-char lines, chunk_size 30 -> each line closes a chunk exactly,
    # leaving an empty remainder that used to be stored as an empty chunk
    lines = ["a" * 29, "b" * 29, "c" * 29]
    chunks = pc.process_simpler_splitter(texts=["\n".join(lines)], metadatas=[{}], chunk_size=30)
    assert len(chunks) == 3
    assert all(c.page_content.strip() for c in chunks)


def test_splitter_empty_document_returns_no_chunks():
    pc = _splitter()
    assert pc.process_simpler_splitter(texts=[""], metadatas=[{}], chunk_size=100) == []


def test_splitter_keeps_all_text_in_order():
    pc = _splitter()
    text = "line one here\nline two here\nline three here\nlast"
    chunks = pc.process_simpler_splitter(texts=[text], metadatas=[{}], chunk_size=20)
    joined = "\n".join(c.page_content for c in chunks)
    assert joined.split("\n") == ["line one here", "line two here", "line three here", "last"]


def test_process_file_content_uses_documents():
    pc = _splitter()
    docs = [Document(page_content="hello world\nsecond line", metadata={"page": 0})]
    chunks = pc.process_file_content(file_content=docs, file_id="x.txt", chunk_size=5)
    assert [c.page_content for c in chunks] == ["hello world", "second line"]


# ---------------------------- request schemas -------------------------------
def test_search_request_rejects_empty_text_and_bad_limit():
    with pytest.raises(ValidationError):
        SearchRequest(text="")
    with pytest.raises(ValidationError):
        SearchRequest(text="hi", limit=0)
    with pytest.raises(ValidationError):
        SearchRequest(text="hi", limit=-1)
    assert SearchRequest(text="hi").limit == 5


def test_process_request_validation():
    with pytest.raises(ValidationError):
        ProcessRequest(chunk_size=0)
    with pytest.raises(ValidationError):
        ProcessRequest(overlap_size=-1)
    req = ProcessRequest()
    assert (req.file_id, req.chunk_size, req.overlap_size, req.do_reset) == (None, 100, 20, 0)


# ---------------------------- template parser -------------------------------
def test_template_parser_none_language_falls_back_to_default():
    tp = TemplateParser(language=None, default_language="en")
    assert tp.language == "en"


def test_template_parser_unknown_language_falls_back_to_default():
    tp = TemplateParser(language="xx", default_language="en")
    assert tp.language == "en"
    assert "Question" in tp.get("rag", "footer_prompt", {"query": "q"})


def test_template_parser_substitutes_vars():
    tp = TemplateParser(language="en")
    out = tp.get("rag", "document_prompt", {"doc_num": 3, "chunk_text": "CTX"})
    assert "Document No: 3" in out and "CTX" in out
    assert tp.get("missing_group", "x") is None


def test_template_parser_arabic():
    tp = TemplateParser(language="ar")
    assert "$query" not in tp.get("rag", "footer_prompt", {"query": "سؤال"})


# ---------------------------- Cohere provider -------------------------------
def _cohere_with_mock():
    provider = CoHereProvider(api_key="test-key")
    provider.set_embedding_model("embed-test", 4)
    provider.client = MagicMock()
    provider.client.embed.return_value = SimpleNamespace(
        embeddings=SimpleNamespace(float=[[0.1, 0.2, 0.3, 0.4]]))
    return provider


def test_cohere_query_uses_search_query_input_type():
    provider = _cohere_with_mock()
    provider.embed_text("what?", document_type=DocumentTypeEnum.QUERY.value)
    assert provider.client.embed.call_args.kwargs["input_type"] == "search_query"


def test_cohere_document_uses_search_document_input_type():
    provider = _cohere_with_mock()
    provider.embed_text(["doc"], document_type=DocumentTypeEnum.DOCUMENT.value)
    assert provider.client.embed.call_args.kwargs["input_type"] == "search_document"


def test_cohere_embed_error_mapping():
    provider = _cohere_with_mock()
    provider.client.embed.side_effect = UnauthorizedError(body={"message": "bad key"})
    with pytest.raises(LLMAuthenticationError) as exc:
        provider.embed_text("x")
    assert exc.value.status_code == 502

    provider.client.embed.side_effect = TooManyRequestsError(body={"message": "slow down"})
    with pytest.raises(LLMRateLimitError) as exc:
        provider.embed_text("x")
    assert exc.value.status_code == 503

    provider.client.embed.side_effect = httpx.ConnectError("offline")
    with pytest.raises(LLMUnavailableError) as exc:
        provider.embed_text("x")
    assert exc.value.status_code == 503

    provider.client.embed.side_effect = RuntimeError("boom")
    with pytest.raises(LLMUpstreamError) as exc:
        provider.embed_text("x")
    assert exc.value.status_code == 502


def test_cohere_generation_does_not_truncate_long_rag_prompt():
    provider = CoHereProvider(api_key="test-key", default_input_max_characters=50)
    provider.set_generation_model("command-r-08-2024")
    provider.client = MagicMock()
    provider.client.chat.return_value = SimpleNamespace(text="Answer")
    long_prompt = "context " * 20 + "## Question: What is X?"
    out = provider.generate_text(long_prompt, chat_history=[{"role": "SYSTEM", "text": "sys"}])
    assert out == "Answer"
    assert provider.client.chat.call_args.kwargs["message"] == long_prompt


def test_llm_provider_factory_selects_cohere_and_openai():
    s = get_settings()
    factory = LLMProviderFactory(s)
    assert isinstance(factory.create("COHERE"), CoHereProvider)
    assert isinstance(factory.create("OPENAI"), OpenAIProvider)
    assert factory.create("UNKNOWN") is None


def test_settings_allows_missing_openai_key_when_using_cohere(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    s = Settings(
        _env_file=None,
        APP_NAME="mini-rag",
        APP_VERSION="0.1",
        FILE_ALLOWED_TYPES=["text/plain"],
        FILE_MAX_SIZE=10,
        FILE_DEFAULT_CHUNK_SIZE=1024,
        POSTGRES_USERNAME="postgres",
        POSTGRES_PASSWORD="pw",
        POSTGRES_HOST="localhost",
        POSTGRES_PORT=5432,
        POSTGRES_MAIN_DATABASE="minirag",
        GENERATION_BACKEND="COHERE",
        EMBEDDING_BACKEND="COHERE",
        COHERE_API_KEY="test-key",
        VECTOR_DB_BACKEND="PGVECTOR",
    )
    assert s.OPENAI_API_KEY is None
    assert s.GENERATION_BACKEND == "COHERE"


# ---------------------------- misc ------------------------------------------
def test_pgvector_dot_distance_uses_inner_product_ops():
    assert PgVectorDistanceMethodEnums.DOT.value == "vector_ip_ops"
    assert PgVectorDistanceMethodEnums.COSINE.value == "vector_cosine_ops"


def test_clean_file_name():
    dc = DataController()
    assert dc.get_clean_file_name("my file (1).txt") == "my_file_1.txt"


def test_validate_uploaded_file_allows_none_size():
    dc = DataController()
    fake_file = SimpleNamespace(content_type="text/plain", size=None)
    is_valid, signal = dc.validate_uploaded_file(fake_file)
    assert is_valid is True and signal == "file_upload_success"


def test_vectordb_factory_creates_qdrant_and_pgvector():
    factory = VectorDBProviderFactory(config=get_settings(), db_client=None)
    assert isinstance(factory.create("QDRANT"), QdrantDBProvider)
    assert isinstance(factory.create("PGVECTOR"), PGVectorProvider)


# ---------------------------- Qdrant provider -------------------------------
def test_qdrant_provider_lifecycle():
    async def run():
        p = QdrantDBProvider(db_client=tempfile.mkdtemp(), distance_method="cosine",
                             default_vector_size=4)
        await p.connect()
        assert await p.get_collection_info("c1") is None
        assert await p.search_by_vector("c1", [1, 0, 0, 0], 2) is None
        assert await p.create_collection("c1", embedding_size=4) is True
        assert await p.create_collection("c1", embedding_size=4) is False  # already exists
        assert await p.insert_many("c1", ["a", "b"], [[1, 0, 0, 0], [0, 1, 0, 0]],
                                   metadata=[{}, {}], record_ids=[10, 11]) is True
        assert await p.insert_one("c1", "c", [0, 0, 1, 0], record_id=12) is True
        res = await p.search_by_vector("c1", [1, 0, 0, 0], 1)
        assert res[0].text == "a"
        # reset drops and recreates the collection
        assert await p.create_collection("c1", embedding_size=4, do_reset=True) is True
        assert p.client.count("c1").count == 0
        await p.disconnect()

    asyncio.run(run())
