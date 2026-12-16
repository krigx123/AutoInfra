"""The embedding model is loaded once, however many requests arrive together, and /health never loads it."""

import threading
import time
from unittest import mock

from fastapi.testclient import TestClient

from rag.embedder import DenseEmbedder
from services import rag_service


def test_concurrent_first_use_loads_the_model_once():
    emb = DenseEmbedder()
    calls = []

    def slow_load():
        calls.append(1)
        time.sleep(0.2)
        emb._use_fallback = True

    with mock.patch.object(emb, "_load", side_effect=slow_load):
        threads = [threading.Thread(target=emb._init_model) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert len(calls) == 1


def test_health_does_not_load_the_embedding_model():
    from api.main import app

    fresh = rag_service.RAGEngine()
    with mock.patch.object(rag_service, "_global_rag_engine", fresh), \
         mock.patch.object(rag_service.RAGEngine, "_initialize", side_effect=AssertionError("health loaded the model")):
        r = TestClient(app).get("/health")  # no `with`: startup warm-up does not run
    assert r.status_code == 200
    body = r.json()
    assert body["rag"]["index_loaded"] is True and body["rag"]["model_loaded"] is False
    assert body["rag"]["embedding_engine"]  # taken from the index manifest instead
