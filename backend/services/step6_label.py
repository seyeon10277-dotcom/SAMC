"""
services/step6_label.py — 한글표시사항 시안 생성 (Claude API + RAG)
"""

import os
import json
import anthropic
from dotenv import load_dotenv
from services.rag import search_and_format

load_dotenv()

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# ──────────────────────────────────────────────
# 프롬프트
# ──────────────────────────────────────────────

SYSTEM_PROMPT = """당신은 대한민국 수입식품 한글표시사항 전문가입니다.
식품표시기준 및 관련 법령에 따라 정확한 한글표시사항 시안을 생성합니다.

반드시 아래 JSON 형식으로만 응답하세요. 다른 텍스트는 절대 포함하지 마세요.

{
  "product_name": "제품명",
  "food_type": "식품유형",
  "ingredients": "원재료명 및 함량 (법령 기준 표기)",
  "content_amount": "내용량",
  "expiration": "소비기한 표기 방식",
  "storage": "보관방법",
  "manufacturer": "제조사명 및 국가",
  "importer": "수입자 (상호, 주소, 전화번호)",
  "allergens": ["알레르기 유발물질 목록"],
  "gmo": "GMO 표시 여부 및 내용",
  "additives": ["식품첨가물 목록 (용도 포함)"],
  "issues": [
    {
      "field": "문제 필드명",
      "level": "error | warning | info",
      "message": "이슈 설명"
    }
  ],
  "law_refs": ["적용된 법령 조항 목록"]
}"""


def build_user_prompt(
    parsed_md: str,
    food_type: str | None,
    draft_label: str | None,
    law_context: str,
) -> str:
    sections = []

    sections.append("=== 성분리스트 (PDF 파싱 결과) ===")
    sections.append(parsed_md or "파싱된 내용 없음")

    if food_type:
        sections.append(f"\n=== 식품유형 (담당자 입력) ===\n{food_type}")

    if draft_label:
        sections.append(f"\n=== 한글 가안 (담당자 입력) ===\n{draft_label}")

    sections.append("\n=== 관련 법령 (RAG 검색 결과) ===")
    sections.append(law_context)

    sections.append("""
=== 작업 지시 ===
위 성분리스트와 관련 법령을 참고하여 대한민국 식품표시기준에 맞는 한글표시사항 시안을 JSON으로 생성하세요.

주요 확인 사항:
1. 원재료명은 많이 사용된 순서로 표기
2. 알레르기 유발물질 14종 확인 및 표시
3. GMO 표시 대상 원재료 확인
4. 식품첨가물은 용도와 함께 표기
5. 소비기한 표기 기준 확인
6. 누락 정보는 issues에 warning/error로 표시
7. 적용한 법령 조항은 law_refs에 명시
""")

    return "\n".join(sections)


# ──────────────────────────────────────────────
# 핵심 함수
# ──────────────────────────────────────────────

def generate_label(
    parsed_md: str,
    food_type: str | None = None,
    draft_label: str | None = None,
) -> dict:
    """
    한글표시사항 시안 생성

    Args:
        parsed_md:   PDF에서 파싱된 성분리스트 텍스트
        food_type:   식품유형 (없으면 AI가 추론)
        draft_label: 한글 가안 (없으면 AI가 자동 생성)

    Returns:
        {
            "product_name": ...,
            "food_type": ...,
            "ingredients": ...,
            ...
            "issues": [...],
            "law_refs": [...],
            "raw_chunks": [...],   # RAG 원본 청크 (DB 저장용)
        }
    """
    # 1. RAG — 관련 법령 검색
    rag_query = f"한글표시사항 {food_type or ''} 원재료명 알레르기 식품첨가물 소비기한 표시기준"
    law_context, raw_chunks = search_and_format(rag_query, match_threshold=0.4, match_count=10)

    # 2. 프롬프트 구성
    user_prompt = build_user_prompt(parsed_md, food_type, draft_label, law_context)

    # 3. Claude API 호출
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": user_prompt}
        ],
    )

    response_text = message.content[0].text.strip()

    # 4. JSON 파싱
    # 마크다운 코드블록 제거
    if response_text.startswith("```"):
        lines = response_text.split("\n")
        response_text = "\n".join(lines[1:-1])

    result = json.loads(response_text)

    # 5. RAG 원본 청크 추가 (pipeline_steps.law_refs 저장용)
    result["raw_chunks"] = raw_chunks

    return result


def generate_label_stream(
    parsed_md: str,
    food_type: str | None = None,
    draft_label: str | None = None,
):
    """
    SSE 스트리밍 버전 — 제너레이터로 텍스트 청크 yield

    사용 예:
        for chunk in generate_label_stream(parsed_md):
            yield f"data: {chunk}\n\n"
    """
    rag_query = f"한글표시사항 {food_type or ''} 원재료명 알레르기 식품첨가물 소비기한 표시기준"
    law_context, _ = search_and_format(rag_query, match_threshold=0.4, match_count=10)
    user_prompt = build_user_prompt(parsed_md, food_type, draft_label, law_context)

    with client.messages.stream(
        model="claude-sonnet-4-20250514",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    ) as stream:
        for text in stream.text_stream:
            yield text