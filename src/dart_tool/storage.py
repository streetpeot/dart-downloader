"""회사별 폴더 저장 및 중복 판정.

레이아웃:
    <disclosures>/<회사명_종목코드>/<rcept_dt>_<report_nm>_<rcept_no>/...xml

중복 판정은 접수번호(rcept_no) 기준. 해당 접수번호 폴더가 이미 있으면 스킵한다.
"""

from __future__ import annotations

import re
from pathlib import Path

from .models import Company, Filing

_SAFE = re.compile(r'[\\/:*?"<>|]+')


def _safe(name: str) -> str:
    return _SAFE.sub("_", name).strip().rstrip(".")


class Storage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def company_dir(self, company: Company) -> Path:
        return self.root / _safe(company.folder_name)

    def filing_dir(self, company: Company, filing: Filing) -> Path:
        name = _safe(f"{filing.rcept_dt}_{filing.report_nm}_{filing.rcept_no}")
        return self.company_dir(company) / name

    def has(self, company: Company, filing: Filing) -> bool:
        """이미 받은 공시인지(폴더 존재 + 내부에 파일 1개 이상)."""
        d = self.filing_dir(company, filing)
        return d.is_dir() and any(d.iterdir())

    def save(
        self, company: Company, filing: Filing, files: dict[str, bytes]
    ) -> list[Path]:
        """문서원본 파일들을 접수번호 폴더에 저장하고 경로 목록 반환."""
        d = self.filing_dir(company, filing)
        d.mkdir(parents=True, exist_ok=True)
        saved: list[Path] = []
        for fname, content in files.items():
            target = d / _safe(Path(fname).name)
            target.write_bytes(content)
            saved.append(target)
        return saved

    def list_company(self, company: Company) -> list[Path]:
        """해당 회사의 저장된 공시 폴더 목록."""
        d = self.company_dir(company)
        if not d.is_dir():
            return []
        return sorted(p for p in d.iterdir() if p.is_dir())

    def list_all(self) -> dict[str, list[Path]]:
        """전체 회사 → 공시 폴더 목록."""
        if not self.root.is_dir():
            return {}
        result: dict[str, list[Path]] = {}
        for cdir in sorted(self.root.iterdir()):
            if cdir.is_dir():
                result[cdir.name] = sorted(p for p in cdir.iterdir() if p.is_dir())
        return result
