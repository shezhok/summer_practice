from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Твои существующие базовые переменные
    DATABASE_URL: str = "sqlite+aiosqlite:///./calendar_bot.db"
    VK_GROUP_TOKEN: str = "placeholder_token"
    
    # Настройки Google OAuth2 (Добавленные для п. 2.1 ТЗ)
    GOOGLE_CLIENT_ID: str = "placeholder_client_id"
    GOOGLE_CLIENT_SECRET: str = "placeholder_client_secret"
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/calendar/callback"

    # НОВЫЙ СИНТАКСИС НАСТРОЕК ДЛЯ PYDANTIC V2 (Исправляет ошибку запуска)
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"  # Игнорирует лишние переменные в .env файле, если они есть
    )

settings = Settings()