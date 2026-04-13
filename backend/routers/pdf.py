"""
PDF 검토내역서 생성 라우터 — 세연 담당
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from services.step6_label import get_step6_result
from utils.pdf_generator import generate_report_pdf

router = APIRouter(tags=["pdf"])


@router.post("/cases/{case_id}/report/pdf")
async def create_pdf(case_id: str):
    """기능5 검토내역서 PDF 생성."""
    step_data = await get_step6_result(case_id)
    result = step_data.get("result")
    if not result:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "STEP6_NOT_COMPLETED",
                "message": "기능5 결과가 없습니다. 먼저 기능5를 실행하고 확인 완료 처리하세요.",
                "feature": 5,
            },
        )

    try:
        pdf_bytes = generate_report_pdf(case_id, result)
    except NotImplementedError:
        raise HTTPException(
            status_code=501,
            detail={
                "error": "NOT_IMPLEMENTED",
                "message": "PDF 생성 기능은 준비 중입니다.",
                "feature": 5,
            },
        )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=report_{case_id}.pdf"},
    )
