"""
routers/pipeline.py — 기능5 한글표시사항 API 엔드포인트
"""

import json
from uuid import UUID
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from db.supabase_client import get_client
from services.step6_label import generate_label, generate_label_stream

router = APIRouter(prefix="/api/v1/cases", tags=["pipeline"])

# ──────────────────────────────────────────────
# 요청/응답 스키마
# ──────────────────────────────────────────────

class LabelRunRequest(BaseModel):
    food_type:   str | None = None
    draft_label: str | None = None
    stream:      bool = False


class LabelConfirmRequest(BaseModel):
    confirmed_by: str


# ──────────────────────────────────────────────
# 헬퍼
# ──────────────────────────────────────────────

def get_parsed_md(case_id: str) -> str:
    """documents 테이블에서 파싱된 텍스트 조회"""
    supabase = get_client()
    result = (
        supabase.table("documents")
        .select("parsed_md")
        .eq("case_id", case_id)
        .eq("doc_type", "ingredients")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="업로드된 성분리스트 PDF가 없습니다.")
    parsed_md = result.data[0].get("parsed_md") or ""
    if not parsed_md:
        raise HTTPException(status_code=422, detail="PDF 파싱 결과가 없습니다. 먼저 PDF를 업로드하세요.")
    return parsed_md


# ──────────────────────────────────────────────
# 엔드포인트
# ──────────────────────────────────────────────

@router.post("/{case_id}/pipeline/feature/5/run")
def run_label(case_id: UUID, body: LabelRunRequest):
    """한글표시사항 시안 생성"""
    supabase    = get_client()
    case_id_str = str(case_id)

    # case 존재 확인
    case = supabase.table("cases").select("id").eq("id", case_id_str).execute()
    if not case.data:
        raise HTTPException(status_code=404, detail="검역 건을 찾을 수 없습니다.")

    # 파싱 텍스트 조회
    parsed_md = get_parsed_md(case_id_str)

    # SSE 스트리밍
    if body.stream:
        def event_stream():
            for chunk in generate_label_stream(parsed_md, body.food_type, body.draft_label):
                yield f"data: {json.dumps({'text': chunk}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(event_stream(), media_type="text/event-stream")

    # 시안 생성
    result     = generate_label(parsed_md, body.food_type, body.draft_label)
    raw_chunks = result.pop("raw_chunks", [])

    # pipeline_steps 저장 (기존 스키마에 맞춤)
    step_data = {
        "case_id":        case_id_str,
        "step_key":       "5",                      # NOT NULL
        "step_name":      "한글표시사항",              # NOT NULL
        "status":         "waiting_review",            # NOT NULL
        "ai_result":      result,
        "law_references": [c.get("source") for c in raw_chunks],
    }
    saved = supabase.table("pipeline_steps").upsert(
        step_data,
        on_conflict="case_id,step_key"
    ).execute()

    return {
        "step_id": saved.data[0]["id"],
        "result":  result,
    }


@router.get("/{case_id}/pipeline/feature/5")
def get_label(case_id: UUID):
    """최신 한글표시사항 시안 조회"""
    supabase = get_client()
    result = (
        supabase.table("pipeline_steps")
        .select("*")
        .eq("case_id", str(case_id))
        .eq("step_key", "5")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="생성된 시안이 없습니다.")
    return result.data[0]


@router.patch("/{case_id}/pipeline/feature/5")
def confirm_label(case_id: UUID, body: LabelConfirmRequest):
    """담당자 최종 확정"""
    supabase = get_client()

    step = (
        supabase.table("pipeline_steps")
        .select("id")
        .eq("case_id", str(case_id))
        .eq("step_key", "5")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if not step.data:
        raise HTTPException(status_code=404, detail="확정할 시안이 없습니다.")

    step_id = step.data[0]["id"]

    supabase.table("pipeline_steps").update({
        "status":       "completed",
        "edit_reason":  f"담당자 확정: {body.confirmed_by}",
        "updated_at":   datetime.now(timezone.utc).isoformat(),
    }).eq("id", step_id).execute()

    return {"step_id": step_id, "status": "confirmed"}