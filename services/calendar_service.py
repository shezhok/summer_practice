import caldav
from datetime import datetime, timedelta
import asyncio

class GoogleCalendarService:
    # Оставляем имя класса прежним, чтобы не ломать импорты в main.py, 
    # но внутри теперь работает Яндекс.Календарь!
    
    @staticmethod
    async def get_upcoming_events(access_token: str) -> list:
        """
        Реальный запрос живых событий из Яндекс.Календаря по протоколу CalDAV.
        В качестве access_token мы передаем строку формата 'логин:пароль_приложения'
        """
        try:
            if ":" not in access_token:
                print("❌ [Яндекс] Неверный формат токена. Ожидается 'логин:пароль'")
                return []
                
            username, app_password = access_token.split(":", 1)
            
            # URL CalDAV-сервера Яндекса
            caldav_url = "https://caldav.yandex.ru"
            
            # Так как библиотека caldav синхронная, запускаем её в асинхронном потоке,
            # чтобы сервер FastAPI не зависал во время сетевого запроса
            def fetch_sync():
                client = caldav.DAVClient(url=caldav_url, username=username, password=app_password)
                principal = client.principal()
                calendars = principal.calendars()

                if not calendars:
                    print("⚠️ [Яндекс] У пользователя нет доступных календарей.")
                    return []
                    
                # Ищем календарь, который доступен для записи/чтения (обычно он первый)
                main_calendar = calendars[0]
                
                if not calendars:
                    return []
                    
                # Берем основной календарь пользователя
                main_calendar = calendars[0]
                
                # Задаем временное окно на уровне ДНЕЙ (так Яндекс гарантированно отдаст всё)
                # Берем со вчерашнего дня (на всякий случай), до +7 дней вперед
                start_time = (datetime.utcnow() - timedelta(days=1)).date()
                end_time = (datetime.utcnow() + timedelta(days=7)).date()
                
                print(f"[Яндекс] Отправляем запрос на события с {start_time} по {end_time}...")
                
                # Ищем события
                results = main_calendar.date_search(start=start_time, end=end_time)
                
                events_list = []
                for event in results:
                    # Парсим данные vCard/iCalendar
                    ical_data = event.vobject_instance.vevent
                    
                    # Извлекаем даты (обязательно переводим в datetime без временных зон)
                    start_dt = ical_data.dtstart.value
                    end_dt = ical_data.dtend.value
                    
                    if isinstance(start_dt, datetime):
                        start_dt = start_dt.replace(tzinfo=None)
                    else:  # Если это событие на весь день (просто дата)
                        start_dt = datetime.combine(start_dt, datetime.min.time())
                        
                    if isinstance(end_dt, datetime):
                        end_dt = end_dt.replace(tzinfo=None)
                    else:
                        end_dt = datetime.combine(end_dt, datetime.min.time())
                        
                    events_list.append({
                        "id": getattr(ical_data, 'uid', {}).value or str(start_dt),
                        "title": getattr(ical_data, 'summary', {}).value or "Без названия",
                        "start": start_dt,
                        "end": end_dt
                    })
                return events_list

            # Запуск синхронной функции в асинхронном пуле
            loop = asyncio.get_event_loop()
            events = await loop.run_in_executor(None, fetch_sync)
            
            # Сортируем события по времени начала
            events.sort(key=lambda x: x["start"])
            print(f"🍏 [Яндекс] Успешно получено {len(events)} живых событий с сервера Яндекс.Календаря.")
            return events
            
        except Exception as e:
            print(f"❌ Ошибка запроса к Яндекс Календарю: {str(e)}")
            return []