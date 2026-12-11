"""
AutoInfra: Vector Index Builder
Constructs and persists dense vector indexes (FAISS IndexFlatIP) for fast inner-product similarity search.
"""

import json
import os
from pathlib import Path
from typing import List, Dict, Any, Tuple
import numpy as np


class FlatIPIndex:
    """
    Lightweight, exact drop-in replacement for faiss.IndexFlatIP.
    Used when FAISS C-extension is unavailable on the runtime platform.
    Computes exact matrix dot products on L2-normalized vectors (Cosine Similarity).
    """

    def __init__(self, d: int = 384):
        self.d = d
        self.vectors = np.empty((0, d), dtype=np.float32)

    @property
    def ntotal(self) -> int:
        return self.vectors.shape[0]

    def add(self, x: np.ndarray) -> None:
        x = np.ascontiguousarray(x, dtype=np.float32)
        if len(self.vectors) == 0:
            self.vectors = x
        else:
            self.vectors = np.vstack([self.vectors, x])

    def search(self, xq: np.ndarray, k: int) -> Tuple[np.ndarray, np.ndarray]:
        """
        Returns (distances, indices) for top-k inner products.
        xq: (N, d) query matrix.
        """
        if self.ntotal == 0:
            return np.zeros((len(xq), 0), dtype=np.float32), np.zeros((len(xq), 0), dtype=np.int64)

        xq = np.ascontiguousarray(xq, dtype=np.float32)
        k = min(k, self.ntotal)

        # Inner product on normalized vectors: shape (N, total_docs)
        sim_scores = np.dot(xq, self.vectors.T)

        # Top-k indices
        topk_indices = np.argsort(-sim_scores, axis=1)[:, :k]
        topk_scores = np.take_along_axis(sim_scores, topk_indices, axis=1)

        return topk_scores.astype(np.float32), topk_indices.astype(np.int64)

    def save(self, filepath: str | Path) -> None:
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        np.save(filepath, self.vectors)

    @classmethod
    def load(cls, filepath: str | Path) -> "FlatIPIndex":
        filepath = Path(filepath)
        # If saved as .npy or binary
        if not str(filepath).endswith(".npy"):
            npy_path = filepath.with_suffix(".npy")
            if npy_path.exists():
                filepath = npy_path

        vectors = np.load(filepath)
        idx = cls(d=vectors.shape[1])
        idx.vectors = vectors
        return idx


class VectorIndexBuilder:
    """
    Builds and manages persistence of the 384d FAISS IndexFlatIP and associated metadata.
    """

    def __init__(self, dimension: int = 384):
        self.dimension = dimension
        self.index = None
        self._use_faiss = False

        try:
            import faiss
            self.index = faiss.IndexFlatIP(dimension)
            self._use_faiss = True
        except ImportError:
            self.index = FlatIPIndex(dimension)
            self._use_faiss = False

    def build_index(
        self,
        vectors: np.ndarray,
        chunks: List[Dict[str, Any]],
        output_dir: str | Path = "outputs/faiss_index",
    ) -> Dict[str, Any]:
        """
        Builds the FAISS index from normalized vectors, associates chunk metadata,
        and persists index files to disk.
        """
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        # Add vectors to index
        self.index.add(vectors)

        index_file = out_path / "manuals.index"
        meta_file = out_path / "chunk_metadata.json"

        # Save index
        if self._use_faiss:
            import faiss
            faiss.write_index(self.index, str(index_file))
            # Portable copy of the same vectors (committed to git; used when FAISS is not installed).
            np.save(out_path / "manuals.index.npy", np.ascontiguousarray(vectors, dtype=np.float32))
        else:
            self.index.save(index_file)
            # Also ensure exact manuals.index filename exists
            npy_file = index_file.with_suffix(".index.npy")
            if npy_file.exists() and not index_file.exists():
                import shutil
                shutil.copyfile(npy_file, index_file)
            elif index_file.with_suffix(".npy").exists() and not index_file.exists():
                import shutil
                shutil.copyfile(index_file.with_suffix(".npy"), index_file)

        # Save metadata mapping (0-indexed to match FAISS row IDs)
        metadata_map = {
            str(i): chunk for i, chunk in enumerate(chunks)
        }
        with open(meta_file, "w", encoding="utf-8") as f:
            json.dump(metadata_map, f, indent=2)

        return {
            "total_chunks": len(chunks),
            "index_dimension": self.dimension,
            "index_path": str(index_file),
            "metadata_path": str(meta_file),
            "engine": "faiss" if self._use_faiss else "native_flat_ip",
        }

    @staticmethod
    def load_index_and_metadata(
        index_path: str | Path = "outputs/faiss_index/manuals.index",
        metadata_path: str | Path = "outputs/faiss_index/chunk_metadata.json",
    ) -> Tuple[Any, Dict[str, Any]]:
        """
        Loads the index and chunk metadata mapping from disk.
        """
        index_path = Path(index_path)
        metadata_path = Path(metadata_path)

        if not index_path.exists() and not index_path.with_suffix(".npy").exists():
            raise FileNotFoundError(f"FAISS index not found at {index_path}")
        if not metadata_path.exists():
            raise FileNotFoundError(f"Chunk metadata not found at {metadata_path}")

        index = None
        try:
            import faiss
            index = faiss.read_index(str(index_path))
        except Exception:
            index = FlatIPIndex.load(index_path)

        with open(metadata_path, "r", encoding="utf-8") as f:
            metadata = json.load(f)

        return index, metadata
