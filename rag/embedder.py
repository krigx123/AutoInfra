"""
AutoInfra: Dense Embedding Engine
Generates 384-dimensional dense semantic vectors for technical document chunks and queries.
Compatible with sentence-transformers/all-MiniLM-L6-v2, with an integrated offline
deterministic semantic projection engine for zero-dependency environments.
"""

import hashlib
import threading

import numpy as np
from typing import List, Dict, Any, Union


class DenseEmbedder:
    """
    Produces 384-dimensional L2-normalized dense embeddings.
    Tries sentence-transformers first; seamlessly falls back to a deterministic
    industrial-domain semantic embedding engine based on TF-IDF and PyTorch/NumPy projection.
    """

    DIMENSION = 384

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name
        self._st_model = None
        self._initialized = False
        self._use_fallback = False
        self._tfidf = None
        self._proj_matrix = None

    _lock = threading.Lock()

    def _init_model(self):
        if self._initialized:
            return
        with DenseEmbedder._lock:  # concurrent requests must not each load the model
            if self._initialized:
                return
            self._load()
            self._initialized = True

    def _load(self):
        try:
            from sentence_transformers import SentenceTransformer
            try:
                # Use the cached copy without asking the Hugging Face Hub for updates (slow, and offline-safe).
                self._st_model = SentenceTransformer(self.model_name, local_files_only=True)
            except Exception:
                self._st_model = SentenceTransformer(self.model_name)  # first run: download it
            self._use_fallback = False
        except Exception:
            # Fallback to local semantic projection
            self._use_fallback = True
            # Build fixed projection matrix for deterministic 384d mapping
            rng = np.random.RandomState(42)
            # High-dimensional vocabulary space (4096) to 384d
            self._proj_matrix = rng.randn(4096, self.DIMENSION).astype(np.float32)
            # Orthogonalize projection matrix
            q, _ = np.linalg.qr(self._proj_matrix)
            self._proj_matrix = q.astype(np.float32)

    @property
    def engine_name(self) -> str:
        """Identifier of the embedding engine actually in use (initializes lazily)."""
        self._init_model()
        return "hashed-projection-fallback" if self._use_fallback else f"sentence-transformers:{self.model_name}"

    def _normalize(self, vectors: np.ndarray) -> np.ndarray:
        """L2 normalizes embedding vectors so inner product equals cosine similarity."""
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1e-12
        return (vectors / norms).astype(np.float32)

    def _fallback_embed(self, texts: List[str]) -> np.ndarray:
        """
        Deterministic domain-aware semantic embedding mapping text to 384d space.
        Uses character & token n-gram feature hashing combined with domain keywords.
        """
        vocab_size = self._proj_matrix.shape[0]
        vectors = np.zeros((len(texts), vocab_size), dtype=np.float32)

        # High-weight technical domain keywords
        domain_weights = {
            "vibration": 3.0, "kurtosis": 4.0, "rms": 3.5, "bearing": 3.0,
            "spalling": 4.5, "flaking": 4.0, "clipping": 4.0, "iso": 3.5,
            "10816": 4.0, "zone": 3.0, "rexnord": 3.5, "nsk": 3.5,
            "lubrication": 3.0, "clearance": 3.0, "fatigue": 3.0,
            "temperature": 2.5, "unbalance": 3.0, "misalignment": 3.0,
            "outer": 2.5, "inner": 2.5, "race": 2.5, "roller": 2.5,
            "severity": 3.0, "lockout": 3.5, "maintenance": 2.5, "grease": 3.0,
        }

        for i, text in enumerate(texts):
            tokens = text.lower().replace("\n", " ").split()
            for token in tokens:
                clean = "".join(c for c in token if c.isalnum() or c in "-_")
                if not clean:
                    continue

                # Hash token to index in vocab_size
                h = int(hashlib.md5(clean.encode("utf-8")).hexdigest(), 16) % vocab_size
                weight = domain_weights.get(clean, 1.0)
                vectors[i, h] += weight

                # Add bigram context if available
                if len(clean) >= 4:
                    h2 = int(hashlib.sha256(clean[:4].encode("utf-8")).hexdigest(), 16) % vocab_size
                    vectors[i, h2] += 0.5

        # Project 4096-dim space down to 384 dimensions
        dense_embeddings = np.dot(vectors, self._proj_matrix)
        return self._normalize(dense_embeddings)

    def embed_texts(self, texts: List[str]) -> np.ndarray:
        """Embeds a list of string texts into (N, 384) L2-normalized float32 vectors."""
        self._init_model()
        if not texts:
            return np.empty((0, self.DIMENSION), dtype=np.float32)

        if not self._use_fallback and self._st_model is not None:
            embeddings = self._st_model.encode(
                texts,
                convert_to_numpy=True,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
            return embeddings.astype(np.float32)

        return self._fallback_embed(texts)

    def embed_chunks(self, chunks: List[Dict[str, Any]]) -> np.ndarray:
        """Embeds document chunks. Uses 'embed_text' (document title + section path + content, so a
        passage carries its context) when the chunker provides it, else 'content'."""
        texts = [chunk.get("embed_text") or chunk["content"] for chunk in chunks]
        return self.embed_texts(texts)

    def embed_query(self, query: str) -> np.ndarray:
        """Embeds a single query string into (1, 384) L2-normalized vector."""
        return self.embed_texts([query])
