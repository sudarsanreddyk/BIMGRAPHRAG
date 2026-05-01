from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

# Import sentence_transformers at module level (main thread) to avoid
# Python import-lock failures when the model is loaded inside a thread pool
# executor via asyncio.run_in_executor.
_SENTENCE_TRANSFORMERS_IMPORT_ERROR: str | None = None
try:
    from sentence_transformers import SentenceTransformer as _SentenceTransformer  # type: ignore
    _SENTENCE_TRANSFORMERS_AVAILABLE = True
except (ImportError, OSError) as _e:
    _SentenceTransformer = None  # type: ignore
    _SENTENCE_TRANSFORMERS_AVAILABLE = False
    _SENTENCE_TRANSFORMERS_IMPORT_ERROR = f"{type(_e).__name__}: {_e}"


@dataclass(frozen=True)
class VectorizationError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


@lru_cache(maxsize=4)
def _load_embedding_model(model_name: str = "all-MiniLM-L6-v2"):
    if not _SENTENCE_TRANSFORMERS_AVAILABLE:
        detail = f" ({_SENTENCE_TRANSFORMERS_IMPORT_ERROR})" if _SENTENCE_TRANSFORMERS_IMPORT_ERROR else ""
        raise VectorizationError(
            f"sentence-transformers failed to load{detail}. "
            "If this is a missing ROCm library (e.g. libhipfft.so.0), "
            "set LD_LIBRARY_PATH to include the ROCm lib dir and relaunch. "
            "Otherwise: pip install -r requirements.txt"
        )

    try:
        # Force CPU + low_cpu_mem_usage=False to avoid meta-tensor errors:
        # With a ROCm-aware torch, sentence-transformers may detect the AMD GPU
        # and attempt .to(device) on a meta tensor, which raises
        # NotImplementedError. Pinning to CPU bypasses that path entirely.
        # low_cpu_mem_usage=False prevents accelerate from creating meta
        # tensors in the first place.
        return _SentenceTransformer(
            model_name,
            device="cpu",
            model_kwargs={"low_cpu_mem_usage": False},
        )
    except Exception as exc:  # noqa: BLE001
        raise VectorizationError(
            f"Failed to load embedding model '{model_name}': {type(exc).__name__}: {exc}"
        ) from exc


def embed_query(
    text: str,
    *,
    model_name: str = "all-MiniLM-L6-v2",
    normalize: bool = True,
) -> list[float]:
    """Convert a query string into a dense vector embedding.

    Returns a Python list[float] so it can be JSON-serialized / stored easily.
    """

    model = _load_embedding_model(model_name)

    if not text or not text.strip():
        return []

    try:
        vec = model.encode(text, normalize_embeddings=normalize)
    except TypeError:
        # Backward-compat for older sentence-transformers
        vec = model.encode(text)
    except Exception as exc:  # noqa: BLE001
        raise VectorizationError("Embedding failed.") from exc

    # vec is typically a numpy array
    try:
        return vec.tolist()
    except Exception:  # noqa: BLE001
        return [float(x) for x in vec]


def embed_texts(
    texts: list[str],
    *,
    model_name: str = "all-MiniLM-L6-v2",
    normalize: bool = True,
) -> list[list[float]]:
    """Convert multiple strings into dense vector embeddings.

    Returns list[list[float]] so it can be JSON-serialized / stored easily.
    Empty/whitespace-only inputs yield empty vectors.
    """

    if not texts:
        return []

    model = _load_embedding_model(model_name)

    cleaned: list[str] = [(t or "").strip() for t in texts]
    if not any(cleaned):
        return [[] for _ in cleaned]

    try:
        vectors = model.encode(cleaned, normalize_embeddings=normalize)
    except TypeError:
        # Backward-compat for older sentence-transformers
        vectors = model.encode(cleaned)
    except Exception as exc:  # noqa: BLE001
        raise VectorizationError("Embedding failed.") from exc

    out: list[list[float]] = []
    try:
        vectors_list = vectors.tolist()
        for v, t in zip(vectors_list, cleaned, strict=False):
            out.append(v if t else [])
        return out
    except Exception:  # noqa: BLE001
        for v, t in zip(vectors, cleaned, strict=False):
            out.append([float(x) for x in v] if t else [])
        return out
