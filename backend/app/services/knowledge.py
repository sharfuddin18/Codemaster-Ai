"""The library of files Codemaster has learned from.

The list of folders is in data/sources.json. Their vectors are cached in
data/index.db, so a restart or refresh only re-reads files that changed.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

from ..config import PROJECT_DIR, data_dir, settings
from ..utils.vector_engine import CodeVectorEngine, IndexConfig
from .hybrid_retriever import HybridRetriever
from .vector_service import VectorService

logger = logging.getLogger("codemaster-ai")


class KnowledgeBase:
    def __init__(self, folder: Path | None = None):
        self._folder = folder
        self._lock = threading.RLock()
        self._engine: CodeVectorEngine | None = None
        self._retriever: HybridRetriever | None = None

    @property
    def folder(self) -> Path:
        return self._folder or data_dir()

    @property
    def _sources_file(self) -> Path:
        return self.folder / "sources.json"

    def sources(self) -> list[Path]:
        try:
            saved = json.loads(self._sources_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        return [Path(item) for item in saved]

    def _save_sources(self, sources: list[Path]) -> None:
        temp = self._sources_file.with_suffix(".tmp")
        temp.write_text(json.dumps([str(item) for item in sources], indent=2), encoding="utf-8")
        os.replace(temp, self._sources_file)

    def _build(self, sources: list[Path]) -> tuple[CodeVectorEngine, HybridRetriever]:
        engine = CodeVectorEngine(
            config=IndexConfig(
                source_dirs=[item for item in sources if item.exists()],
                cache_db_path=self.folder / "index.db",
            ),
            build_on_init=False,
        )
        engine.build_index()
        retriever = HybridRetriever(dense_vector_engine=VectorService(engine=engine))
        retriever.index_documents(
            [{"id": str(number), "content": chunk} for number, chunk in enumerate(engine.chunks, start=1)]
        )
        return engine, retriever

    def retriever(self) -> HybridRetriever:
        """Return the search index, loading it from the cache on first use."""
        with self._lock:
            if self._retriever is None:
                self._engine, self._retriever = self._build(self.sources())
            return self._retriever

    def refresh(self) -> dict:
        """Pick up new, changed and deleted files."""
        with self._lock:
            self._engine, self._retriever = self._build(self.sources())
            return self.status()

    def add(self, path: str | Path) -> dict:
        target = Path(path).expanduser()
        if not target.is_absolute():
            raise ValueError("Give the full path, for example C:\\Users\\you\\my-project")
        target = target.resolve()
        if not target.exists():
            raise FileNotFoundError(f"Not found: {target}")
        if target == Path(target.anchor) or target == Path.home():
            raise ValueError("That is too much to learn at once. Choose a single project folder.")
        if target in (self.folder, self.folder.parent) and self.folder.parent == PROJECT_DIR:
            raise ValueError("That is Codemaster's own folder. Choose one of your projects or notes folders.")
        with self._lock:
            current = self.sources()
            if any(target == item or item in target.parents for item in current):
                return self.refresh()  # already covered
            sources = [item for item in current if target not in item.parents] + [target]
            engine, retriever = self._build(sources)  # saved only if it worked
            self._save_sources(sources)
            self._engine, self._retriever = engine, retriever
            return self.status()

    def remove(self, path: str | Path) -> dict:
        """Forget a folder. The folder itself is not touched."""
        target = Path(path).expanduser().resolve()
        with self._lock:
            sources = self.sources()
            if target not in sources:
                raise FileNotFoundError(f"Codemaster has not learned: {target}")
            self._save_sources([item for item in sources if item != target])
            return self.refresh()

    def status(self) -> dict:
        with self._lock:
            sources = self.sources()
            if sources and self._engine is None:
                self.retriever()
            files = self._engine.file_chunks if self._engine else {}
            rows = []
            for source in sources:
                mine = [path for path in files if path == source or source in path.parents]
                rows.append({
                    "path": str(source),
                    "found": source.exists(),
                    "files": len(mine),
                    "chunks": sum(files[path] for path in mine),
                })
            return {
                "sources": rows,
                "files": len(files),
                "chunks": sum(files.values()),
                "files_read": self._engine.embedded_files if self._engine else 0,
                "skipped": (self._engine.skipped if self._engine else [])[:50],
                "embedding_model": settings.EMBED_MODEL if settings.EMBEDDINGS != "hash" else "hash",
            }


knowledge = KnowledgeBase()
