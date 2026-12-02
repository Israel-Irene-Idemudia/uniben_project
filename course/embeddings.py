"""Local embedding adapter boundary; never downloads model weights implicitly."""
import math
import os
from pathlib import Path
from functools import lru_cache
from django.utils.module_loading import import_string
from aiassistant.gateway import AIUnavailable


@lru_cache(maxsize=1)
def _sentence_model(path):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(path, device="cpu", local_files_only=True, trust_remote_code=False, token=False,
                               model_kwargs={"use_safetensors": True})


def local_sentence_transformer(texts):
    """Optional CPU backend, using only operator-provisioned local safe weights."""
    path = Path(os.environ.get("AI_EMBEDDING_MODEL_PATH", ""))
    if not path.is_absolute() or not path.is_dir():
        raise AIUnavailable("A verified local embedding model directory is required.")
    try:
        return _sentence_model(str(path)).encode(texts, batch_size=8, normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False).tolist()
    except (ImportError, OSError, RuntimeError, ValueError):
        raise AIUnavailable("The local embedding runtime is not ready.") from None


def embed_texts(texts):
    backend = os.environ.get("AI_EMBEDDING_BACKEND", "")
    version = os.environ.get("AI_EMBEDDING_VERSION", "")
    if not backend or not version or os.environ.get("AI_EMBEDDING_VALIDATED") != "true":
        raise AIUnavailable("A validated local embedding backend is required.")
    try:
        vectors = import_string(backend)(texts)
        if len(vectors) != len(texts) or not vectors:
            raise ValueError
        dimension = len(vectors[0])
        if not 1 <= dimension <= 4096:
            raise ValueError
        for vector in vectors:
            if len(vector) != dimension or any(type(v) not in {int, float} or not math.isfinite(v) for v in vector) or not any(vector):
                raise ValueError
        return vectors, version
    except (ImportError, ValueError, TypeError, AttributeError):
        raise AIUnavailable("Local embeddings are unavailable.") from None
