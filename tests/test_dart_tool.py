"""DartDownloader 단위 테스트 (네트워크 미사용, OpenDART 응답 목킹)."""

from __future__ import annotations

import io
import zipfile

import pytest

from dart_tool.client import DartApiError, DartClient
from dart_tool.corp_index import (
    AmbiguousCompanyError,
    CompanyNotFoundError,
    CorpIndex,
)
from dart_tool.downloader import _date_range
from dart_tool.models import Company, Filing
from dart_tool.storage import Storage

# ── 픽스처 ───────────────────────────────────────────────────────

CORPCODE_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<result>
  <list><corp_code>00126380</corp_code><corp_name>\xec\x82\xbc\xec\x84\xb1\xec\xa0\x84\xec\x9e\x90</corp_name><stock_code>005930</stock_code><modify_date>20240101</modify_date></list>
  <list><corp_code>00164779</corp_code><corp_name>SK\xed\x95\x98\xec\x9d\xb4\xeb\x8b\x89\xec\x8a\xa4</corp_name><stock_code>000660</stock_code><modify_date>20240101</modify_date></list>
  <list><corp_code>00999001</corp_code><corp_name>\xec\x82\xbc\xec\x84\xb1\xeb\xac\xbc\xec\x82\xb0</corp_name><stock_code>028260</stock_code><modify_date>20240101</modify_date></list>
  <list><corp_code>00999002</corp_code><corp_name>\xec\x82\xbc\xec\x84\xb1\xeb\xb9\x84\xec\x83\x81\xed\x9a\x8c\xec\x82\xac</corp_name><stock_code></stock_code><modify_date>20240101</modify_date></list>
</result>
"""
# corp_name 값: 삼성전자 / SK하이닉스 / 삼성물산 / 삼성비상회사(비상장)


@pytest.fixture
def corp_index(tmp_path):
    idx = CorpIndex(api_key="x", cache_dir=tmp_path, refresh_days=7)
    idx.cache_file.write_bytes(CORPCODE_XML)  # 캐시 선주입 → 다운로드 안 함
    return idx


# ── CorpIndex ────────────────────────────────────────────────────

def test_search_by_stock_code(corp_index):
    matches = corp_index.search("005930")
    assert len(matches) == 1
    assert matches[0].corp_name == "삼성전자"


def test_search_by_partial_name(corp_index):
    matches = corp_index.search("삼성")
    names = {m.corp_name for m in matches}
    assert "삼성전자" in names and "삼성물산" in names


def test_resolve_exact_name(corp_index):
    company = corp_index.resolve("삼성전자")
    assert company.corp_code == "00126380"


def test_resolve_not_found(corp_index):
    with pytest.raises(CompanyNotFoundError):
        corp_index.resolve("없는회사이름")


def test_resolve_ambiguous(corp_index):
    with pytest.raises(AmbiguousCompanyError) as exc:
        corp_index.resolve("삼성")  # 삼성전자/삼성물산 등 복수
    assert len(exc.value.candidates) >= 2


def test_listed_only_excludes_unlisted(corp_index):
    matches = corp_index.search("삼성", listed_only=True)
    assert all(m.is_listed for m in matches)


# ── Storage ──────────────────────────────────────────────────────

def test_storage_save_and_dedup(tmp_path):
    storage = Storage(tmp_path)
    company = Company(corp_code="00126380", corp_name="삼성전자", stock_code="005930")
    filing = Filing(
        rcept_no="20240101000001", report_nm="사업보고서", rcept_dt="20240101",
        corp_code="00126380", corp_name="삼성전자",
    )
    assert not storage.has(company, filing)
    saved = storage.save(company, filing, {"doc.xml": b"<xml/>"})
    assert len(saved) == 1 and saved[0].exists()
    assert storage.has(company, filing)  # 이제 보유 → 스킵 대상
    # 폴더명에 회사명_종목코드 포함
    assert "삼성전자_005930" in str(saved[0])


def test_storage_folder_name_sanitizes():
    c = Company(corp_code="1", corp_name="A/B:C*?", stock_code="000001")
    assert "/" not in c.folder_name and ":" not in c.folder_name


# ── DartClient (requests 세션 목킹) ──────────────────────────────

class FakeResp:
    def __init__(self, *, json_data=None, content=b""):
        self._json = json_data
        self.content = content
        self.text = "" if json_data is None else str(json_data)

    def raise_for_status(self):
        pass

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


def test_list_filings_paginates_and_filters(monkeypatch):
    client = DartClient(api_key="x")
    pages = {
        1: {"status": "000", "total_page": 2, "list": [
            {"rcept_no": "1", "report_nm": "사업보고서 (2023.12)", "rcept_dt": "20240301", "corp_code": "00126380"},
            {"rcept_no": "2", "report_nm": "감사보고서제출", "rcept_dt": "20240302", "corp_code": "00126380"},
        ]},
        2: {"status": "000", "total_page": 2, "list": [
            {"rcept_no": "3", "report_nm": "분기보고서 (2024.03)", "rcept_dt": "20240515", "corp_code": "00126380"},
        ]},
    }

    def fake_get(url, params=None, timeout=None):
        return FakeResp(json_data=pages[params["page_no"]])

    monkeypatch.setattr(client.session, "get", fake_get)
    # 복수 종류 필터 → 클라이언트 측 보고서명 매칭
    filings = client.list_filings("00126380", "20140101", "20240101",
                                  report_types=["사업보고서", "분기보고서"])
    rcepts = {f.rcept_no for f in filings}
    assert rcepts == {"1", "3"}  # 감사보고서제출 제외


def test_list_filings_no_data_status_013(monkeypatch):
    client = DartClient(api_key="x")
    monkeypatch.setattr(client.session, "get",
                        lambda *a, **k: FakeResp(json_data={"status": "013", "message": "없음"}))
    assert client.list_filings("00000000", "20140101", "20240101") == []


def test_list_filings_error_status_raises(monkeypatch):
    client = DartClient(api_key="x")
    monkeypatch.setattr(client.session, "get",
                        lambda *a, **k: FakeResp(json_data={"status": "100", "message": "키오류"}))
    with pytest.raises(DartApiError):
        client.list_filings("00000000", "20140101", "20240101")


def test_download_document_extracts_zip(monkeypatch):
    client = DartClient(api_key="x")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("00126380.xml", b"<document>hi</document>")
    monkeypatch.setattr(client.session, "get",
                        lambda *a, **k: FakeResp(content=buf.getvalue()))
    files = client.download_document("20240101000001")
    assert files["00126380.xml"] == b"<document>hi</document>"


# ── 기간 계산 ────────────────────────────────────────────────────

def test_date_range_since_until_priority():
    assert _date_range(10, "20200101", "20201231") == ("20200101", "20201231")


def test_date_range_floor_1999():
    start, _ = _date_range(100, None, None)  # 100년 전 → 1999 하한
    assert start == "19990101"
