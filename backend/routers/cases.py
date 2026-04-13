"""
건(Case) CRUD 라우터 — 공통 인프라 담당
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from db.supabase_client import supabase

router = APIRouter(tags=["cases"])


class CaseCreate(BaseModel):
    product_name: str
    importer_name: str


@router.post("/cases")
async def create_case(body: CaseCreate):
    res = supabase.table("cases").insert({
        "product_name": body.product_name,
        "importer_name": body.importer_name,
        "status": "processing",
        "current_step": "0",
    }).execute()
    if not res.data:
        raise HTTPException(status_code=500, detail={"error": "DB_ERROR", "message": "케이스 생성 실패"})
    return res.data[0]


@router.get("/cases")
async def list_cases():
    res = supabase.table("cases").select("*").order("created_at", desc=True).execute()
    return res.data


@router.get("/cases/{case_id}")
async def get_case(case_id: str):
    res = supabase.table("cases").select("*").eq("id", case_id).single().execute()
    if not res.data:
        raise HTTPException(status_code=404, detail={"error": "CASE_NOT_FOUND", "message": "케이스를 찾을 수 없습니다", "feature": 0})
    return res.data


@router.patch("/cases/{case_id}")
async def update_case(case_id: str, body: dict):
    res = supabase.table("cases").update(body).eq("id", case_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail={"error": "CASE_NOT_FOUND", "message": "케이스를 찾을 수 없습니다", "feature": 0})
    return res.data[0]