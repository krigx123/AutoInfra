"""
Tests for Dense Embedding Engine and Vector Indexing.
"""

import numpy as np
from rag.embedder import DenseEmbedder
from rag.index_builder import VectorIndexBuilder, FlatIPIndex


def test_dense_embedder_dimension_and_norm():
    embedder = DenseEmbedder()
    texts = [
        "Rexnord ZA-2115 bearing installation and lubrication procedure.",
        "ISO 10816-3 vibration severity classification zone D.",
    ]
    vecs = embedder.embed_texts(texts)
    assert vecs.shape == (2, 384), f"Expected shape (2, 384), got {vecs.shape}"

    # Verify L2 normalization: norm should equal 1.0
    norms = np.linalg.norm(vecs, axis=1)
    np.testing.assert_allclose(norms, [1.0, 1.0], atol=1e-4)


def test_query_embedding():
    embedder = DenseEmbedder()
    query_vec = embedder.embed_query("outer race micro-spalling kurtosis")
    assert query_vec.shape == (1, 384)
    assert abs(np.linalg.norm(query_vec) - 1.0) < 1e-4


def test_flat_ip_index_search():
    index = FlatIPIndex(d=384)
    # 3 random normalized vectors
    v = np.random.randn(3, 384).astype(np.float32)
    v = v / np.linalg.norm(v, axis=1, keepdims=True)

    index.add(v)
    assert index.ntotal == 3

    # Query with exact first vector
    scores, indices = index.search(v[0:1], k=1)
    assert indices[0][0] == 0
    assert abs(scores[0][0] - 1.0) < 1e-4
