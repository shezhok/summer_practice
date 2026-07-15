from datetime import datetime, timedelta
from typing import List
from models.models import Event

def group_events_by_window(events: List[Event], window_minutes: int = 120) -> List[List[Event]]:
    """
    Группирует список событий по временным окнам.
    Если следующее событие начинается в пределах window_minutes после НАЧАЛА ПЕРВОГО события группы,
    оно добавляется в эту же группу.
    """
    if not events:
        return []

    # Сортируем события по времени начала, чтобы идти последовательно
    sorted_events = sorted(events, key=lambda e: e.start_time)
    
    groups = []
    current_group = [sorted_events[0]]
    # Фиксируем время старта первого события в текущей группе
    group_start_time = sorted_events[0].start_time

    for event in sorted_events[1:]:
        # Если событие попадает в окно от старта группы, добавляем его
        if event.start_time <= group_start_time + timedelta(minutes=window_minutes):
            current_group.append(event)
        else:
            # Иначе закрываем старую группу и открываем новую
            groups.append(current_group)
            current_group = [event]
            group_start_time = event.start_time

    # Не забываем добавить последнюю группу
    groups.append(current_group)
    return groups

def format_grouped_message(event_group: List[Event]) -> str:
    """
    Формирует единый красивый текст сообщения для группы событий.
    """
    if not event_group:
        return ""
    
    if len(event_group) == 1:
        event = event_group[0]
        time_str = event.start_time.strftime("%H:%M")
        return f"Напоминание: сегодня в {time_str} у вас запланировано событие '{event.title}'."

    # Если событий несколько, строим сводный список
    message_lines = ["У вас запланировано несколько событий в ближайшее время:"]
    for event in event_group:
        time_str = event.start_time.strftime("%H:%M")
        message_lines.append(f"• {time_str} — {event.title}")
        
    return "\n".join(message_lines)