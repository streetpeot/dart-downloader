"""Pydantic data models for DartDownloader."""

from __future__ import annotations

from pydantic import BaseModel


class Company(BaseModel):
    """OpenDART 기업 정보(corpCode.xml 한 행)."""

    corp_code: str          # 8자리 고유번호
    corp_name: str          # 정식 회사명
    stock_code: str = ""    # 6자리 종목번호(상장사만)

    @property
    def is_listed(self) -> bool:
        return bool(self.stock_code)

    @property
    def folder_name(self) -> str:
        """저장 폴더명: '회사명_종목코드' (비상장은 '회사명_corp_code')."""
        suffix = self.stock_code or self.corp_code
        safe = "".join(c for c in self.corp_name if c not in '\\/:*?"<>|').strip()
        return f"{safe}_{suffix}"


class Filing(BaseModel):
    """정기공시 한 건(list.json 한 행)."""

    rcept_no: str           # 14자리 접수번호(고유)
    report_nm: str          # 보고서명
    rcept_dt: str           # 접수일자 YYYYMMDD
    corp_code: str
    corp_name: str
    flr_nm: str = ""        # 공시 제출인


class DownloadResult(BaseModel):
    """한 회사에 대한 다운로드 결과 요약."""

    company: Company
    downloaded: list[str] = []   # 새로 받은 파일 경로
    skipped: list[str] = []      # 이미 보유해 건너뛴 rcept_no
    failed: list[str] = []       # 실패한 rcept_no
    error: str = ""              # 회사 단위 실패 사유(해석 실패 등)

    @property
    def ok(self) -> bool:
        return not self.error

    def summary(self) -> str:
        if self.error:
            return f"{self.company.corp_name}: 실패 — {self.error}"
        return (
            f"{self.company.corp_name}({self.company.stock_code or self.company.corp_code}): "
            f"받음 {len(self.downloaded)} / 스킵 {len(self.skipped)} / 실패 {len(self.failed)}"
        )


class SearchResult(BaseModel):
    """회사명/종목번호 검색 결과."""

    query: str
    candidates: list[Company] = []
