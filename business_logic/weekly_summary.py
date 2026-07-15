from datetime import datetime, timedelta
from typing import List
from models.models import Event, NotificationSetting

def generate_weekly_summary(events: List[Event], settings: NotificationSetting, start_week: datetime) -> str:
    """
    Генерирует аналитический текст отчета на ближайшие 7 дней.
    Считает события, ищет важные встречи и находит свободные дни.
    """
    end_week = start_week + timedelta(days=7)
    
    # Фильтруем события, которые попадают строго в текущие 7 дней
    weekly_events = [e for e in events if start_week <= e.start_time < end_week]
    total_count = len(weekly_events)
    
    # Выделяем приоритетные встречи по тегам
    tags = [tag.strip().lower() for tag in settings.exceptions_tags.split(",") if tag.strip()]
    priority_events = []
    
    # Считаем, какие дни заняты
    busy_dates = set()
    
    for event in weekly_events:
        busy_dates.add(event.start_time.date())
        # Проверяем на приоритет
        for tag in tags:
            if tag in event.title.lower():
                priority_events.append(event)
                break

    # Ищем абсолютно свободные дни в течение недели
    free_days = []
    for d in range(7):
        current_day = (start_week + timedelta(days=d)).date()
        if current_day not in busy_dates:
            # Форматируем красивую дату (например, "Пн 15.05")
            free_days.append(current_day.strftime("%d.%m"))

    # Собираем красивый итоговый текст
    lines = [
        f"📊 Ваш аналитический план на ближайшие 7 дней:",
        f"Всего запланировано событий: {total_count}"
    ]
    
    if priority_events:
        lines.append("\n⭐ Важные встречи, которые нельзя пропустить:")
        for pe in priority_events:
            lines.append(f"• {pe.start_time.strftime('%d.%m в %H:%M')} — {pe.title}")
            
    if free_days:
        lines.append(f"\n🌴 Абсолютно свободные дни, нет ни одного события: {', '.join(free_days)}")
    else:
        lines.append("\n📅 У вас очень плотный график, полностью свободных дней нет!")
        
    return "\n".join(lines)