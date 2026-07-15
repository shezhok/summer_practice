import re
from typing import Optional, Tuple

def parse_snooze_command(text: str) -> Tuple[Optional[str], Optional[int]]:
    """
    Анализирует текст сообщения от пользователя.
    Возвращает кортеж: (тип_команды, количество_минут_или_часов)
    
    Примеры:
    "+10" или "отложи на 10 минут" -> ("minutes", 10)
    "+1ч" или "отложи на 2 часа" -> ("hours", 2)
    "отмена" -> ("cancel", None)
    """
    clean_text = text.strip().lower()

    # 1. Проверяем команду отмены
    if clean_text == "отмена":
        return "cancel", None

    # 2. Проверяем старый формат минут: "+10"
    minutes_match = re.fullmatch(r"\+(\d+)", clean_text)
    if minutes_match:
        return "minutes", int(minutes_match.group(1))

    # 3. Проверяем старый формат часов: "+1ч" или "+1ч."
    hours_match = re.fullmatch(r"\+(\d+)ч\.?", clean_text)
    if hours_match:
        return "hours", int(hours_match.group(1))

    # 4. НОВЫЙ ФОРМАТ: "отложи на X минут/минуты/минутку"
    # Ищет фразу "отложи на", затем цифры, затем слово, начинающееся на "мин"
    text_minutes_match = re.search(r"отложи\s+на\s+(\d+)\s+мин", clean_text)
    if text_minutes_match:
        return "minutes", int(text_minutes_match.group(1))

    # 5. НОВЫЙ ФОРМАТ: "отложи на X час/часа/часов"
    # Ищет фразу "отложи на", затем цифры, затем слово, начинающееся на "час" или "ч"
    text_hours_match = re.search(r"отложи\s+на\s+(\d+)\s+(час|ч)", clean_text)
    if text_hours_match:
        return "hours", int(text_hours_match.group(1))

    # Если текст не подошел ни под одно правило
    return None, None