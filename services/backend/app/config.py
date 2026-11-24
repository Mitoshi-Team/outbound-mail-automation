from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфигурация приложения (переопределяется переменными окружения)."""

    database_url: str = "postgresql+asyncpg://postgres:postgres@db:5432/outbound"
    test_db_csv: str = "/data/test-db.csv"
    synthetic_data_notice: str = "Все данные в системе вымышленные (сгенерированы для хакатона)"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
