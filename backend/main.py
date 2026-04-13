"""
main.py — FastAPI 앱 진입점
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers.pipeline import router as pipeline_router
from routers.upload import router as upload_router

app = FastAPI(
    title="SAMC 수입식품 검역 AI",
    description="기능5 — 한글표시사항 시안 자동 생성",
    version="0.1.0",
)

# CORS — 개발환경에서는 전체 허용
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 라우터 등록
app.include_router(upload_router)
app.include_router(pipeline_router)


@app.get("/health")
def health():
    return {"status": "ok"}