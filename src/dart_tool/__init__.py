"""dart_tool — OpenDART 정기공시 다운로더.

코어 라이브러리 + CLI + MCP 3면으로 사용한다.

    from dart_tool import DartDownloader
    dl = DartDownloader()
    dl.download("삼성전자", years=10)
"""

from .config import AppConfig, MissingApiKeyError, load_config
from .corp_index import (
    AmbiguousCompanyError,
    CompanyNotFoundError,
    CorpIndexError,
)
from .downloader import DartDownloader
from .models import Company, DownloadResult, Filing, SearchResult

__all__ = [
    "DartDownloader",
    "AppConfig",
    "load_config",
    "MissingApiKeyError",
    "Company",
    "Filing",
    "DownloadResult",
    "SearchResult",
    "CorpIndexError",
    "CompanyNotFoundError",
    "AmbiguousCompanyError",
]
