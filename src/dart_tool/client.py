"""OpenDART API 클라이언트.

- 공시목록 조회: list.json (pblntf_ty=A, 정기공시)
- 문서원본 다운로드: document.xml (ZIP → 원본 XML)
"""

from __future__ import annotations

import io
import time
import zipfile

import requests

from .models import Filing

LIST_URL = "https://opendart.fss.or.kr/api/list.json"
DOCUMENT_URL = "https://opendart.fss.or.kr/api/document.xml"

# 정기공시 세부유형 코드 → 보고서명 키워드
REPORT_TYPE_DETAIL = {
    "사업보고서": "A001",
    "반기보고서": "A002",
    "분기보고서": "A003",
}


class DartApiError(RuntimeError):
    """OpenDART 응답 오류(status != 000, 013 제외)."""

    def __init__(self, status: str, message: str):
        self.status = status
        self.message = message
        super().__init__(f"OpenDART 오류 [{status}] {message}")


class RateLimitError(DartApiError):
    """사용한도 초과(status 020)."""


class DartClient:
    """OpenDART REST 클라이언트."""

    def __init__(self, api_key: str, *, max_retries: int = 4, backoff: float = 2.0):
        self.api_key = api_key
        self.max_retries = max_retries
        self.backoff = backoff
        self.session = requests.Session()

    # ── 공시목록 ─────────────────────────────────────────────
    def list_filings(
        self,
        corp_code: str,
        bgn_de: str,
        end_de: str,
        report_types: list[str] | None = None,
    ) -> list[Filing]:
        """정기공시 목록을 기간 내 전체 페이지에 걸쳐 조회.

        report_types 가 단일 정기공시 세부유형이면 서버측 필터(pblntf_detail_ty)를
        사용하고, 복수/미지정이면 pblntf_ty=A(정기공시 전체)로 받아 보고서명으로
        클라이언트 필터링한다.
        """
        params = {
            "crtfc_key": self.api_key,
            "corp_code": corp_code,
            "bgn_de": bgn_de,
            "end_de": end_de,
            "page_count": 100,
            "last_reprt_at": "N",
        }
        detail = self._single_detail_code(report_types)
        if detail:
            params["pblntf_detail_ty"] = detail
        else:
            params["pblntf_ty"] = "A"  # 정기공시 전체

        filings: list[Filing] = []
        page_no = 1
        while True:
            page = self._get_json({**params, "page_no": page_no})
            for row in page.get("list", []):
                filings.append(
                    Filing(
                        rcept_no=row["rcept_no"],
                        report_nm=row["report_nm"],
                        rcept_dt=row["rcept_dt"],
                        corp_code=row.get("corp_code", corp_code),
                        corp_name=row.get("corp_name", ""),
                        flr_nm=row.get("flr_nm", ""),
                    )
                )
            total_page = int(page.get("total_page", 1))
            if page_no >= total_page:
                break
            page_no += 1

        if not detail and report_types:
            filings = [
                f for f in filings if any(t in f.report_nm for t in report_types)
            ]
        return filings

    @staticmethod
    def _single_detail_code(report_types: list[str] | None) -> str | None:
        """report_types 가 정확히 하나의 정기공시 세부유형이면 코드 반환."""
        if report_types and len(report_types) == 1:
            return REPORT_TYPE_DETAIL.get(report_types[0])
        return None

    # ── 문서원본 ─────────────────────────────────────────────
    def download_document(self, rcept_no: str) -> dict[str, bytes]:
        """접수번호로 문서원본 ZIP 을 받아 {파일명: 바이트} 로 반환."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            resp = self.session.get(
                DOCUMENT_URL,
                params={"crtfc_key": self.api_key, "rcept_no": rcept_no},
                timeout=120,
            )
            resp.raise_for_status()
            # ZIP 이 아니면 status/message JSON(오류) 이다.
            if resp.content[:2] == b"PK":
                with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                    return {n: zf.read(n) for n in zf.namelist()}
            try:
                err = resp.json()
            except ValueError:
                err = {"status": "?", "message": resp.text[:200]}
            status = str(err.get("status", "?"))
            if status == "020":  # 한도초과 → 백오프 재시도
                last_exc = RateLimitError(status, err.get("message", ""))
                time.sleep(self.backoff * (attempt + 1))
                continue
            raise DartApiError(status, err.get("message", ""))
        raise last_exc or DartApiError("?", "문서 다운로드 실패")

    # ── 내부 ─────────────────────────────────────────────────
    def _get_json(self, params: dict) -> dict:
        """list.json 호출 + status 처리 + 한도초과 재시도."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            resp = self.session.get(LIST_URL, params=params, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            status = str(data.get("status", "000"))
            if status == "000":
                return data
            if status == "013":  # 조회 데이터 없음 → 빈 결과
                return {"list": [], "total_page": 0}
            if status == "020":
                last_exc = RateLimitError(status, data.get("message", ""))
                time.sleep(self.backoff * (attempt + 1))
                continue
            raise DartApiError(status, data.get("message", ""))
        raise last_exc or DartApiError("?", "목록 조회 실패")
