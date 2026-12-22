"""Settings, read from environment variables and `.env`."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_dir: Path = Path("data")

    gemini_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")

    flash_model: str = "gemini-3.8-flash"
    lite_model: str = "gemini-3.5-flash-lite"
    groq_model: str = "openai/gpt-oss-120b"

    flash_daily: int = 20
    lite_daily: int = 500
    groq_daily: int = 100
