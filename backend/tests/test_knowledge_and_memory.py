from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.agents.prompts import BASE, system_prompt
from backend.app.config import ollama_url, settings
from backend.app.main import app
from backend.app.routes import generation
from backend.app.services.knowledge import KnowledgeBase
from backend.app.services.memory import Memory, memory
from backend.app.utils.helpers import clean_llm_markdown
from backend.app.utils.vector_engine import CodeVectorEngine


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "shop"
    (folder / "node_modules").mkdir(parents=True)
    (folder / "billing.py").write_text("def invoice_total(items):\n    return sum(items)\n", encoding="utf-8")
    (folder / "notes.md").write_text("The bakery opens at seven every morning.\n", encoding="utf-8")
    (folder / "node_modules" / "junk.js").write_text("junk", encoding="utf-8")
    (folder / "secrets.yaml").write_text("password: hunter2", encoding="utf-8")
    return folder


@pytest.fixture
def library(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    return KnowledgeBase(data)


@pytest.fixture
def model(monkeypatch):
    """A stand-in model. Set model.generate.return_value to choose its answer."""
    provider = MagicMock()
    provider.is_ready.return_value = True
    provider.generate = AsyncMock(return_value="ok")
    monkeypatch.setattr(generation.LLMFactory, "create", lambda decision: (provider, decision.model))
    monkeypatch.setattr(generation, "build_context_prompt", lambda query, minimum: ("", {}))
    app.state.activated = True
    memory.clear("default")
    for fact in memory.facts():
        memory.forget(fact["id"])
    return provider


# --- your files ---


def test_learn_search_and_skip_private_files(library, project):
    status = library.add(project)
    assert status["files"] == 2
    assert any("secrets.yaml" in item for item in status["skipped"])
    best = library.retriever().search("invoice_total", top_k=1)[0]
    assert best["content"].startswith("File: shop/billing.py (lines 1-2)")
    assert "similarity" in best


def test_only_changed_files_are_read_again(library, project):
    assert library.add(project)["files_read"] == 2
    assert KnowledgeBase(library.folder).refresh()["files_read"] == 0  # as after a restart
    (project / "billing.py").write_text("def refund(order):\n    return order\n", encoding="utf-8")
    (project / "notes.md").unlink()
    status = library.refresh()
    assert (status["files_read"], status["files"]) == (1, 1)
    assert all("invoice_total" not in doc["content"] for doc in library.retriever().search("invoice_total"))


def test_forgetting_a_folder_leaves_the_files_alone(library, project):
    library.add(project)
    assert library.remove(project)["files"] == 0
    assert (project / "billing.py").exists()
    assert library.retriever().search("invoice_total") == []
    with pytest.raises(FileNotFoundError):
        library.remove(project)


def test_unsafe_or_wrong_folders_are_refused(library, tmp_path):
    from pathlib import Path

    for bad in (Path.home(), Path(tmp_path.anchor), Path("relative")):
        with pytest.raises(ValueError):
            library.add(bad)
    with pytest.raises(FileNotFoundError):
        library.add(tmp_path / "missing")
    assert library.sources() == []


def test_a_folder_is_not_indexed_twice(library, project):
    inner = project / "inner"
    inner.mkdir()
    (inner / "a.py").write_text("a = 1\n", encoding="utf-8")
    library.add(inner)
    library.add(project)
    library.add(inner)
    assert library.sources() == [project.resolve()]
    assert library.status()["files"] == 3


def test_changing_the_search_model_rebuilds_the_index(library, project, monkeypatch):
    library.add(project)
    monkeypatch.setattr("backend.app.utils.vector_engine.embedding_name", lambda: "another-model")
    assert library.refresh()["files_read"] == 2


def test_chunks_cover_every_line_and_stay_small():
    text = "\n".join(f"line {number}" for number in range(1, 201)) + "\n" + "x" * 9000
    pieces = CodeVectorEngine._chunk_text(text)
    covered = {line for first, last, _ in pieces for line in range(first, last + 1)}
    assert covered == set(range(1, 202))
    assert max(len(piece) for _, _, piece in pieces) <= 1600
    assert sum(piece.count("x") for _, _, piece in pieces) >= 9000


def test_weak_matches_are_dropped():
    weak = {"similarity": 0.5, "bm25_score": 1.0, "content": "def load_user(): recursion"}
    assert generation._is_relevant({"similarity": 0.6}, "anything", 0.6)
    assert not generation._is_relevant(weak, "explain recursion", 0.6)
    assert generation._is_relevant(weak, "what does load_user do", 0.6)


# --- memory ---


def test_memory_survives_a_restart_and_keeps_sessions_apart(tmp_path):
    path = tmp_path / "memory.db"
    Memory(path).add_turn("a", "my word is BLUEMANGO", "noted")
    Memory(path).remember("I use Python 3.12")
    reopened = Memory(path)
    assert "BLUEMANGO" in reopened.prompt("a")
    assert "BLUEMANGO" not in reopened.prompt("b")
    assert "Python 3.12" in reopened.prompt("b")
    assert reopened.clear("a") == 1
    assert reopened.facts()


def test_long_history_keeps_the_newest(tmp_path):
    store = Memory(tmp_path / "memory.db")
    for number in range(6):
        store.add_turn("a", f"question {number} " + "q" * 2000, "a" * 2000)
    text = store.prompt("a")
    assert "question 5" in text and "question 0" not in text
    assert len(text) <= settings.HISTORY_CHARS + 200


def test_next_question_sees_the_previous_one(model):
    client = TestClient(app)
    client.post("/ask", json={"question": "My secret word is BLUEMANGO"})
    client.post("/generate-code", json={"prompt": "print my secret word"})
    assert "BLUEMANGO" in model.generate.await_args.args[0]
    client.post("/generate-code", json={"prompt": "write a fibonacci generator"})
    assert "BLUEMANGO" not in model.generate.await_args.args[0]
    client.delete("/memory")
    client.post("/ask", json={"question": "What is my secret word?"})
    assert "BLUEMANGO" not in model.generate.await_args.args[0]


# --- answers ---


def test_only_the_rules_that_apply_are_sent():
    assert system_prompt("reverse a string") == BASE
    assert "PyJWT" in system_prompt("write a login check") and "Pandas" not in system_prompt("write a login check")


def test_fast_uses_the_small_model(model):
    data = TestClient(app).post("/ask", json={"question": "hi", "model": "fast"}).json()
    assert data["model_used"] == settings.FAST_MODEL


@pytest.mark.parametrize("raw", [
    "```python\nx = 1\n```",
    "Here is the code:\n\n```python\nx = 1\n```\nHope it helps!",
    "Sure:\n```python\nx = 1",
    "x = 1",
])
def test_code_is_kept_whatever_surrounds_it(raw):
    assert clean_llm_markdown(raw) == "x = 1"


def test_broken_python_is_sent_back_once(model):
    model.generate.side_effect = ["def f(:\n  pass", "def f():\n    pass"]
    data = TestClient(app).post("/generate-code", json={"prompt": "a function", "language": "python"}).json()
    assert data["code"] == "def f():\n    pass"
    assert data["check"] == "Python basic check passed"
    assert model.generate.await_count == 2


def test_python_that_stays_broken_is_labelled(model):
    model.generate.return_value = "def f(:"
    data = TestClient(app).post("/generate-code", json={"prompt": "a function", "language": "python"}).json()
    assert data["check"].startswith("Python error")
    assert data["confidence"] == 0.1


def test_undefined_names_are_found_without_false_alarms():
    assert "GST_RATE" in generation._python_error("def f(x):\n    return x * GST_RATE", whole=True)
    assert generation._python_error("def f(x):\n    return x * GST_RATE", whole=False) is None
    fine = """
import os.path as p, json
from typing import *
"""
    assert generation._python_error(fine + "print(Anything)", whole=True) is None
    fine = """
import collections.abc, sys as system
class Node[T]:
    def put(self, *args: int, key=None, **rest):
        global counter
        counter = [a for a in args if (n := a) > 0]
        try:
            return lambda q: (q, n, key, rest, collections, system, Node, T, __name__)
        except ValueError as exc:
            print(exc)
match sys_args:
    case [first, *others]: print(first, others)
    case {"a": one, **more}: print(one, more)
"""
    assert generation._python_error("sys_args = []" + fine, whole=True) is None


def test_python_is_checked_when_the_model_was_chosen_by_hand(model):
    client = TestClient(app)
    client.post("/activate-agent", json={"agent_name": "qwen2.5-coder"})
    data = client.post("/generate-code", json={"prompt": "a python function"}).json()
    client.post("/activate-agent", json={"agent_name": "auto"})
    assert data["check"]


def test_a_failed_or_empty_fix_is_an_error_not_a_success(model):
    client = TestClient(app)
    model.generate.side_effect = RuntimeError("model crashed")
    assert client.post("/fix-code", json={"file_code": "x = ("}).status_code == 500
    model.generate.side_effect = None
    model.generate.return_value = "  "
    assert client.post("/fix-code", json={"file_code": "x = ("}).status_code == 502


def test_an_unchanged_fix_says_so(model):
    model.generate.return_value = "x = 1"
    data = TestClient(app).post("/fix-code", json={"file_code": "x = 1\n", "file_path": "a.py"}).json()
    assert data["explanation"].startswith("No change was made")
    assert data["patch"] is None


@pytest.mark.parametrize(("value", "expected"), [
    ("0.0.0.0:11434", "http://127.0.0.1:11434"),
    ("http://127.0.0.1", "http://127.0.0.1:11434"),
    ("http://example.test:1234/", "http://example.test:1234"),
])
def test_ollama_address_is_understood_in_any_form(monkeypatch, value, expected):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.setenv("OLLAMA_HOST", value)
    assert ollama_url() == expected
