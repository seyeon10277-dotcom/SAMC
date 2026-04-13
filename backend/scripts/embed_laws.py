"""
embed_laws.py — 법령 PDF → Voyage-3 임베딩 → Supabase law_chunks 저장

사용법:
    python scripts/embed_laws.py              # 임베딩 실행
    python scripts/embed_laws.py --dry-run    # 대상 PDF 확인만
    python scripts/embed_laws.py --check      # 저장된 청크 수 확인
    python scripts/embed_laws.py --reset      # 전체 삭제 후 재임베딩
"""

import argparse
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

import voyageai
from supabase import create_client, Client

try:
    import pdfplumber
except ImportError:
    print("❌ pdfplumber 없음. 설치: python -m pip install pdfplumber")
    sys.exit(1)

# ──────────────────────────────────────────────
# 설정
# ──────────────────────────────────────────────

SUPABASE_URL              = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_ROLE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
VOYAGE_API_KEY            = os.environ["VOYAGE_API_KEY"]

# 법령 PDF 루트 경로
# scripts/embed_laws.py 기준: parents[0]=scripts, parents[1]=backend, parents[2]=SAMC(프로젝트루트)
DB_DIR = Path(__file__).resolve().parents[2] / "DB_최신"

CATEGORY_MAP = {
    "1_법률":       "법률",
    "2_시행령":     "시행령",
    "3_시행규칙":   "시행규칙",
    "5_행정규칙":   "행정규칙",
    "6_가이드라인": "가이드라인",
}

CHUNK_SIZE    = 800
CHUNK_OVERLAP = 100
BATCH_SIZE    = 8

# ──────────────────────────────────────────────
# 유틸
# ──────────────────────────────────────────────

def collect_pdfs() -> list[dict]:
    pdfs = []
    if not DB_DIR.exists():
        print(f"❌ DB_최신 폴더를 찾을 수 없음: {DB_DIR}")
        return pdfs
    for folder, category in CATEGORY_MAP.items():
        folder_path = DB_DIR / folder
        if not folder_path.exists():
            continue
        for pdf_path in sorted(folder_path.rglob("*.pdf")):
            pdfs.append({
                "path":     pdf_path,
                "source":   pdf_path.name,
                "category": category,
            })
    return pdfs


def extract_text(pdf_path: Path) -> str:
    texts = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                texts.append(text.strip())
    return "\n\n".join(texts)


def split_chunks(text: str) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        chunk = text[start: start + CHUNK_SIZE].strip()
        if chunk:
            chunks.append(chunk)
        start += CHUNK_SIZE - CHUNK_OVERLAP
    return chunks


def embed_batch(vc: voyageai.Client, texts: list[str]) -> list[list[float]]:
    for attempt in range(3):
        try:
            result = vc.embed(texts, model="voyage-3", input_type="document")
            return result.embeddings
        except Exception as e:
            if attempt == 2:
                raise
            print(f"  ⚠️  임베딩 오류 (재시도 {attempt+1}/3): {e}")
            time.sleep(2 ** attempt)

# ──────────────────────────────────────────────
# 메인 작업
# ──────────────────────────────────────────────

def run_embed(supabase: Client, vc: voyageai.Client, pdfs: list[dict]):
    total_chunks = 0
    for pdf_info in pdfs:
        path, source, category = pdf_info["path"], pdf_info["source"], pdf_info["category"]
        print(f"\n📄 처리 중: [{category}] {source}")
        try:
            text = extract_text(path)
        except Exception as e:
            print(f"  ❌ 텍스트 추출 실패: {e}")
            continue
        if not text.strip():
            print("  ⚠️  텍스트 없음 (스캔 PDF) — 건너뜀")
            continue
        chunks = split_chunks(text)
        print(f"  → 청크 수: {len(chunks)}")
        for batch_start in range(0, len(chunks), BATCH_SIZE):
            batch_texts = chunks[batch_start: batch_start + BATCH_SIZE]
            embeddings = embed_batch(vc, batch_texts)
            rows = [
                {
                    "source":      source,
                    "category":    category,
                    "chunk_index": batch_start + i,
                    "content":     chunk_text,
                    "embedding":   embedding,
                }
                for i, (chunk_text, embedding) in enumerate(zip(batch_texts, embeddings))
            ]
            supabase.table("law_chunks").insert(rows).execute()
            print(f"  ✅ {batch_start + len(batch_texts)}/{len(chunks)} 청크 저장")
            time.sleep(0.3)
        total_chunks += len(chunks)
    print(f"\n🎉 완료! 총 {total_chunks}개 청크 저장")


def run_check(supabase: Client):
    result = supabase.table("law_chunks").select("source, category", count="exact").execute()
    total = result.count
    counts: dict[str, int] = {}
    for row in result.data:
        key = f"[{row['category']}] {row['source']}"
        counts[key] = counts.get(key, 0) + 1
    print(f"\n📊 law_chunks 현황 — 총 {total}개 청크")
    for key, cnt in sorted(counts.items()):
        print(f"  {key}: {cnt}개")


def run_reset(supabase: Client):
    supabase.table("law_chunks").delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
    print("🗑️  law_chunks 전체 삭제 완료")

# ──────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="법령 PDF 임베딩 스크립트")
    parser.add_argument("--dry-run", action="store_true", help="대상 PDF 목록만 출력")
    parser.add_argument("--check",   action="store_true", help="저장된 청크 수 확인")
    parser.add_argument("--reset",   action="store_true", help="전체 삭제 후 재임베딩")
    args = parser.parse_args()

    pdfs = collect_pdfs()

    if args.dry_run:
        print(f"\n📁 DB_최신 경로: {DB_DIR}")
        print(f"📄 발견된 PDF: {len(pdfs)}개\n")
        for p in pdfs:
            print(f"  [{p['category']}] {p['source']}")
        return

    supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    vc = voyageai.Client(api_key=VOYAGE_API_KEY)

    if args.check:
        run_check(supabase)
        return

    if args.reset:
        run_reset(supabase)

    if not pdfs:
        print("❌ PDF 파일이 없습니다. DB_최신/ 폴더를 확인하세요.")
        return

    run_embed(supabase, vc, pdfs)


if __name__ == "__main__":
    main()