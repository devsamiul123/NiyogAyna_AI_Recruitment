import hashlib
import math
import httpx
from fastapi import Depends
from app.core.config import get_settings


class EmbeddingError(Exception):
    pass


class Embeddings:
    def __init__(self, client, settings=None):
        self.client, self.settings = client, settings or get_settings()

    async def signature(self):
        try:
            response = await self.client.get(self.settings.ollama_base_url.rstrip("/") + "/api/tags", timeout=10)
            response.raise_for_status()
            model = next(
                (item for item in response.json()["models"] if item["name"] == self.settings.cv_embedding_model), None
            )
            if not model:
                raise EmbeddingError(
                    "Embedding model is not installed; install the configured model in Ollama before searching"
                )
            return hashlib.sha256((model["name"] + model["digest"] + "cv_index_v2_privacy").encode()).hexdigest()
        except EmbeddingError:
            raise
        except Exception:
            raise EmbeddingError("Local embedding service is unavailable; check Ollama and retry") from None

    async def embed(self, texts, query=False):
        model = self.settings.cv_embedding_model
        if model.startswith("nomic-embed-text"):
            texts = [("search_query: " if query else "search_document: ") + text for text in texts]
        try:
            response = await self.client.post(
                self.settings.ollama_base_url.rstrip("/") + "/api/embed",
                json={"model": model, "input": texts, "truncate": False, "keep_alive": "5m"},
                timeout=self.settings.cv_embedding_timeout_seconds,
            )
            response.raise_for_status()
            vectors = response.json()["embeddings"]
            if len(vectors) != len(texts) or any(
                len(vector) != 768 or any(not math.isfinite(value) for value in vector) or not any(vector)
                for vector in vectors
            ):
                raise ValueError()
            return vectors
        except httpx.TimeoutException:
            raise EmbeddingError(
                "Embedding request timed out; retry or increase the embedding service time limit"
            ) from None
        except Exception:
            raise EmbeddingError(
                "Embedding model could not process this input; check model support, context and 768-dimensional output"
            ) from None


async def get_embeddings():
    async with httpx.AsyncClient(follow_redirects=False) as client:
        yield Embeddings(client)
