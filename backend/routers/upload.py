"""
routers/upload.py — PDF 업로드 + Claude API 파싱 + documents 저장
"""

import base64
import os
import anthropic

from fastapi import APIRouter, UploadFile, File, HTTPException
from dotenv import load_dotenv
from db.supabase_client import get_client

load_dotenv()

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

router = APIRouter(prefix="/api/v1/cases", tags=["upload"])

# ──────────────────────────────────────────────
# PDF → 텍스트 파싱 (Claude API)
# ──────────────────────────────────────────────

PARSE_SYSTEM_PROMPT = """당신은 수입식품 성분리스트 PDF를 분석하는 전문가입니다.
PDF에서 다음 정보를 최대한 정확하게 추출하여 마크다운 형식으로 정리해주세요.

추출 항목:
- 제품명 (Product Name)
- 원산지 / 제조국 (Origin / Country)
- 제조사 / 공급사 (Manufacturer / Supplier)
- 성분 목록 (Ingredients) — 모든 성분명과 함량(있는 경우)
- 식품첨가물 (E번호 포함)
- 알레르기 유발물질 (명시된 경우)
- 제조공정 (Manufacturing Process, 있는 경우)
- 기타 특이사항

형식 예시:
## 제품 정보
- 제품명: ...
- 원산지: ...
- 제조사: ...

## 성분 목록
1. 정제수
2. 설탕
3. 주정
...

## 식품첨가물
- 구연산 (E330)
- 캐러멜색소 (E150a)

## 알레르기 정보
...

## 제조공정
...
"""


def parse_pdf_with_claude(pdf_bytes: bytes) -> str:
    """Claude API로 PDF를 파싱하여 마크다운 텍스트 반환"""
    pdf_base64 = base64.standard_b64encode(pdf_bytes).decode("utf-8")

    message = claude.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4096,
        system=PARSE_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type":       "base64",
                            "media_type": "application/pdf",
                            "data":       pdf_base64,
                        },
                    },
                    {
                        "type": "text",
                        "text": "위 PDF에서 성분 정보를 추출하여 마크다운으로 정리해주세요.",
                    },
                ],
            }
        ],
    )

    return message.content[0].text.strip()


# ──────────────────────────────────────────────
# 엔드포인트
# ──────────────────────────────────────────────

@router.post("/{case_id}/upload")
async def upload_pdf(case_id: str, file: UploadFile = File(...)):
    """
    성분리스트 PDF 업로드 → Claude 파싱 → documents 테이블 저장

    기존 documents 테이블 컬럼:
      id, case_id, doc_type, file_name, storage_path, mime_type, parsed_md, is_verified
    """
    supabase = get_client()

    # case 존재 확인
    case = supabase.table("cases").select("id").eq("id", case_id).execute()
    if not case.data:
        raise HTTPException(status_code=404, detail="검역 건을 찾을 수 없습니다.")

    # 파일 형식 확인
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="PDF 파일만 업로드 가능합니다.")

    # PDF 읽기
    pdf_bytes = await file.read()
    if len(pdf_bytes) == 0:
        raise HTTPException(status_code=422, detail="빈 파일입니다.")

    # Claude API로 파싱
    try:
        parsed_md = parse_pdf_with_claude(pdf_bytes)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF 파싱 실패: {str(e)}")

    # documents 테이블 저장 (기존 스키마에 맞춤)
    doc_data = {
        "case_id":      case_id,
        "doc_type":     "ingredients",        # 기존 CHECK: ingredients|process|msds|material|other
        "file_name":    file.filename,
        "storage_path": f"uploads/{case_id}/{file.filename}",  # NOT NULL 필수값
        "mime_type":    "application/pdf",
        "parsed_md":    parsed_md,
        "is_verified":  False,
    }
    saved = supabase.table("documents").insert(doc_data).execute()

    return {
        "document_id": saved.data[0]["id"],
        "file_name":   file.filename,
        "parsed_md":   parsed_md,
    }


@router.get("/{case_id}/upload")
def get_documents(case_id: str):
    """업로드된 문서 목록 조회"""
    supabase = get_client()
    result = (
        supabase.table("documents")
        .select("id, file_name, doc_type, created_at")
        .eq("case_id", case_id)
        .order("created_at", desc=True)
        .execute()
    )
    return result.data