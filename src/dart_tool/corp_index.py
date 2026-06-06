"""기업코드(corp_code) 해석기.

OpenDART 는 8자리 corp_code 로만 조회가 가능하다. 회사명·종목번호로는 직접
조회할 수 없으므로, 전체 기업코드 파일(corpCode.xml)을 1회 받아 캐시하고
회사명/종목번호 → corp_code 로 변환한다.
"""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import requests
from defusedxml.ElementTree import fromstring as safe_fromstring

from .models import Company

CORP_CODE_URL = "https://opendart.fss.or.kr/api/corpCode.xml"


class CorpIndex:
    """corpCode.xml 기반 회사명/종목번호 → corp_code 해석기."""

    def __init__(self, api_key: str, cache_dir: Path, refresh_days: int = 7):
        self.api_key = api_key
        self.cache_dir = Path(cache_dir)
        self.refresh_days = refresh_days
        self._companies: list[Company] | None = None

    @property
    def cache_file(self) -> Path:
        return self.cache_dir / "CORPCODE.xml"

    # ── 캐시 관리 ──────────────────────────────────────────────
    def _is_stale(self) -> bool:
        if not self.cache_file.exists():
            return True
        age_days = (time.time() - self.cache_file.stat().st_mtime) / 86400
        return age_days > self.refresh_days

    def _download(self) -> bytes:
        """corpCode.xml(ZIP) 다운로드 후 XML 바이트 반환."""
        resp = requests.get(
            CORP_CODE_URL, params={"crtfc_key": self.api_key}, timeout=60
        )
        resp.raise_for_status()
        # 인증 실패 등은 ZIP 이 아니라 JSON 으로 status/message 가 온다.
        if resp.content[:2] != b"PK":
            raise CorpIndexError(
                f"기업코드 다운로드 실패(인증키 확인 필요): {resp.text[:200]}"
            )
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".xml"))
            return zf.read(name)

    def refresh(self) -> None:
        """캐시를 강제로 갱신한다."""
        xml_bytes = self._download()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file.write_bytes(xml_bytes)
        self._companies = None

    def _ensure_loaded(self) -> list[Company]:
        if self._companies is not None:
            return self._companies
        if self._is_stale():
            self.refresh()
        self._companies = self._parse(self.cache_file.read_bytes())
        return self._companies

    @staticmethod
    def _parse(xml_bytes: bytes) -> list[Company]:
        root = safe_fromstring(xml_bytes)
        companies: list[Company] = []
        for el in root.iter("list"):
            corp_code = (el.findtext("corp_code") or "").strip()
            corp_name = (el.findtext("corp_name") or "").strip()
            stock_code = (el.findtext("stock_code") or "").strip()
            if not corp_code:
                continue
            companies.append(
                Company(
                    corp_code=corp_code,
                    corp_name=corp_name,
                    stock_code=stock_code,
                )
            )
        return companies

    # ── 조회 ─────────────────────────────────────────────────
    def search(self, query: str, listed_only: bool = False) -> list[Company]:
        """회사명(부분일치) 또는 종목번호(정확일치)로 후보를 찾는다.

        - 6자리 숫자: 종목번호 정확 일치
        - 그 외: 회사명 정확 일치 우선, 없으면 부분 일치
        반환은 종목번호 보유(상장사) 우선으로 정렬.
        """
        companies = self._ensure_loaded()
        q = query.strip()

        if q.isdigit() and len(q) == 6:
            matches = [c for c in companies if c.stock_code == q]
        else:
            exact = [c for c in companies if c.corp_name == q]
            matches = exact or [c for c in companies if q in c.corp_name]

        if listed_only:
            matches = [c for c in matches if c.is_listed]

        matches.sort(key=lambda c: (not c.is_listed, c.corp_name))
        return matches

    def resolve(self, query: str, listed_only: bool = True) -> Company:
        """단일 회사로 확정. 0개면 NotFound, 2개 이상이면 Ambiguous 예외."""
        matches = self.search(query, listed_only=listed_only)
        if not matches:
            raise CompanyNotFoundError(f"'{query}'에 해당하는 기업을 찾지 못했습니다.")
        # 회사명 정확 일치가 유일하면 그것으로 확정.
        exact = [c for c in matches if c.corp_name == query.strip()]
        if len(exact) == 1:
            return exact[0]
        if len(matches) == 1:
            return matches[0]
        raise AmbiguousCompanyError(query, matches)


class CorpIndexError(RuntimeError):
    """기업코드 다운로드/파싱 오류."""


class CompanyNotFoundError(LookupError):
    """일치하는 기업이 없음."""


class AmbiguousCompanyError(LookupError):
    """복수 기업이 매칭되어 확정 불가."""

    def __init__(self, query: str, candidates: list[Company]):
        self.query = query
        self.candidates = candidates
        preview = ", ".join(
            f"{c.corp_name}({c.stock_code or c.corp_code})" for c in candidates[:10]
        )
        super().__init__(
            f"'{query}'에 여러 기업이 매칭됩니다: {preview}"
            + (" ..." if len(candidates) > 10 else "")
        )
