from datetime import datetime
from typing import Optional, List
from sqlalchemy import String, Integer, DateTime, ForeignKey, Text, Boolean
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.ext.asyncio import AsyncAttrs

# Базовый класс для поддержки асинхронности и декларативного стиля SQLAlchemy 2.0
class Base(AsyncAttrs, DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vk_user_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(String(50), default="Europe/Moscow")
    
    # Поле откладывания уведомлений (Snooze по п. 2.2.4 ТЗ)
    snooze_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)
    
    # Отношения (Связи между таблицами)
    calendar_integration: Mapped[Optional["CalendarIntegration"]] = relationship(
        "CalendarIntegration", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    notification_settings: Mapped["NotificationSetting"] = relationship(
        "NotificationSetting", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    events: Mapped[List["Event"]] = relationship(
        "Event", back_populates="user", cascade="all, delete-orphan"
    )
    notifications: Mapped[List["NotificationHistory"]] = relationship(
        "NotificationHistory", back_populates="user", cascade="all, delete-orphan"
    )


class CalendarIntegration(Base):
   __tablename__ = "calendar_integrations"
   id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
   user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
   
   provider: Mapped[str] = mapped_column(String(50), default="google")
   access_token: Mapped[str] = mapped_column(Text, nullable=False)
   refresh_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True) # Для автоматического обновления сессии
   expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)    # Время истечения access_token
   status: Mapped[str] = mapped_column(String(50), default="active")         # Статус подключения
   updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
   
   user: Mapped["User"] = relationship("User", back_populates="calendar_integration")


class NotificationSetting(Base):
    __tablename__ = "notification_setting"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    
    # Базовые интервалы напоминаний по ТЗ (например: пушить за 60, 15 и 5 минут до события)
    intervals: Mapped[str] = mapped_column(String(100), default="60,15,5")
    
    # Параметры режима тишины (п. 2.2.2 ТЗ)
    quiet_mode_start: Mapped[str] = mapped_column(String(5), default="23:00")
    quiet_mode_end: Mapped[str] = mapped_column(String(5), default="08:00")
    exceptions_tags: Mapped[str] = mapped_column(String(255), default="врач,срочно,семья,дедлайн,практика")
    
    # Окно группировки пакетов (п. 2.2.1 ТЗ)
    grouping_window_minutes: Mapped[int] = mapped_column(Integer, default=120)

    user: Mapped["User"] = relationship("User", back_populates="notification_settings")


class Event(Base):
    __tablename__= "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ext_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False) # ID события внутри Google Calendar
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="scheduled") # scheduled, сancelled, modified

    user: Mapped["User"] = relationship("User", back_populates="events")
    notifications: Mapped[List["NotificationHistory"]] = relationship("NotificationHistory", back_populates="event")


class NotificationHistory(Base):
    __tablename__ ="notification_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[Optional[int]] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"), nullable=True)
    
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(50), default="sent") # sent, failed
    user_response: Mapped[Optional[str]] = mapped_column(String(255), nullable=True) # Ответ/команда (Snooze/Пакет)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)        # Описание ошибки, если пуш упал

    user: Mapped["User"] = relationship("User", back_populates="notifications")
    event: Mapped[Optional["Event"]] = relationship("Event", back_populates="notifications")


class ErrorLog(Base):
    __tablename__= "error_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)    # HTTP статус-код или код ошибки
    message: Mapped[str] = mapped_column(Text, nullable=False)                # Текст ошибки / Трейсбэк
    context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)        # Место сбоя (например: "Google API Sync")
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)