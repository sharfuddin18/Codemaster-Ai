import pytest
from fastapi.testclient import TestClient

from backend.app.llm import installed
from backend.app.main import app
from database.db import get_state, set_state

client = TestClient(app)


def _only(monkeypatch, *names):
    monkeypatch.setattr(installed, "installed_models", lambda refresh=False: list(names))


def test_automatic_choice_falls_back_to_an_installed_model(monkeypatch):
    _only(monkeypatch, "qwen2.5-coder:1.5b")
    assert installed.resolve_model("qwen2.5-coder:7b") == "qwen2.5-coder:1.5b"


def test_a_model_the_user_named_is_never_swapped(monkeypatch):
    _only(monkeypatch, "qwen2.5-coder:7b", "nomic-embed-text:latest")
    with pytest.raises(installed.ModelNotInstalledError) as error:
        installed.resolve_model("mistral:7b-instruct", explicit=True)
    assert "ollama pull mistral:7b-instruct" in str(error.value)
    assert "nomic" not in str(error.value)


def test_short_names_match_but_sizes_do_not():
    names = ["qwen2.5-coder:7b", "llama3.2:latest"]
    assert installed.find_installed("llama3.2", names) == "llama3.2:latest"
    assert installed.find_installed("qwen2.5-coder", names) == "qwen2.5-coder:7b"
    assert installed.find_installed("qwen2.5-coder:1.5b", names) is None


def test_missing_model_is_reported_instead_of_activated():
    set_state(True, agent="")
    response = client.post("/activate-agent", json={"agent_name": "mistral"})
    assert response.status_code == 400
    assert "not installed" in response.json()["detail"]
    assert get_state()["agent"] == ""


def test_choosing_an_agent_is_saved_and_auto_clears_it():
    assert client.post("/activate-agent", json={"agent_name": "qwen2.5-coder"}).json()["agent"] == "qwen2.5-coder:7b"
    client.post("/activate")
    assert get_state()["agent"] == "qwen2.5-coder:7b"
    assert client.post("/activate-agent", json={"agent_name": "auto"}).json()["agent"] == "auto"
    assert get_state()["agent"] == ""


def test_models_endpoint():
    assert client.get("/models").status_code == 200
