from __future__ import annotations

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.retrieval.trace import ranked, timed
from evidencebase.retrieval.fusion import rrf_fuse
from evidencebase.retrieval.reranker import QwenReranker


class HybridRetriever:
    def __init__(
        self,
        embedding_provider: QwenEmbeddingProvider,
        vector_index: MilvusVectorIndex,
        keyword_index: BM25KeywordIndex,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.vector_index = vector_index
        self.keyword_index = keyword_index

        self.document_id = None

    def restrict_document(self, document_id: str) -> None:
        chunks = [item for item in self.keyword_index.chunks if item["document_id"] == document_id]
        if not chunks:
            raise ValueError("Unknown document_id")
        self.keyword_index = BM25KeywordIndex(chunks)
        self.document_id = document_id

    def search(self, query: str, limit: int = 5, rrf_k: int = 60, branch=None) -> list[dict]:
        vector = timed(branch, "embed", self.embedding_provider.embed_query, query)
        return self.search_vector(query, vector, limit, rrf_k, branch)

    def search_vector(self, query, vector, limit, rrf_k, branch=None):
        dense_hits = ranked(branch, "dense", self.vector_index.search,
            vector,
            limit=limit,
            **({"document_id": self.document_id} if self.document_id else {}),
        )
        sparse_hits = ranked(branch, "bm25", self.keyword_index.search, query, limit=limit)
        return ranked(branch, "rrf", rrf_fuse, [dense_hits, sparse_hits], limit=limit, rrf_k=rrf_k)

    def search_with_rerank(
        self,
        query: str,
        limit: int = 5,
        candidate_limit: int = 10,
        rrf_k: int = 60,
    ) -> list[dict]:
        candidates = self.search(query, limit=candidate_limit, rrf_k=rrf_k)
        return QwenReranker.from_env().rerank(query, candidates, top_n=limit)
