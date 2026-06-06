"""FastMCP 서버 — DartDownloader 를 MCP 도구로 노출.

다른 프로세스(LLM 에이전트 등)가 회사명/종목번호로 정기공시 XML 을 받아
회사별 폴더에 정리하도록 한다. 이 서버 자체에는 LLM 이 들어가지 않는다.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastmcp import Context, FastMCP

from .config import MissingApiKeyError, load_config
from .downloader import DartDownloader

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_CONFIG_PATH = _PROJECT_ROOT / "config.yaml"


@asynccontextmanager
async def lifespan(server):
    """DartDownloader 를 1회 구성. 인증키가 없으면 에러를 보관하고 도구에서 안내."""
    config = load_config(str(_CONFIG_PATH))
    downloader = None
    init_error = ""
    try:
        downloader = DartDownloader(config)
    except MissingApiKeyError as exc:
        init_error = str(exc)
    yield {"downloader": downloader, "init_error": init_error}


mcp = FastMCP(
    "dart",
    instructions=(
        "OpenDART 정기공시 다운로더. 회사명 또는 종목번호로 사업/반기/분기보고서 "
        "원본(XML)을 받아 회사별 폴더에 저장한다. search_company 로 기업을 확인하고 "
        "download_filings/download_batch 로 받는다."
    ),
    lifespan=lifespan,
)


def _get(ctx: Context) -> DartDownloader:
    dl = ctx.lifespan_context["downloader"]
    if dl is None:
        raise RuntimeError(ctx.lifespan_context["init_error"])
    return dl


# ── 도구 ─────────────────────────────────────────────────────────

@mcp.tool()
def search_company(ctx: Context, query: str) -> str:
    """회사명(부분일치) 또는 6자리 종목번호로 기업을 검색한다.

    여러 기업이 매칭될 수 있으므로 다운로드 전 정확한 회사명을 확인하는 용도.
    """
    dl = _get(ctx)
    result = dl.search(query)
    if not result.candidates:
        return f"'{query}'에 해당하는 기업이 없습니다."
    lines = [f"━━━ '{query}' 검색결과 {len(result.candidates)}건 ━━━"]
    for c in result.candidates[:50]:
        mark = c.stock_code or "(비상장)"
        lines.append(f"  {c.corp_name}\t{mark}\tcorp_code={c.corp_code}")
    if len(result.candidates) > 50:
        lines.append(f"  ... 외 {len(result.candidates) - 50}건")
    return "\n".join(lines)


@mcp.tool()
def download_filings(
    ctx: Context,
    company: str,
    years: int | None = None,
    since: str | None = None,
    until: str | None = None,
    report_types: list[str] | None = None,
) -> str:
    """한 회사의 정기공시를 받아 회사별 폴더에 저장한다.

    company: 회사명 또는 6자리 종목번호.
    years: 최근 N년(기본 10). since/until(YYYYMMDD)을 주면 그 기간 우선.
    report_types: 보고서명 필터(예: ["사업보고서"]). 생략 시 정기공시 전체.
    이미 받은 공시는 자동으로 건너뛴다.
    """
    dl = _get(ctx)
    result = dl.download(
        company, years=years, since=since, until=until, report_types=report_types
    )
    return _format_result(result)


@mcp.tool()
def download_batch(
    ctx: Context,
    companies: list[str],
    years: int | None = None,
    since: str | None = None,
    until: str | None = None,
    report_types: list[str] | None = None,
) -> str:
    """여러 회사의 정기공시를 일괄로 받는다. 일부 실패해도 나머지는 계속 진행한다."""
    dl = _get(ctx)
    results = dl.batch(
        companies, years=years, since=since, until=until, report_types=report_types
    )
    lines = [_format_result(r) for r in results]
    failed = sum(1 for r in results if not r.ok)
    lines.append(f"━━━ 총 {len(results)}개 회사 / 실패 {failed} ━━━")
    return "\n".join(lines)


@mcp.tool()
def list_downloaded(ctx: Context, company: str | None = None) -> str:
    """이미 받아 저장된 공시 목록을 본다. company 생략 시 전체."""
    dl = _get(ctx)
    data = dl.list_downloaded(company)
    if not data:
        return "받은 공시가 없습니다."
    if "_error" in data:
        return data["_error"][0]
    lines = []
    for name, dirs in data.items():
        lines.append(f"{name} ({len(dirs)}건)")
        for d in dirs:
            lines.append(f"  {Path(d).name}")
    return "\n".join(lines)


def _format_result(result) -> str:
    lines = [result.summary()]
    if result.downloaded:
        lines.append(f"  저장 위치: {Path(result.downloaded[0]).parent.parent}")
    return "\n".join(lines)


# ── 진입점 ───────────────────────────────────────────────────────

def run():
    """MCP 서버 실행(stdio transport)."""
    mcp.run()


if __name__ == "__main__":
    run()
