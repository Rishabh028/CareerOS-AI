from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Dict, List, Optional

import httpx

from core.config import get_settings
from core.security import wrap_untrusted_for_llm


def _deterministic_embedding(text: str, dim: int = 768) -> List[float]:
    """
    Produces a normalized 768-d semantic+lexical hash embedding using character n-grams
    and token unigrams/bigrams so hybrid RAG cosine similarity works cleanly even offline.
    """
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9+#.]+", (text or "").lower())
    if not tokens:
        return vec

    features: List[str] = []
    for idx, tok in enumerate(tokens):
        features.append(f"t:{tok}")
        if idx + 1 < len(tokens):
            features.append(f"b:{tok}_{tokens[idx + 1]}")
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                features.append(f"c:{tok[i:i+3]}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little", signed=False)
        bucket = val % dim
        sign = 1.0 if ((val >> 16) & 1) == 0 else -1.0
        weight = 2.0 if feat.startswith("t:") else (1.5 if feat.startswith("b:") else 0.6)
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: Optional[List[float]], b: Optional[List[float]]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


class LLMGateway:
    """Unified LLM + Embedding gateway with prompt-injection boundary enforcement."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def embed_text(self, text: str) -> List[float]:
        dim = self.settings.EMBEDDING_DIM
        provider = self.settings.LLM_PROVIDER.lower()

        if provider == "openai" and self.settings.OPENAI_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=20.0) as client:
                    resp = await client.post(
                        "https://api.openai.com/v1/embeddings",
                        headers={"Authorization": f"Bearer {self.settings.OPENAI_API_KEY}"},
                        json={
                            "model": self.settings.OPENAI_EMBEDDING_MODEL,
                            "input": text[:8000],
                            "dimensions": dim,
                        },
                    )
                    resp.raise_for_status()
                    return resp.json()["data"][0]["embedding"]
            except Exception:
                pass

        if provider == "gemini" and self.settings.GEMINI_API_KEY:
            try:
                emb_model = self.settings.GEMINI_EMBEDDING_MODEL
                if emb_model in {"text-embedding-004", "embedding-001"}:
                    emb_model = "gemini-embedding-001"
                async with httpx.AsyncClient(timeout=20.0) as client:
                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{emb_model}:embedContent?key={self.settings.GEMINI_API_KEY}"
                    )
                    resp = await client.post(
                        url,
                        json={
                            "model": f"models/{emb_model}",
                            "content": {"parts": [{"text": text[:8000]}]},
                            "outputDimensionality": dim,
                        },
                    )
                    resp.raise_for_status()
                    values = resp.json().get("embedding", {}).get("values", [])
                    if len(values) == dim:
                        return values
            except Exception:
                pass

        if provider == "ollama":
            try:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.post(
                        f"{self.settings.OLLAMA_BASE_URL}/api/embeddings",
                        json={"model": self.settings.OLLAMA_MODEL, "prompt": text[:4000]},
                    )
                    resp.raise_for_status()
                    emb = resp.json().get("embedding", [])
                    if len(emb) >= dim:
                        return emb[:dim]
            except Exception:
                pass

        return _deterministic_embedding(text, dim=dim)

    async def complete_json(
        self,
        system_prompt: str,
        untrusted_payload: str,
        source_label: str = "external_document",
        fallback: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        wrapped = wrap_untrusted_for_llm(source_label, untrusted_payload)
        provider = self.settings.LLM_PROVIDER.lower()

        if provider == "openai" and self.settings.OPENAI_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.OPENAI_API_KEY}"},
                        json={
                            "model": self.settings.OPENAI_MODEL,
                            "response_format": {"type": "json_object"},
                            "temperature": 0.1,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": wrapped},
                            ],
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["choices"][0]["message"]["content"]
                    return json.loads(content)
            except Exception:
                pass

        if provider == "anthropic" and self.settings.ANTHROPIC_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={
                            "x-api-key": self.settings.ANTHROPIC_API_KEY,
                            "anthropic-version": "2023-06-01",
                        },
                        json={
                            "model": self.settings.ANTHROPIC_MODEL,
                            "max_tokens": 2048,
                            "temperature": 0.1,
                            "system": system_prompt + "\nReturn strictly valid JSON only.",
                            "messages": [{"role": "user", "content": wrapped}],
                        },
                    )
                    resp.raise_for_status()
                    text_out = resp.json()["content"][0]["text"]
                    return json.loads(text_out)
            except Exception:
                pass

        if provider == "gemini" and self.settings.GEMINI_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{self.settings.GEMINI_MODEL}:generateContent?key={self.settings.GEMINI_API_KEY}"
                    )
                    resp = await client.post(
                        url,
                        json={
                            "contents": [{"parts": [{"text": f"{system_prompt}\n\n{wrapped}"}]}],
                            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
                        },
                    )
                    resp.raise_for_status()
                    text_out = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(text_out)
            except Exception:
                pass

        return fallback or {}

    async def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
    ) -> str:
        provider = self.settings.LLM_PROVIDER.lower()

        if provider == "openai" and self.settings.OPENAI_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.OPENAI_API_KEY}"},
                        json={
                            "model": self.settings.OPENAI_MODEL,
                            "temperature": 0.2,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    resp.raise_for_status()
                    return resp.json()["choices"][0]["message"]["content"].strip()
            except Exception:
                pass

        if provider == "gemini" and self.settings.GEMINI_API_KEY:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{self.settings.GEMINI_MODEL}:generateContent?key={self.settings.GEMINI_API_KEY}"
                    )
                    resp = await client.post(
                        url,
                        json={
                            "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                            "generationConfig": {"temperature": 0.2},
                        },
                    )
                    resp.raise_for_status()
                    return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            except Exception:
                pass

        return fallback_text


llm_gateway = LLMGateway()
