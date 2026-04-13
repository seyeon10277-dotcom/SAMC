"""
PDF 검토내역서 생성 유틸 — 세연 담당
TODO: WeasyPrint + 나눔고딕 폰트로 구현 예정
      backend/fonts/NanumGothic.ttf 파일 필요
"""


def generate_report_pdf(case_id: str, result: dict) -> bytes:
    """
    기능5 검토내역서 PDF 생성.

    Args:
        case_id: 검역 건 ID
        result: step6_label 결과 dict

    Returns:
        PDF 바이트
    """
    # TODO: WeasyPrint HTML 템플릿 작성 후 구현
    raise NotImplementedError("PDF 생성 기능은 준비 중입니다.")
