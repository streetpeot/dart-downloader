"""커맨드라인 인터페이스.

    dart-dl search 삼성
    dart-dl download 삼성전자 --years 10
    dart-dl download 005930 --types 사업보고서
    dart-dl batch companies.txt
    dart-dl list [회사명]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import MissingApiKeyError, load_config
from .downloader import DartDownloader


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dart-dl", description="OpenDART 정기공시 다운로더"
    )
    p.add_argument("--config", default="config.yaml", help="설정 파일 경로")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("search", help="회사명/종목번호로 기업 검색")
    sp.add_argument("query", help="회사명 또는 6자리 종목번호")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--years", type=int, default=None, help="최근 N년 (기본 10)")
    common.add_argument("--since", default=None, help="시작일 YYYYMMDD")
    common.add_argument("--until", default=None, help="종료일 YYYYMMDD")
    common.add_argument(
        "--types", nargs="+", default=None,
        help="보고서 종류 필터 (예: 사업보고서 반기보고서)",
    )

    dp = sub.add_parser("download", parents=[common], help="단일 회사 정기공시 다운로드")
    dp.add_argument("company", help="회사명 또는 종목번호")

    bp = sub.add_parser("batch", parents=[common], help="목록 파일로 일괄 다운로드")
    bp.add_argument("file", help="한 줄에 하나씩 회사명/종목번호가 적힌 텍스트 파일")

    lp = sub.add_parser("list", help="받은 공시 목록 확인")
    lp.add_argument("company", nargs="?", default=None, help="회사명(생략 시 전체)")

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config = load_config(args.config)

    try:
        if args.command == "search":
            return _cmd_search(config, args)
        downloader = DartDownloader(config)
        if args.command == "download":
            return _cmd_download(downloader, args)
        if args.command == "batch":
            return _cmd_batch(downloader, args)
        if args.command == "list":
            return _cmd_list(downloader, args)
    except MissingApiKeyError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 1


def _cmd_search(config, args) -> int:
    # 검색만 할 때도 인증키가 필요(corpCode.xml 다운로드).
    downloader = DartDownloader(config)
    result = downloader.search(args.query)
    if not result.candidates:
        print(f"'{args.query}'에 해당하는 기업이 없습니다.")
        return 1
    for c in result.candidates[:50]:
        mark = c.stock_code or "(비상장)"
        print(f"  {c.corp_name}\t{mark}\tcorp_code={c.corp_code}")
    if len(result.candidates) > 50:
        print(f"  ... 외 {len(result.candidates) - 50}건")
    return 0


def _cmd_download(downloader: DartDownloader, args) -> int:
    result = downloader.download(
        args.company,
        years=args.years,
        since=args.since,
        until=args.until,
        report_types=args.types,
    )
    print(result.summary())
    return 0 if result.ok else 1


def _cmd_batch(downloader: DartDownloader, args) -> int:
    path = Path(args.file)
    if not path.exists():
        print(f"파일을 찾을 수 없습니다: {path}", file=sys.stderr)
        return 2
    companies = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    results = downloader.batch(
        companies,
        years=args.years,
        since=args.since,
        until=args.until,
        report_types=args.types,
    )
    failed = 0
    for r in results:
        print(r.summary())
        if not r.ok:
            failed += 1
    print(f"\n총 {len(results)}개 회사 / 실패 {failed}")
    return 0 if failed == 0 else 1


def _cmd_list(downloader: DartDownloader, args) -> int:
    data = downloader.list_downloaded(args.company)
    if not data:
        print("받은 공시가 없습니다.")
        return 0
    for company, dirs in data.items():
        print(f"{company} ({len(dirs)}건)")
        for d in dirs:
            print(f"  {Path(d).name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
