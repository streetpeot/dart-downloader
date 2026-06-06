"""오케스트레이션: 해석 → 목록 → 다운로드 → 폴더정리 → 중복스킵."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from .client import DartApiError, DartClient
from .config import AppConfig, load_config
from .corp_index import (
    AmbiguousCompanyError,
    CompanyNotFoundError,
    CorpIndex,
)
from .models import Company, DownloadResult, SearchResult


def _date_range(years: int | None, since: str | None, until: str | None) -> tuple[str, str]:
    """수집 기간(YYYYMMDD) 계산. since/until 우선, 없으면 최근 years 년."""
    today = date.today()
    end = until or today.strftime("%Y%m%d")
    if since:
        return since, end
    yrs = years if years is not None else 10
    # OpenDART 최소 시작일은 1999-01-01.
    start_dt = today - timedelta(days=365 * yrs + 1)
    start = max(start_dt, date(1999, 1, 1)).strftime("%Y%m%d")
    return start, end


class DartDownloader:
    """라이브러리 진입점. CLI·MCP 가 공유하는 코어."""

    def __init__(self, config: AppConfig | None = None):
        self.config = config or load_config()
        api_key = self.config.require_api_key()
        self.corp_index = CorpIndex(
            api_key,
            self.config.corp_index_dir,
            refresh_days=self.config.corp_index.refresh_days,
        )
        self.client = DartClient(api_key)
        from .storage import Storage  # 지연 import (순환 방지 불필요하나 명확성)

        self.storage = Storage(self.config.disclosures_dir)

    # ── 검색 ─────────────────────────────────────────────────
    def search(self, query: str, listed_only: bool = False) -> SearchResult:
        candidates = self.corp_index.search(query, listed_only=listed_only)
        return SearchResult(query=query, candidates=candidates)

    # ── 단일 회사 다운로드 ────────────────────────────────────
    def download(
        self,
        company: str,
        *,
        years: int | None = None,
        since: str | None = None,
        until: str | None = None,
        report_types: list[str] | None = None,
    ) -> DownloadResult:
        """회사명/종목번호로 정기공시를 받아 저장."""
        rtypes = report_types if report_types is not None else self.config.defaults.report_types
        try:
            resolved = self.corp_index.resolve(company, listed_only=True)
        except CompanyNotFoundError as exc:
            return DownloadResult(company=_stub(company), error=str(exc))
        except AmbiguousCompanyError as exc:
            return DownloadResult(company=_stub(company), error=str(exc))

        return self._download_resolved(
            resolved,
            years=years if years is not None else self.config.defaults.years,
            since=since,
            until=until,
            report_types=rtypes,
        )

    def _download_resolved(
        self,
        company: Company,
        *,
        years: int | None,
        since: str | None,
        until: str | None,
        report_types: list[str] | None,
    ) -> DownloadResult:
        result = DownloadResult(company=company)
        bgn, end = _date_range(years, since, until)
        try:
            filings = self.client.list_filings(
                company.corp_code, bgn, end, report_types=report_types
            )
        except DartApiError as exc:
            result.error = str(exc)
            return result

        for filing in filings:
            if self.storage.has(company, filing):
                result.skipped.append(filing.rcept_no)
                continue
            try:
                files = self.client.download_document(filing.rcept_no)
                saved = self.storage.save(company, filing, files)
                result.downloaded.extend(str(p) for p in saved)
            except (DartApiError, OSError):
                result.failed.append(filing.rcept_no)
        return result

    # ── 배치 ─────────────────────────────────────────────────
    def batch(
        self,
        companies: list[str],
        *,
        years: int | None = None,
        since: str | None = None,
        until: str | None = None,
        report_types: list[str] | None = None,
    ) -> list[DownloadResult]:
        """여러 회사를 일괄 다운로드. 일부 실패해도 나머지 계속 진행."""
        results: list[DownloadResult] = []
        for name in companies:
            name = name.strip()
            if not name:
                continue
            results.append(
                self.download(
                    name,
                    years=years,
                    since=since,
                    until=until,
                    report_types=report_types,
                )
            )
        return results

    # ── 보유 목록 ─────────────────────────────────────────────
    def list_downloaded(self, company: str | None = None) -> dict[str, list[str]]:
        if company:
            try:
                resolved = self.corp_index.resolve(company, listed_only=False)
            except (CompanyNotFoundError, AmbiguousCompanyError) as exc:
                return {"_error": [str(exc)]}
            dirs = self.storage.list_company(resolved)
            return {self.storage.company_dir(resolved).name: [str(p) for p in dirs]}
        return {k: [str(p) for p in v] for k, v in self.storage.list_all().items()}


def _stub(name: str) -> Company:
    """해석 실패 시 결과에 담을 임시 Company."""
    return Company(corp_code="", corp_name=name, stock_code="")
