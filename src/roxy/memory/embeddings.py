"""Lightweight deterministic local embeddings & optional Gemini cloud embeddings."""

import hashlib
import math
import re
from typing import Protocol

from google import genai

_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "that",
        "the",
        "to",
        "what",
        "when",
        "where",
        "who",
        "with",
        "you",
        "your",
    }
)


class EmbeddingProvider(Protocol):
    """Protocol implemented by local zero-cost and cloud embedding providers."""

    def embed(self, text: str) -> list[float]:
        ...


def tokenize_keywords(text: str) -> set[str]:
    """Extract normalized meaningful keywords for lexical matching."""
    words = _WORD_RE.findall(text.lower())
    return {w for w in words if len(w) > 1 and w not in _STOPWORDS}


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length normalized vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def lexical_overlap_score(query: str, target_text: str) -> float:
    """Compute normalized keyword + prefix overlap between query and stored text."""
    q_tokens = tokenize_keywords(query)
    t_tokens = tokenize_keywords(target_text)
    if not q_tokens or not t_tokens:
        return 0.0

    exact_matches = len(q_tokens & t_tokens)
    prefix_matches = 0.0
    for qt in q_tokens - t_tokens:
        if len(qt) >= 4 and any(
            tt.startswith(qt[:4]) or qt.startswith(tt[:4]) for tt in t_tokens if len(tt) >= 4
        ):
            prefix_matches += 0.75

    # Cap denominator at 3.5 so conversational filler words don't drown real hits
    denom = min(len(q_tokens), 3.5)
    return min(1.0, (exact_matches + prefix_matches) / denom)


class LocalHashedEmbedder:
    """Zero-cost deterministic feature-hashed embedder using BLAKE2b.

    Uses BLAKE2b instead of Python's built-in `hash()` so vectors stay 100%
    consistent across process restarts while requiring zero heavy ML packages
    or API credits.
    """

    def __init__(self, dim: int = 128) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        cleaned = text.strip().lower()
        if not cleaned:
            return [0.0] * self.dim

        vec = [0.0] * self.dim
        words = _WORD_RE.findall(cleaned)

        features: list[tuple[str, float]] = []
        for word in words:
            weight = 0.4 if word in _STOPWORDS else 1.5
            features.append((f"w:{word}", weight))
            if len(word) >= 3:
                padded = f"^{word}$"
                for i in range(len(padded) - 2):
                    features.append((f"c:{padded[i:i + 3]}", 0.6))

        if not features:
            features.append((f"raw:{cleaned}", 1.0))

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            raw_int = int.from_bytes(digest, "little")
            bucket = raw_int % self.dim
            sign = 1.0 if ((raw_int >> 63) & 1) == 0 else -1.0
            vec[bucket] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return vec
        return [round(v / norm, 6) for v in vec]


class GeminiEmbedder:
    """Optional cloud embedder backed by Google AI Studio `embed_content`."""

    def __init__(self, api_key: str, model_name: str = "text-embedding-004") -> None:
        self._client = genai.Client(api_key=api_key)
        self.model_name = model_name

    def embed(self, text: str) -> list[float]:
        response = self._client.models.embed_content(
            model=self.model_name,
            contents=text,
        )
        embeddings = getattr(response, "embeddings", None) or []
        if not embeddings:
            return []
        values = getattr(embeddings[0], "values", None) or []
        return [float(x) for x in values]
