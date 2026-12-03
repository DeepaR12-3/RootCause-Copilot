"""FAISS vector index on disk. Chunk text and metadata live in PostgreSQL; FAISS holds only vectors."""
import threading
from pathlib import Path

import numpy as np

from app.rag.embedder import DIMENSION


class VectorStore:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "chunks.faiss"
        self.directory = directory
        self._lock = threading.Lock()
        self._index = None

    def _load(self):
        import faiss

        if self._index is None:
            if self.path.exists():
                # faiss.read_index can't open non-ASCII paths on Windows, so read bytes ourselves.
                data = np.frombuffer(self.path.read_bytes(), dtype=np.uint8)
                self._index = faiss.deserialize_index(data)
            else:
                self._index = faiss.IndexIDMap(faiss.IndexFlatIP(DIMENSION))
        return self._index

    def _save(self) -> None:
        import faiss

        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_bytes(faiss.serialize_index(self._index).tobytes())
        temporary.replace(self.path)

    def add(self, ids: list[int], vectors: np.ndarray) -> None:
        with self._lock:
            self._load().add_with_ids(vectors, np.array(ids, dtype=np.int64))
            self._save()

    def remove(self, ids: list[int]) -> None:
        with self._lock:
            self._load().remove_ids(np.array(ids, dtype=np.int64))
            self._save()

    def search(self, vector: np.ndarray, k: int) -> list[tuple[int, float]]:
        with self._lock:
            index = self._load()
            if index.ntotal == 0:
                return []
            scores, ids = index.search(vector.reshape(1, -1), min(k, index.ntotal))
        return [(int(i), float(s)) for i, s in zip(ids[0], scores[0], strict=True) if i != -1]

    def count(self) -> int:
        with self._lock:
            return int(self._load().ntotal)

    def clear(self) -> None:
        with self._lock:
            self._index = None
            self.path.unlink(missing_ok=True)
