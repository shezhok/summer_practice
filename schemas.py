from pydantic import BaseModel, Field
from typing import Optional

class NotificationSettingsUpdate(BaseModel):
    """Схема для валидации запроса на изменение настроек пользователя"""
    intervals: Optional[str] = Field(None, json_schema_extra={"example": "60,15,5"}, description="Интервалы напоминаний в минутах")
    quiet_mode_start: Optional[str] = Field(None, json_schema_extra={"example": "23:00"}, description="Начало режима тишины")
    quiet_mode_end: Optional[str] = Field(None, json_schema_extra={"example": "08:00"}, description="Конец режима тишины")
    exceptions_tags: Optional[str] = Field(None, json_schema_extra={"example": "врач,срочно"}, description="Теги-исключения")
    grouping_window_minutes: Optional[int] = Field(None, json_schema_extra={"example": 120}, description="Окно группировки")

class UserCreate(BaseModel):
    """Схема для регистрации нового пользователя"""
    vk_user_id: int
    timezone: str = "UTC"