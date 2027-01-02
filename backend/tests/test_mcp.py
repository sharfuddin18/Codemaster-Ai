from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient
from backend.app.main import app

# Ensure API is active for endpoints that require activation
app.state.activated = True

client = TestClient(app)


class FakeRetriever:
    def search(self, query, top_k=5, alpha=0.5, min_score=0.0):
        return [{"id": "1", "content": "File: README.md\nsnippet", "hybrid_score": 0.9}][:top_k]


def _mock_provider(text):
    provider = MagicMock()
    provider.is_ready.return_value = True
    provider.generate = AsyncMock(return_value=text)
    return provider


def test_mcp_capabilities():
    resp = client.get("/mcp/capabilities")
    assert resp.status_code == 200
    data = resp.json()
    assert "capabilities" in data
    assert "provider" in data


@patch("backend.app.routes.mcp.get_hybrid_retriever", return_value=FakeRetriever())
def test_mcp_retrieve(_retriever):
    resp = client.post("/mcp/retrieve", json={"query": "sample", "top_k": 3})
    assert resp.status_code == 200
    data = resp.json()
    assert data["query"] == "sample"
    assert data["results"][0]["file"] == "README.md"


@patch("backend.app.routes.generation.get_hybrid_retriever", return_value=FakeRetriever())
@patch("backend.app.routes.generation.LLMFactory.create_provider")
def test_mcp_generate(mock_create_provider, _retriever):
    mock_create_provider.return_value = _mock_provider("def foo():\n    return 1  # [1]")
    resp = client.post("/mcp/generate", json={"prompt": "Create foo", "language": "python"})
    assert resp.status_code == 200
    data = resp.json()
    assert "def foo" in data["code"]
    assert data["provenance"]["cited_indices"] == [1]


@patch("backend.app.routes.generation.get_hybrid_retriever", return_value=FakeRetriever())
@patch("backend.app.routes.generation.LLMFactory.create_provider")
def test_mcp_fix(mock_create_provider, _retriever):
    mock_create_provider.return_value = _mock_provider("def foo():\n    return 2")
    resp = client.post("/mcp/fix", json={"file_code": "def foo():\n    pass", "instructions": "add return"})
    assert resp.status_code == 200
    assert "return 2" in resp.json()["code"]
