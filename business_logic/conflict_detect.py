from datetime import datetime, timedelta
from typing import List, Tuple
from models.models import Event

def find_overlapping_events(events: List[Event]) -> List[Tuple[Event, Event]]:
    """
    Ищет все пары пересекающихся по времени событий.
    Возвращает список кортежей с конфликтующими событиями.
    """
    conflicts = []
    # Сортируем встречи по времени начала
    sorted_events = sorted(events, key=lambda e: e.start_time)
    
    # Сравниваем каждое событие с каждым последующим
    for i in range(len(sorted_events)):
        for j in range(i + 1, len(sorted_events)):
            event1 = sorted_events[i]
            event2 = sorted_events[j]
            
            # Условие пересечения: начало одного события наступает ДО конца другого
            if event1.start_time < event2.end_time and event2.start_time < event1.end_time:
                conflicts.append((event1, event2))
                
    return conflicts

def format_conflict_message(event1: Event, event2: Event) -> str:
    """
    Формирует понятное предупреждение о конфликте для отправки в ВК.
    """
    time1 = f"{event1.start_time.strftime('%H:%M')} - {event1.end_time.strftime('%H:%M')}"
    time2 = f"{event2.start_time.strftime('%H:%M')} - {event2.end_time.strftime('%H:%M')}"
    
    return (
        f"⚠ Внимание! Обнаружен конфликт в расписании:\n"
        f"1. '{event1.title}' ({time1})\n"
        f"2. '{event2.title}' ({time2})\n"
        f"Пожалуйста, скорректируйте время в календаре."
    )