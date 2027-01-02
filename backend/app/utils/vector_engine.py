"""Local FAISS vector index over folders of code and notes."""
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import faiss
import numpy as np

from ..services.cache_service import VectorCacheService
from .embeddings import embed, embedding_name

logger = logging.getLogger("codemaster-ai")

MAX_FILE_BYTES = 1_000_000
CHUNK_LINES = 35
CHUNK_OVERLAP = 7
CHUNK_CHARS = 1600
ALWAYS_EXCLUDED = {
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".dart_tool",
    ".gradle", ".idea", ".next", "dist", "build", "site-packages",
}
# Names that usually hold passwords or keys. They are never read into the index.
SECRET_WORDS = ("credential", "secret", "password", "id_rsa", "id_ed25519", "service-account")


@dataclass
class IndexConfig:
    """Which files are indexed, and where the embedding cache is kept."""

    source_dir: Optional[str | Path] = None
    source_dirs: List[str | Path] = field(default_factory=list)
    exclude_paths: List[str] = field(default_factory=list)
    supported_extensions: set[str] = field(
        default_factory=lambda: {
            ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c", ".h", ".cpp", ".hpp",
            ".cs", ".php", ".rb", ".sh", ".ps1", ".sql", ".md", ".txt", ".html", ".css", ".dart",
            ".kt", ".swift", ".yaml", ".yml", ".toml",
        }
    )
    cache_db_path: Optional[str | Path] = None
    persist_path: Optional[str | Path] = None


class CodeVectorEngine:
    """Splits files into chunks, embeds them and searches them with FAISS."""

    INITIALIZING = "INITIALIZING"
    READY = "READY"
    FAILED = "FAILED"

    def __init__(
        self,
        source_dir: Optional[str | Path] = None,
        config: Optional[IndexConfig] = None,
        build_on_init: bool = True,
    ):
        self.config = config or IndexConfig(source_dir=source_dir)
        listed = [*self.config.source_dirs, self.config.source_dir or source_dir]
        self.sources: List[Path] = list(dict.fromkeys(Path(item).resolve() for item in listed if item))
        self.index = None
        self.chunks: List[str] = []
        self.file_chunks: dict[Path, int] = {}
        self.skipped: List[str] = []
        self.embedded_files = 0
        self._state = self.INITIALIZING
        self._embedding_dimension: Optional[int] = None
        self.cache = (
            VectorCacheService(str(self.config.cache_db_path)) if self.config.cache_db_path is not None else None
        )
        if build_on_init and self.sources:
            self.build_index()

    def _encode_texts(self, texts: List[str]) -> np.ndarray:
        return embed(texts)

    def encode_query(self, query: str) -> np.ndarray:
        return embed([query], query=True)

    def _wanted(self, path: Path) -> bool:
        if path.suffix.lower() not in self.config.supported_extensions:
            return False
        name = path.name.lower()
        if any(word in name for word in SECRET_WORDS):
            self.skipped.append(f"{path} (may hold passwords or keys)")
            return False
        if path.stat().st_size > MAX_FILE_BYTES:
            self.skipped.append(f"{path} (larger than 1 MB)")
            return False
        return True

    def _iter_source_files(self) -> List[Path]:
        excluded = ALWAYS_EXCLUDED | set(self.config.exclude_paths)
        found: dict[Path, None] = {}
        for source in self.sources:
            if source.is_file():
                if self._wanted(source):
                    found[source] = None
                continue
            for folder, subfolders, names in os.walk(source):
                subfolders[:] = sorted(name for name in subfolders if name not in excluded)
                for name in sorted(names):
                    path = Path(folder) / name
                    try:
                        if self._wanted(path):
                            found[path] = None
                    except OSError as exc:
                        self.skipped.append(f"{path} ({exc.strerror})")
        return list(found)

    def _label(self, path: Path) -> str:
        """Name a file as 'folder/inside/file.py', readable and the same on every run."""
        source = next((item for item in self.sources if path == item or item in path.parents), path.parent)
        return path.name if source == path else (Path(source.name) / path.relative_to(source)).as_posix()

    @staticmethod
    def _chunk_text(text: str) -> List[tuple[int, int, str]]:
        """Return (first line, last line, text) pieces that overlap slightly."""
        lines = text.splitlines()
        pieces: List[tuple[int, int, str]] = []
        start = 0
        while start < len(lines):
            end, size = start, 0
            while end < len(lines) and end - start < CHUNK_LINES:
                size += len(lines[end]) + 1
                if size > CHUNK_CHARS and end > start:
                    break
                end += 1
            piece = "\n".join(lines[start:end])
            # One very long line (a minified file, a long paragraph) is cut by length
            for offset in range(0, max(len(piece), 1), CHUNK_CHARS):
                part = piece[offset:offset + CHUNK_CHARS]
                if part.strip():
                    pieces.append((start + 1, end, part))
            if end >= len(lines):
                break
            start = max(start + 1, end - CHUNK_OVERLAP)
        return pieces

    def _build_file_chunks(self, file_path: Path) -> tuple[List[str], np.ndarray]:
        raw = file_path.read_bytes()
        empty = np.empty((0, 0), dtype="float32")
        if b"\0" in raw[:4096]:
            self.skipped.append(f"{file_path} (not a text file)")
            return [], empty
        label = self._label(file_path)
        text = raw.decode("utf-8-sig", errors="replace")
        contexts = [f"File: {label} (lines {a}-{b})\n{piece}" for a, b, piece in self._chunk_text(text)]
        if not contexts:
            return [], empty

        if self.cache is None:
            return contexts, self._encode_texts(contexts)

        key, digest = str(file_path), self.cache.compute_file_hash(str(file_path))
        if self.cache.is_file_unchanged(key, digest):
            cached = dict(self.cache.get_cached_embeddings(key))
            if all(context in cached for context in contexts):
                return contexts, np.asarray([cached[context] for context in contexts], dtype="float32")
        embeddings = self._encode_texts(contexts)
        self.embedded_files += 1
        self.cache.save_file_embeddings(
            key, digest, [(context, row.tolist()) for context, row in zip(contexts, embeddings)]
        )
        return contexts, embeddings

    def build_index(self, source_dir: Optional[str | Path] = None) -> None:
        """Build the index. Files that have not changed are reused from the cache."""
        self._state = self.INITIALIZING
        self.chunks, self.file_chunks, self.skipped = [], {}, []
        self.index, self._embedding_dimension, self.embedded_files = None, None, 0
        if source_dir is not None:
            self.sources = [Path(source_dir).resolve()]
        try:
            if self.cache is not None:
                self.cache.use_model(embedding_name())
            files = self._iter_source_files()
            if self.cache is not None:
                self.cache.remove_missing_files(str(path) for path in files)
            blocks: List[np.ndarray] = []
            for file_path in files:
                try:
                    contexts, embeddings = self._build_file_chunks(file_path)
                except OSError as exc:
                    self.skipped.append(f"{file_path} ({exc.strerror})")
                    continue
                except Exception as exc:
                    raise RuntimeError(f"Vector indexing failed for {file_path}: {exc}") from exc
                if contexts:
                    self.chunks.extend(contexts)
                    self.file_chunks[file_path] = len(contexts)
                    blocks.append(embeddings)
            if blocks:
                matrix = np.vstack(blocks).astype("float32")
                self._embedding_dimension = matrix.shape[1]
                self.index = faiss.IndexFlatIP(matrix.shape[1])
                self.index.add(matrix)
            self._state = self.READY
        except Exception:
            self._state = self.FAILED
            raise

    def persist(self, path: Optional[str | Path] = None) -> Path:
        """Export the FAISS index and its text as two files."""
        if self._state != self.READY or self.index is None:
            raise RuntimeError("CodeVectorEngine is not ready for persistence")
        target = Path(path or self.config.persist_path or "vector_index")
        target.parent.mkdir(parents=True, exist_ok=True)
        index_path = target.with_suffix(".faiss")
        faiss.write_index(self.index, str(index_path))
        metadata = {
            "model_name": embedding_name(),
            "embedding_dimension": self._embedding_dimension,
            "chunks": self.chunks,
        }
        target.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        return index_path

    def load(self, path: Optional[str | Path] = None) -> None:
        """Load an exported index, refusing one that is damaged or from another model."""
        target = Path(path or self.config.persist_path or "vector_index")
        index_path, metadata_path = target.with_suffix(".faiss"), target.with_suffix(".json")
        if not index_path.exists() or not metadata_path.exists():
            raise FileNotFoundError(f"Persisted vector index is incomplete: {target}")
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            chunks = metadata.get("chunks")
            if not isinstance(chunks, list) or not all(isinstance(chunk, str) for chunk in chunks):
                raise ValueError("Persisted vector metadata is invalid")
            if metadata.get("model_name") != embedding_name():
                raise ValueError("Persisted vector index was made with another embedding model")
            index = faiss.read_index(str(index_path))
            if index.ntotal != len(chunks) or index.d != metadata.get("embedding_dimension"):
                raise ValueError("Persisted vector index and metadata do not match")
        except Exception:
            self._state = self.FAILED
            raise
        self.index, self.chunks, self._embedding_dimension = index, chunks, index.d
        self._state = self.READY

    def search_context(self, query: str, top_k: int = 3) -> List[str]:
        if self._state != self.READY:
            raise RuntimeError("CodeVectorEngine is not ready for search")
        if not isinstance(query, str) or not query.strip() or not isinstance(top_k, int) or top_k < 1:
            return []
        if self.index is None:
            return []
        _, found = self.index.search(self.encode_query(query), min(top_k, len(self.chunks)))
        return [self.chunks[int(position)] for position in found[0] if position >= 0]
