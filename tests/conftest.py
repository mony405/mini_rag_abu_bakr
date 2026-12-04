"""
Shared fixtures for the Mini RAG test-suite.

Run from the project root (the folder that contains `src/` and `.env`):

    .venv/bin/python -m pytest -v

* Unit tests need nothing external.
* Integration tests (tests/test_api_workflow.py) need the PostgreSQL/PGVector
  container from docker/docker-compose.yml. They replace the LLM clients with
  deterministic fakes, so they need NO API keys and use NO API quota.
* The live test (tests/test_live_rag.py) only runs with RUN_LIVE_TESTS=1 and
  uses the real embedding / generation providers configured in .env.
"""
import asyncio
import contextlib
import hashlib
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import time

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
# pydantic-settings reads ".env" relative to the current working directory
os.chdir(PROJECT_ROOT)

from src.helpers.config import get_settings  # noqa: E402
from src.stores.llm.LLMEnums import OpenAIEnums  # noqa: E402


# --------------------------------------------------------------------------- #
# Fake LLM clients (implement the subset of LLMInterface used by NLPController)
# --------------------------------------------------------------------------- #
class FakeEmbeddingClient:
    """Deterministic bag-of-words hashing embedder.

    Texts that share words get similar vectors, so similarity search returns
    meaningful results without calling any external API.
    """

    def __init__(self, embedding_size: int):
        self.embedding_size = embedding_size
        self.calls = []

    def _embed_one(self, text: str):
        vec = [0.0] * self.embedding_size
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            if len(word) < 3:
                continue
            idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % self.embedding_size
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_text(self, text, document_type: str = None):
        if isinstance(text, str):
            text = [text]
        self.calls.append({"texts": list(text), "document_type": document_type})
        return [self._embed_one(t) for t in text]


class FakeGenerationClient:
    """Records the prompt it receives and returns a fixed answer."""

    def __init__(self):
        self.enums = OpenAIEnums
        self.last_prompt = None
        self.last_chat_history = None

    def process_text(self, text: str):
        return text[:1024].strip()

    def construct_prompt(self, prompt: str, role: str):
        return {"role": role, "content": prompt}

    def generate_text(self, prompt: str, chat_history: list = [], max_output_tokens=None, temperature=None):
        self.last_prompt = prompt
        self.last_chat_history = list(chat_history)
        return "FAKE_ANSWER"


# --------------------------------------------------------------------------- #
# Database helpers
# --------------------------------------------------------------------------- #
def _pg_dsn():
    s = get_settings()
    return dict(user=s.POSTGRES_USERNAME, password=s.POSTGRES_PASSWORD,
                host=s.POSTGRES_HOST, port=s.POSTGRES_PORT,
                database=s.POSTGRES_MAIN_DATABASE)


def db_fetch(sql: str, *args):
    """Run a query on a fresh asyncpg connection and return the rows."""
    import asyncpg

    async def _run():
        conn = await asyncpg.connect(**_pg_dsn())
        try:
            return await conn.fetch(sql, *args)
        finally:
            await conn.close()

    return asyncio.run(_run())


def postgres_available() -> bool:
    try:
        db_fetch("SELECT 1")
        return True
    except Exception:
        return False


def cleanup_project(project_id: int, collection_names: list[str] | None = None):
    """Remove every trace of a test project (vectors, chunks, assets, files).

    Discovers all PGVector collection tables for ``project_id`` from ``pg_tables``
    regardless of the embedding dimension configured in ``.env``, so dropping
    vector tables before deleting ``chunks`` never hits a foreign-key violation.
    """
    rows = db_fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE $1",
        f"collection_%_{project_id}",
    )
    tables_to_drop = {r["tablename"] for r in rows}
    if collection_names:
        tables_to_drop.update(collection_names)

    for tbl in tables_to_drop:
        if not re.fullmatch(r"[A-Za-z0-9_]+", tbl):
            raise ValueError(f"Unsafe table name in cleanup: {tbl!r}")
        db_fetch(f'DROP TABLE IF EXISTS "{tbl}"')

    db_fetch("DELETE FROM chunks WHERE chunk_project_id = $1", project_id)
    db_fetch("DELETE FROM assets WHERE asset_project_id = $1", project_id)
    db_fetch("DELETE FROM projects WHERE project_id = $1", project_id)
    files_dir = os.path.join(PROJECT_ROOT, "src", "assets", "files", str(project_id))
    shutil.rmtree(files_dir, ignore_errors=True)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def run_live_server(env_overrides: dict | None = None, startup_timeout: float = 20.0):
    """Start uvicorn as a subprocess and guarantee clean SIGTERM shutdown."""
    import httpx

    port = _free_port()
    env = os.environ.copy()
    if env_overrides:
        env.update({k: str(v) for k, v in env_overrides.items()})

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + startup_timeout
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"uvicorn exited early ({proc.returncode}):\n{out}")
            try:
                r = httpx.get(f"{base_url}/api/v1/", timeout=1.0)
                if r.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        else:
            raise TimeoutError(f"uvicorn did not become ready within {startup_timeout}s")

        yield base_url, proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if proc.stdout:
            proc.stdout.close()


FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


@pytest.fixture(scope="session")
def sample_doc_path():
    return os.path.join(FIXTURES_DIR, "sample_doc.txt")
