# DART Downloader

회사명 또는 종목번호를 입력하면 OpenDART에서 **정기공시 원본(XML)** 을 받아
**회사별 폴더로 정리**하는 도구. **MCP·CLI·라이브러리** 3면으로 사용한다.

다른 프로세스(LLM 에이전트 등)가 MCP로 호출해 받은 XML을 자기 LLM에 먹이는
RAG/context grounding 파이프라인의 *입력단*. 도구 자체에는 LLM이 들어가지 않는다.

## 설치

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -e .
cp config.yaml.example config.yaml   # 그리고 dart.api_key 채우기
```

## 인증키 (준비물, 무료)

1. 네이버에 "전자공시 api발급" 검색 → https://opendart.fss.or.kr
2. 인증키 신청/관리에서 이메일 등록 → 40자리 키 발급
3. `config.yaml`의 `dart.api_key`에 넣거나 `export DART_API_KEY="키"`

## CLI

```bash
dart-dl search 삼성전자              # 기업 검색(회사명/종목번호)
dart-dl download 삼성전자 --years 10  # 단일 회사 정기공시 다운로드
dart-dl download 005930 --types 사업보고서
dart-dl download 삼성전자 --since 20200101 --until 20231231
dart-dl batch companies.txt          # 한 줄에 하나씩 일괄
dart-dl list 삼성전자                 # 받은 목록 확인
```

이미 받은 공시는 자동으로 건너뛴다(접수번호 기준).

## 라이브러리

```python
from dart_tool import DartDownloader

dl = DartDownloader()
dl.download("삼성전자", years=10)
dl.batch(["삼성전자", "SK하이닉스"], years=5)
for path in dl.list_downloaded("삼성전자").values():
    ...
```

## MCP

`.mcp.json`의 venv 절대경로를 본인 환경에 맞게 조정 후 MCP 클라이언트에 등록.

도구: `search_company`, `download_filings`, `download_batch`, `list_downloaded`

```bash
.venv/bin/python -m dart_tool.mcp_server   # stdio 서버 직접 실행
```

## 저장 구조

```
data/disclosures/<회사명_종목코드>/<접수일>_<보고서명>_<접수번호>/*.xml
data/corp_index/CORPCODE.xml          # 기업코드 캐시(refresh_days마다 갱신)
```

## 테스트

```bash
.venv/bin/python -m pytest        # 단위 테스트(네트워크 미사용)
```

## 데이터 출처 · 면책

데이터는 금융감독원 OpenDART 공개 API. 인증키는 로컬에만 저장되며 외부로
전송되지 않는다(OpenDART 외 외부 통신 없음). 이 도구는 공시 수집 보조 수단일
뿐, 투자 판단과 결과의 책임은 이용자 본인에게 있다.

> ⚠️ `config.yaml`에는 인증키가 들어가므로 **버전관리에서 제외**된다(`.gitignore`).
> 클론 후 `config.yaml.example`을 복사해 본인 키를 채워 사용한다.

## 라이선스

GNU General Public License v3.0 — [LICENSE](LICENSE) 참조.
