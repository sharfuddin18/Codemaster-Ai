"""Test setup. Tests never touch the real data folder, and never need Ollama."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

root_dir = Path(__file__).parent.absolute()
for folder in (root_dir, root_dir / "backend", root_dir / "backend" / "app"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

# Set before the app is imported, because its settings are read at import
os.environ["CODEMASTER_DATA_DIR"] = tempfile.mkdtemp(prefix="codemaster-tests-")
os.environ["EMBEDDINGS"] = "hash"


@pytest.fixture(autouse=True)
def known_models(request, monkeypatch):
    """Pretend these models are installed, whatever is on this computer."""
    if "live_ollama_client" in request.fixturenames:
        return
    names = ["qwen2.5-coder:7b", "qwen2.5-coder:1.5b", "nomic-embed-text:latest"]
    for module in ("backend.app.llm.installed", "app.llm.installed"):
        monkeypatch.setattr(f"{module}.installed_models", lambda refresh=False: names)
