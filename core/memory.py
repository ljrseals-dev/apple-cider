"""
Pinecone-backed durable memory.
Content-hash IDs, near-dupe detection, soft deletes, token budgets.
Falls back to an in-memory stub when the pinecone package / API key is absent.
"""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any, Optional


class PineconeMemory:
    def __init__(
        self,
        namespace: str = "default",
        index_name: str = "agent-memory",
        token_budget: int = 2048,
    ):
        self.namespace = namespace
        self.index_name = index_name
        self.token_budget = token_budget
        self._local: dict[str, dict[str, Any]] = {}  # fallback store
        self._index = None

        api_key = os.getenv("PINECONE_API_KEY")
        if api_key:
            try:
                from pinecone import Pinecone

                pc = Pinecone(api_key=api_key)
                self._index = pc.Index(index_name)
            except Exception:
                self._index = None

    def store(self, content: str, metadata: Optional[dict] = None) -> dict:
        doc_id = hashlib.sha256(content.encode()).hexdigest()[:16]
        if self._is_near_dupe(content):
            return {"status": "skipped_duplicate", "id": doc_id}

        meta = {
            "text": content,
            "timestamp": time.time(),
            "deleted": False,
            **(metadata or {}),
        }

        if self._index is not None:
            self._index.upsert(
                vectors=[
                    {
                        "id": doc_id,
                        "values": self._embed(content),
                        "metadata": meta,
                    }
                ],
                namespace=self.namespace,
            )
        else:
            self._local[doc_id] = meta

        return {"status": "stored", "id": doc_id}

    def retrieve_relevant(self, query: str, top_k: int = 5) -> list[str]:
        if self._index is not None:
            results = self._index.query(
                vector=self._embed(query),
                top_k=top_k,
                namespace=self.namespace,
                include_metadata=True,
                filter={"deleted": {"$eq": False}},
            )
            matches = results.get("matches", [])
        else:
            # local fallback: simple recency order
            matches = [
                {"metadata": v, "score": 1.0}
                for v in sorted(
                    self._local.values(),
                    key=lambda m: m.get("timestamp", 0),
                    reverse=True,
                )
                if not v.get("deleted")
            ][:top_k]

        chunks: list[str] = []
        used = 0
        for match in matches:
            text = match["metadata"].get("text", "")
            tokens = len(text.split())
            if used + tokens > self.token_budget:
                break
            chunks.append(text)
            used += tokens
        return chunks

    def soft_delete(self, doc_id: str) -> None:
        if self._index is not None:
            self._index.update(
                id=doc_id,
                namespace=self.namespace,
                set_metadata={"deleted": True, "deleted_at": time.time()},
            )
        elif doc_id in self._local:
            self._local[doc_id]["deleted"] = True
            self._local[doc_id]["deleted_at"] = time.time()

    def _is_near_dupe(self, content: str, threshold: float = 0.95) -> bool:
        # Local stub always returns False; real index uses similarity.
        if self._index is None:
            return False
        vec = self._embed(content)
        results = self._index.query(
            vector=vec, top_k=1, namespace=self.namespace, include_metadata=False
        )
        matches = results.get("matches", [])
        return bool(matches) and matches[0].get("score", 0) > threshold

    def _embed(self, text: str) -> list[float]:
        # Deterministic placeholder embedding (384-dim) for offline tests.
        # Replace with a real embedding call in production.
        h = hashlib.sha256(text.encode()).digest()
        return [b / 255.0 for b in (h * 16)[:384]]
