"""Local embedding and reranking models (free, CPU, ONNX via fastembed). Loaded once, lazily."""

import asyncio
from functools import lru_cache

import numpy as np

from app.config import REPO_ROOT, get_settings

CACHE_DIR = str(REPO_ROOT / ".cache" / "fastembed")
# One thread each: by default ONNX starts a thread per host core, and in a container limited to half a CPU
# they fight over it (model loading and search measured 7-17x slower).
THREADS = 1
# Memory at peak grows with the batch, speed doesn't: reranking 20 long passages took about 990 MiB in batches
# of 16 and 530 MiB in batches of 2, in the same time. The hosted container has 1 GiB.
BATCH_SIZE = 2

# Verify HTTPS against the operating system's certificate store (keeps verification on; fixes machines
# where antivirus or a proxy adds a root certificate that Python's bundled list doesn't include).
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover
    pass


@lru_cache
def _embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=get_settings().embedding_model, cache_dir=CACHE_DIR, threads=THREADS)


@lru_cache
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(model_name=get_settings().reranker_model, cache_dir=CACHE_DIR, threads=THREADS)


def embed_passages_sync(texts: list[str]) -> list[np.ndarray]:
    return list(_embedder().passage_embed(texts, batch_size=BATCH_SIZE))


def embed_query_sync(text: str) -> np.ndarray:
    return next(iter(_embedder().query_embed(text)))


def rerank_sync(query: str, passages: list[str]) -> list[float]:
    return [float(s) for s in _reranker().rerank(query, passages, batch_size=BATCH_SIZE)]


async def embed_passages(texts: list[str]) -> list[np.ndarray]:
    return await asyncio.to_thread(embed_passages_sync, texts)


async def embed_query(text: str) -> np.ndarray:
    return await asyncio.to_thread(embed_query_sync, text)


async def rerank(query: str, passages: list[str]) -> list[float]:
    return await asyncio.to_thread(rerank_sync, query, passages)


def warm_up() -> None:
    """Load both models (downloads them on first run)."""
    embed_query_sync("warm up")
    rerank_sync("warm up", ["warm up"])
