"""Configuration management for DartDownloader."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class DartConfig(BaseModel):
    api_key: str = ""


class PathsConfig(BaseModel):
    disclosures: str = "data/disclosures"
    corp_index: str = "data/corp_index"


class DefaultsConfig(BaseModel):
    years: int = 10
    report_types: list[str] = Field(
        default_factory=lambda: ["사업보고서", "반기보고서", "분기보고서"]
    )


class CorpIndexConfig(BaseModel):
    refresh_days: int = 7


class AppConfig(BaseModel):
    dart: DartConfig = DartConfig()
    paths: PathsConfig = PathsConfig()
    defaults: DefaultsConfig = DefaultsConfig()
    corp_index: CorpIndexConfig = CorpIndexConfig()

    # 설정 파일이 위치한 디렉터리. 상대 경로 해석의 기준이 된다.
    base_dir: Path = Path.cwd()

    def resolve(self, value: str) -> Path:
        """상대 경로를 base_dir 기준 절대 경로로 변환."""
        path = Path(value)
        return path if path.is_absolute() else self.base_dir / path

    @property
    def disclosures_dir(self) -> Path:
        return self.resolve(self.paths.disclosures)

    @property
    def corp_index_dir(self) -> Path:
        return self.resolve(self.paths.corp_index)

    def require_api_key(self) -> str:
        """인증키를 반환. 없으면 안내 메시지와 함께 예외."""
        if not self.api_key:
            raise MissingApiKeyError(
                "OpenDART 인증키가 없습니다.\n"
                "  1) 네이버에 '전자공시 api발급' 검색 → https://opendart.fss.or.kr\n"
                "  2) 인증키 신청/관리에서 이메일 등록 후 40자리 키 발급(무료)\n"
                "  3) config.yaml의 dart.api_key 에 붙여넣거나, 환경변수 "
                "DART_API_KEY 로 설정하세요."
            )
        return self.api_key

    @property
    def api_key(self) -> str:
        """환경변수 DART_API_KEY 가 있으면 우선, 없으면 config 값."""
        return os.environ.get("DART_API_KEY") or self.dart.api_key


class MissingApiKeyError(RuntimeError):
    """OpenDART 인증키가 설정되지 않았을 때."""


def load_config(config_path: str | Path = "config.yaml") -> AppConfig:
    """YAML 설정 파일을 로드. 환경변수 DART_API_KEY 가 인증키를 오버라이드한다.

    파일이 없으면 기본값으로 동작한다(인증키는 환경변수에서 읽음).
    """
    config_path = Path(config_path)
    data: dict = {}
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}

    config = AppConfig(**data)
    config.base_dir = config_path.resolve().parent if config_path.exists() else Path.cwd()
    return config
