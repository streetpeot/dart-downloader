# DART Downloader — 설계 문서

- 작성일: 2026-06-06
- 상태: 승인됨 (구현 진행)
- 위치: `/Volumes/삼성SSD_2TB/Agents/DartDownloader`

## 1. 개요

회사명 또는 종목번호를 입력하면 OpenDART에서 **정기공시 원본(XML)** 을 받아
**회사별 폴더로 정리**하는 도구. MCP·CLI·라이브러리(import) 3면으로 사용한다.
다른 프로세스가 MCP로 호출해 데이터를 받아 자기 LLM에 먹이는 RAG/context
grounding 파이프라인의 **입력단**. 도구 자체에는 LLM이 들어가지 않는다.

영감: 네이버 블로그 "전자공시 다운로더"(bambooinvesting). 차이점은 GUI/exe가
아니라 헤드리스 + MCP, 크로스플랫폼(Windows/macOS), XML 원본 전용.

## 2. 요구사항

### 확정 결정사항
- **입력**: 회사명("삼성전자") 또는 종목번호("005930")
- **출력 포맷**: 원본 XML 전용 (OpenDART 문서원본 API의 ZIP→XML). PDF 미지원.
- **인터페이스**: 공용 코어 라이브러리 위에 CLI + MCP + import 3면 노출
- **수집 범위**: 기본 최근 N년(기본 10년), 파라미터로 확장. 보고서 종류는 기본
  정기공시 전체(사업/반기/분기) + 선택적 필터
- **인증키**: `config.yaml` 기본 저장 + 환경변수 `DART_API_KEY` 오버라이드.
  로컬에만 저장, 외부 전송 없음 (OpenDART 외 외부 통신 없음)
- **플랫폼**: Windows/macOS 모두 동작 (Python/pathlib). MCP 등록은 venv
  절대경로 방식(기존 TelegramConnection 패턴 A), `.mcp.json`은 머신별로 경로 조정
- **GUI/exe**: 없음
- **LLM**: 도구 내부에 LLM 호출 없음

### 비목표 (YAGNI)
- PDF 출력, GUI, exe 패키징, LLM 요약/구조화, 정기공시 외 공시 유형(주요사항·지분 등)

## 3. 아키텍처

```
DartDownloader/
├── .venv/
├── config.yaml
├── .mcp.json
├── pyproject.toml
├── src/dart_tool/
│   ├── __init__.py      # DartDownloader 진입 클래스 export
│   ├── config.py        # Pydantic AppConfig (yaml + env DART_API_KEY)
│   ├── models.py        # Company, Filing, DownloadResult 등
│   ├── corp_index.py    # corpCode.xml 다운로드·캐시, 회사명/종목번호 → corp_code
│   ├── client.py        # OpenDART API (list.json, document.xml)
│   ├── storage.py       # 회사별 폴더 레이아웃, 중복 판정(manifest)
│   ├── downloader.py    # 오케스트레이션: 해석→목록→다운로드→정리→스킵
│   ├── cli.py           # argparse CLI (search/download/batch/list)
│   └── mcp_server.py    # FastMCP 래퍼
├── data/
│   ├── disclosures/<회사명_종목코드>/*.xml
│   └── corp_index/CORPCODE.xml (캐시)
└── tests/
```

**핵심 부품 — corp_code 해석기(`corp_index.py`)**: OpenDART는 8자리 `corp_code`로만
조회 가능. 회사명·종목번호로는 직접 조회 불가. 전체 기업코드 파일
(`corpCode.xml`, 모든 상장/비상장사 corp_code·corp_name·stock_code)을 1회 받아
캐시하고 회사명/종목번호 → corp_code로 변환한다. `corp_index.refresh_days`마다 갱신.

## 4. 데이터 흐름

1. 입력: 회사명 또는 종목번호
2. 해석: `corp_index` → `corp_code`. 모호하면 후보 리스트 반환(추측 금지)
3. 목록조회: `client.list_filings(corp_code, since, until, report_types)` →
   정기공시 목록(rcept_no, report_nm, rcept_dt)
4. 중복판정: `storage`가 접수번호(rcept_no) 기준 기존 보유분 스킵
5. 다운로드: `client.download_document(rcept_no)` → ZIP → XML 추출 →
   `data/disclosures/<회사명_종목코드>/`에 저장
6. 반환: 받음/스킵/실패 수 + 저장 경로 요약 (`DownloadResult`)

## 5. OpenDART API 사용

- 기업코드: `GET /api/corpCode.xml?crtfc_key=KEY` → ZIP(CORPCODE.xml).
  필드: corp_code(8), corp_name, stock_code(상장사만 6자리), modify_date
- 공시목록: `GET /api/list.json?crtfc_key=&corp_code=&bgn_de=&end_de=&pblntf_ty=A&page_no=&page_count=100`
  - `pblntf_ty=A` = 정기공시. 보고서 종류 세부필터는 `pblntf_detail_ty`
    (A001=사업, A002=반기, A003=분기) 또는 report_nm 문자열 매칭
  - 페이지네이션: total_page까지 순회
- 문서원본: `GET /api/document.xml?crtfc_key=&rcept_no=` → ZIP(원본 XML 1개 이상).
  추출해 저장
- 응답 status: `000` 성공 / `013` 데이터없음 / `020` 사용한도초과 / `100,800,900,901` 등 오류

## 6. 인터페이스

### CLI
- `dart-dl search <query>` — 회사명/종목번호 후보 조회
- `dart-dl download <company> [--years N] [--since YYYYMMDD] [--until YYYYMMDD] [--types 사업보고서 ...]`
- `dart-dl batch <file.txt>` — 한 줄에 하나씩 일괄
- `dart-dl list [company]` — 받은 목록 확인

### MCP 도구 (FastMCP)
- `search_company(query)` → [{corp_code, corp_name, stock_code}]
- `download_filings(company, years=10, since?, until?, report_types?)` → 요약 + 경로
- `download_batch(companies[], years=10, ...)` → 회사별 요약
- `list_downloaded(company?)` → 보유 파일 목록

### 라이브러리
- `from dart_tool import DartDownloader` → `dl.search()`, `dl.download()`, `dl.batch()`, `dl.list_downloaded()`

## 7. 설정 (config.yaml)

```yaml
dart:
  api_key: ""          # 비우면 환경변수 DART_API_KEY 사용
paths:
  disclosures: data/disclosures
  corp_index: data/corp_index
defaults:
  years: 10
  report_types: [사업보고서, 반기보고서, 분기보고서]
corp_index:
  refresh_days: 7
```

## 8. 에러 처리

- API 키 없음 → 명확한 메시지 + 발급 안내("전자공시 api발급")
- 회사명 모호(복수 매칭) → 후보 반환, 추측 금지(CLI 목록 표시, MCP candidate 배열)
- 종목번호 없음/비상장 → 명확한 에러
- OpenDART status 코드별 처리. `020` 한도초과 → 지수 백오프 재시도
- 네트워크 실패 → 지수 백오프 재시도. 배치는 일부 실패해도 계속 진행 후 실패 보고
- 기업코드 캐시 만료(refresh_days 초과) → 자동 재다운로드

## 9. 기술 스택 & 테스트

- Python 3.11, `.venv`, Pydantic 2.x, FastMCP 3.x, PyYAML, `requests`, 표준 `argparse`
- 단위 테스트: OpenDART 응답 목/픽스처 고정 — corp_code 해석, 목록 파싱,
  ZIP 추출, 중복 스킵, 모호성 처리
- 통합 테스트 1개: 실제 `DART_API_KEY` 있을 때만 실행(없으면 skip)

## 10. 사용자 준비물

- **OpenDART 인증키**(40자리, 무료) — 이메일 등록으로 발급. `config.yaml` 또는
  `DART_API_KEY` 환경변수에 주입. 이 키가 있어야 end-to-end 동작.
