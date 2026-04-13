"""
services/rag.py — Supabase pgvector 법령 검색 (RAG)

사용법:
    from services.rag import search_law_chunks
    results = await search_law_chunks("원재료명 표기 순서")
"""

import os
import voyageai
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL              = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_ROLE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
VOYAGE_API_KEY            = os.environ["VOYAGE_API_KEY"]

# ──────────────────────────────────────────────
# 클라이언트 싱글턴
# ──────────────────────────────────────────────

_supabase: Client | None = None
_voyage: voyageai.Client | None = None


def get_supabase() -> Client:
    global _supabase
    if _supabase is None:
        _supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    return _supabase


def get_voyage() -> voyageai.Client:
    global _voyage
    if _voyage is None:
        _voyage = voyageai.Client(api_key=VOYAGE_API_KEY)
    return _voyage


# ──────────────────────────────────────────────
# 핵심 함수
# ──────────────────────────────────────────────

def search_law_chunks(
    query: str,
    match_threshold: float = 0.4,
    match_count: int = 8,
) -> list[dict]:
    """
    쿼리 텍스트를 임베딩 후 Supabase pgvector로 유사 법령 청크 검색

    Returns:
        [
            {
                "id": "...",
                "source": "식품등의 표시기준.pdf",
                "category": "행정규칙",
                "chunk_index": 3,
                "content": "...",
                "similarity": 0.82,
            },
            ...
        ]
    """
    # 1. 쿼리 임베딩
    vc = get_voyage()
    result = vc.embed([query], model="voyage-3", input_type="query")
    query_embedding = result.embeddings[0]

    # 2. Supabase RPC 호출
    supabase = get_supabase()
    response = supabase.rpc(
        "match_law_chunks",
        {
            "query_embedding": query_embedding,
            "match_threshold": match_threshold,
            "match_count":     match_count,
        },
    ).execute()

    return response.data or []


def format_law_context(chunks: list[dict]) -> str:
    """
    검색된 청크를 Claude 프롬프트용 텍스트로 포맷

    Returns:
        [출처: 식품등의 표시기준.pdf | 행정규칙]
        ...청크 내용...

        [출처: ...]
        ...
    """
    if not chunks:
        return "관련 법령을 찾을 수 없습니다."

    parts = []
    for chunk in chunks:
        source   = chunk.get("source", "")
        category = chunk.get("category", "")
        content  = chunk.get("content", "")
        similarity = chunk.get("similarity", 0)
        parts.append(
            f"[출처: {source} | {category} | 유사도: {similarity:.2f}]\n{content}"
        )

    return "\n\n---\n\n".join(parts)


def search_and_format(
    query: str,
    match_threshold: float = 0.4,
    match_count: int = 8,
) -> tuple[str, list[dict]]:
    """
    검색 + 포맷을 한 번에 수행

    Returns:
        (포맷된 컨텍스트 문자열, 원본 청크 리스트)
    """
    chunks  = search_law_chunks(query, match_threshold, match_count)
    context = format_law_context(chunks)
    return context, chunks