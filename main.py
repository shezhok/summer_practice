from fastapi import FastAPI, HTTPException, Depends
from contextlib import asynccontextmanager
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi.responses import PlainTextResponse
from datetime import datetime, timedelta

from config import settings
from models.database import init_db, AsyncSessionLocal
from models.models import User, NotificationSetting, NotificationHistory
from schemas import NotificationSettingsUpdate, UserCreate
from business_logic.snooze import parse_snooze_command
from services.vk_client import VKClient
from services.calendar_service import GoogleCalendarService


# Инициализируем клиент ВКонтакте
vk_client = VKClient(token=settings.VK_GROUP_TOKEN)

# Инициализируем асинхронный планировщик задач
scheduler = AsyncIOScheduler()

async def monitor_calendars_task():
    """Фоновая задача: мониторинг календарей с поддержкой тишины, конфликтов и ГРУППИРОВКИ окон."""
    print("\n⏰ [Фоновая задача] Начинаем сканирование календарей...")
    now = datetime.utcnow()
    check_time = now - timedelta(seconds=5)
    
    # Список приоритетных ключевых слов по ТЗ
    PRIORITY_KEYWORDS = ["врач", "срочно", "семья", "дедлайн", "практика", "экзамен"]
    
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User))
        users = result.scalars().all()
        
            # (Начало функции monitor_calendars_task остается прежним...)
        for user in users:
            print(f"[Фоновое сканирование] Юзер {user.vk_user_id} | В БД snooze_until = {user.snooze_until}")
            
            # 1. Проверка режима тишины откладывания (Snooze)
            if user.snooze_until and user.snooze_until > check_time:
                remaining = user.snooze_until - datetime.utcnow()
                time_str = f"{remaining.seconds // 60} мин" if remaining.seconds >= 60 else f"{remaining.seconds} sek"
                print(f"   ➔ [ПРОПУСК] Пользователь в режиме тишины (Snooze). Осталось: {time_str}. Молчим.")
                continue  
                
            if user.snooze_until and user.snooze_until <= check_time:
                print(f"   ➔ [БД] Время snooze истекло. Обнуляем его.")
                user.snooze_until = None
                await db.commit()
            
            # --- ИСПРАВЛЕНО: Берем токен из новой таблицы CalendarIntegration по ТЗ ---
            # Для поддержки связей используем SQLAlchemy 2.0 select
            from models.models import CalendarIntegration
            integration_result = await db.execute(
                select(CalendarIntegration).where(CalendarIntegration.user_id == user.id, CalendarIntegration.status == "active")
            )
            integration = integration_result.scalar_one_or_none()
            
            if not integration:
                print(f"   ➔ [ПРОПУСК] Юзер {user.vk_user_id} еще не привязал свой Календарь.")
                continue
                
            # Вызываем наш новый гибридный сервис
            events = await GoogleCalendarService.get_upcoming_events(integration.access_token)
            
            # (Далее весь твой код детекции конфликтов, группировки пакетов и отправки в ВК идет без изменений...)
            
            # ------ РЕАЛИЗАЦИЯ ПУНКТА 2.2.5 (ОБНАРУЖЕНИЕ КОНФЛИКТОВ) ------
            conflicts = []
            for i in range(len(events)):
                for j in range(i + 1, len(events)):
                    a, b = events[i], events[j]
                    if a["start"] < b["end"] and b["start"] < a["end"]:
                        conflicts.append((a, b))
            
            if conflicts:
                print(f"   ⚠️ [КОНФЛИКТ] Найдено пересечение событий!")
                for a, b in conflicts:
                    conflict_pair_id = f"conflict_{a['id']}_{b['id']}"
                    hist_check = await db.execute(
                        select(NotificationHistory).where(
                            NotificationHistory.user_id == user.id,
                            NotificationHistory.user_response == conflict_pair_id
                        )
                    )
                    if not hist_check.scalar_one_or_none():
                        conflict_msg = (
                            f"⚠️ ВНИМАНИЕ! ОБНАРУЖЕН КОНФЛИКТ В РАСПИСАНИИ!\n"
                            f"Следующие события пересекаются по времени:\n"
                            f"1️⃣ {a['title']} (с {a['start'].strftime('%H:%M')} до {a['end'].strftime('%H:%M')})\n"
                            f"2️⃣ {b['title']} (с {b['start'].strftime('%H:%M')} до {b['end'].strftime('%H:%M')})\n\n"
                            f"Пожалуйста, разберитесь с расписанием!"
                        )
                        print(f"   ➔ Отправляем предупреждение о конфликте в ВК...")
                        await vk_client.send_message(user_id=user.vk_user_id, message=conflict_msg)
                        
                        new_hist = NotificationHistory(
                            user_id=user.id, status="sent",
                            user_response=conflict_pair_id, sent_at=datetime.utcnow()
                        )
                        db.add(new_hist)
                        await db.commit()
            # ----------------------------------------------------------------------------
            
            # Список для сбора событий, которые РЕАЛЬНО нужно отправить в этой итерации
            events_to_send = []
            
            # 3. Фильтрация и отбор событий
            for event in events:
                event_id_str = event["id"]
                event_title = event["title"]
                event_title_lower = event_title.lower()
                
                current_hour = datetime.utcnow().hour
                is_quiet_hours = current_hour >= 23 or current_hour < 8
                has_priority = any(word in event_title_lower for word in PRIORITY_KEYWORDS)
                
                # Проверка режима тишины
                if is_quiet_hours:
                    if not has_priority:
                        print(f"   ➔ [ПРОПУСК] Событие '{event_title}' отфильтровано режимом тишины.")
                        continue
                
                # Проверка по истории отправки
                history_check = await db.execute(
                    select(NotificationHistory).where(
                        NotificationHistory.user_id == user.id,
                        NotificationHistory.user_response == event_id_str
                    )
                )
                if history_check.scalar_one_or_none():
                    continue  # Уже отправляли, пропускаем
                
                # Если событие прошло все фильтры, добавляем его в список к отправке
                events_to_send.append(event)
                
            # ------ РЕАЛИЗАЦИЯ ПУНКТА 2.2.1 (ГРУППИРОВКА УВЕДОМЛЕНИЙ) ------
            if not events_to_send:
                continue
                
            if len(events_to_send) > 1:
                # Сценарий А: Событий несколько -> группируем в ОДНО сообщение
                print(f"   📦 [ГРУППИРОВКА] Найдено {len(events_to_send)} событий. Объединяем в пакет...")
                
                grouped_lines = []
                for idx, ev in enumerate(events_to_send, 1):
                    grouped_lines.append(f"{idx}️⃣ {ev['title']} — в {ev['start'].strftime('%H:%M')}")
                
                bulletin_text = (
                    f"📦 ПАКЕТ УВЕДОМЛЕНИЙ!\n"
                    f"У вас запланировано несколько событий на ближайшее время:\n\n"
                    + "\n".join(grouped_lines) +
                    f"\n\nВы можете отложить ВСЕ уведомления командой: 'отложи на 10 минут'."
                )
                
                print(f"   ➔ Отправляем СГРУППИРОВАННОЕ уведомление в ВК для {user.vk_user_id}...")
                await vk_client.send_message(user_id=user.vk_user_id, message=bulletin_text)
                
                # Записываем КАЖДОЕ из этих событий в историю, чтобы больше их не обрабатывать
                for ev in events_to_send:
                    new_history = NotificationHistory(
                        user_id=user.id, status="sent",
                        user_response=ev["id"], sent_at=datetime.utcnow()
                    )
                    db.add(new_history)
                await db.commit()
                print(f"   ➔ [БД] Факты отправки пакета сохранены в историю.")
                
            elif len(events_to_send) == 1:
                # Сценарий Б: Событие только одно -> отправляем как обычное одиночное
                ev = events_to_send[0]
                print(f"   🔔 Отправляем одиночное напоминание для '{ev['title']}'...")
                
                response_text = (
                    f"🔔 НАПОМИНАНИЕ О СОБЫТИИ!\n"
                    f"📌 Скоро: {ev['title']}\n"
                    f"⏰ Время начала: {ev['start'].strftime('%H:%M')}.\n\n"
                    f"Вы можете отложить это уведомление, написав: 'отложи на 5 минут'."
                )
                
                await vk_client.send_message(user_id=user.vk_user_id, message=response_text)
                
                new_history = NotificationHistory(
                    user_id=user.id, status="sent",
                    user_response=ev["id"], sent_at=datetime.utcnow()
                )
                db.add(new_history)
                await db.commit()
            # ----------------------------------------------------------------------------
                
    print("⏰ [Фоновая задача] Сканирование завершено.\n")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Код, который выполняется ОДИН РАЗ при запуске и остановке сервера."""
    await init_db()
    print("База данных успешно инициализирована!")

    scheduler.add_job(monitor_calendars_task, IntervalTrigger(seconds=60), id="calendar_monitor")
    scheduler.start()
    print("Планировщик фоновых задач запущен!")
    
    yield
    
    scheduler.shutdown()
    print("Планировщик фоновых задач остановлен.")

# Создаем приложение FastAPI
app = FastAPI(title="Сервис уведомлений календаря через VK", lifespan=lifespan)

# Вспомогательная функция для получения сессии БД
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session

# --- REST API ЭНДПОИНТЫ ---

@app.post("/users/register")
async def register_user(user_data: UserCreate, db: AsyncSession = Depends(get_db)):
    """Регистрация нового пользователя в системе и создание настроек по умолчанию"""
    result = await db.execute(select(User).where(User.vk_user_id == user_data.vk_user_id))
    existing_user = result.scalar_one_or_none()
    if existing_user:
        raise HTTPException(status_code=400, detail="Пользователь с таким VK ID уже зарегистрирован")
    
    new_user = User(vk_user_id=user_data.vk_user_id, timezone=user_data.timezone)
    db.add(new_user)
    await db.flush()
    
    default_settings = NotificationSetting(user_id=new_user.id)
    db.add(default_settings)
    
    await db.commit()
    return {"status": "success", "message": f"Пользователь {user_data.vk_user_id} успешно добавлен"}

from services.calendar_service import GoogleCalendarService
from models.models import CalendarIntegration

@app.get("/calendar/auth/{vk_user_id}")
async def calendar_auth(vk_user_id: int, db: AsyncSession = Depends(get_db)):
    """
    Эндпоинт инициализации авторизации (п. 2.1 ТЗ).
    Генерирует ссылку, по которой пользователь должен перейти для привязки Google Календаря.
    """
    result = await db.execute(select(User).where(User.vk_user_id == vk_user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не зарегистрирован в системе. Сначала выполните /users/register")
        
    auth_url = await GoogleCalendarService.get_auth_url(
        client_id=settings.GOOGLE_CLIENT_ID,
        redirect_uri=settings.GOOGLE_REDIRECT_URI,
        user_id=user.id
    )
    return {"status": "success", "auth_url": auth_url}


@app.get("/calendar/callback")
async def calendar_callback(code: str, state: str, db: AsyncSession = Depends(get_db)):
    """
    Эндпоинт обработки ответа от Google OAuth2 (п. 2.1 и 3.2 ТЗ).
    Принимает временный код, обменивает его на токены и сохраняет в БД.
    """
    user_id = int(state)  # Из state извлекаем внутренний ID пользователя
    
    try:
        # Обмениваем код на токены доступа (в нашем режиме — сгенерирует mock_access_token_xyz)
        token_data = await GoogleCalendarService.exchange_code_for_tokens(
            client_id=settings.GOOGLE_CLIENT_ID,
            client_secret=settings.GOOGLE_CLIENT_SECRET,
            redirect_uri=settings.GOOGLE_REDIRECT_URI,
            code=code
        )
        
        expires_in = token_data.get("expires_in", 3600)
        expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
        
        # Проверяем, существует ли уже интеграция для этого юзера
        result = await db.execute(select(CalendarIntegration).where(CalendarIntegration.user_id == user_id))
        integration = result.scalar_one_or_none()
        
        if integration:
            integration.access_token = token_data["access_token"]
            if "refresh_token" in token_data:
                integration.refresh_token = token_data["refresh_token"]
            integration.expires_at = expires_at
            integration.status = "active"
        else:
            integration = CalendarIntegration(
                user_id=user_id,
                access_token=token_data["access_token"],
                refresh_token=token_data.get("refresh_token"),
                expires_at=expires_at,
                status="active"
            )
            db.add(integration)
            
        await db.commit()
        return PlainTextResponse("Интеграция с Google Календарем успешно выполнена! Теперь бот видит ваше расписание. Вы можете закрыть эту вкладку.")
        
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=400, detail=f"Ошибка OAuth авторизации: {str(e)}")

@app.put("/settings/{vk_user_id}")
async def update_settings(vk_user_id: int, update_data: NotificationSettingsUpdate, db: AsyncSession = Depends(get_db)):
    """REST API: Изменение настроек уведомлений конкретного пользователя"""
    result = await db.execute(select(User).where(User.vk_user_id == vk_user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    result_settings = await db.execute(select(NotificationSetting).where(NotificationSetting.user_id == user.id))
    user_settings = result_settings.scalar_one_or_none()
    
    update_dict = update_data.model_dump(exclude_unset=True)
    for key, value in update_dict.items():
        setattr(user_settings, key, value)
        
    await db.commit()
    return {"status": "success", "message": "Настройки успешно обновлены"}

def generate_weekly_summary(events: list) -> str:
    """
    Генерация аналитической сводки за неделю (п. 2.2.3 ТЗ).
    Красиво форматирует реальные события, полученные из календаря.
    """
    total_events = len(events)
    
    if total_events == 0:
        return (
            "📊 ЕЖЕНЕДЕЛЬНАЯ АНАЛИТИЧЕСКАЯ СВОДКА\n"
            "📅 План на ближайшие 7 дней:\n\n"
            "🔹 Всего запланировано событий: 0\n"
            "🔹 Приоритетные встречи: ❌ Нет\n\n"
            "🟢 Свободные временные окна для отдыха/задач:\n"
            "Вся неделя полностью свободна! Прекрасное время для отдыха."
        )
        
    # Формируем текстовый список событий
    events_text = ""
    priority_meetings = []
    
    for idx, ev in enumerate(events, 1):
        # --- ДОБАВЛЯЕМ ФИЛЬТР: если событие уже завершилось/прошло, пропускаем его ---
        if ev["end"] < datetime.utcnow():
            continue
            
        start_time = ev["start"].strftime("%d.%m в %H:%M")
        events_text += f"{idx}️⃣ {ev['title']} — {start_time}\n"
        
        # Логика определения приоритетных встреч (например, содержащие важные слова)
        title_lower = ev["title"].lower()
        if any(word in title_lower for word in ["врач", "экзамен", "важно", "созвон", "работа", "практика"]):
            priority_meetings.append(f"🔥 {ev['title']}")

    priority_str = ", ".join(priority_meetings) if priority_meetings else "❌ Нет критически важных"

    summary = (
        f"📊 ЕЖЕНЕДЕЛЬНАЯ АНАЛИТИЧЕСКАЯ СВОДКА\n"
        f"📅 План на ближайшие 7 дней:\n\n"
        f"🔹 Всего запланировано событий: {total_events}\n"
        f"📋 Список ваших дел:\n{events_text}\n"
        f"🔹 Приоритетные встречи: {priority_str}\n\n"
        f"🟢 Свободные временные окна для отдыха/задач:\n"
        f"\n\n"
        f"Данные актуальны на текущий момент."
    )
    return summary




@app.post("/vk-webhook")
async def vk_webhook(data: dict, db: AsyncSession = Depends(get_db)):
    """Эндпоинт для Callback API ВКонтакте с поддержкой Яндекс.Календаря (CalDAV)."""
    
    # 1. Проверяем тип запроса на подтверждение сервера
    if data.get("type") == "confirmation":
        return PlainTextResponse("3d7cf94e")
        
    if data.get("type") == "message_new":
        msg_obj = data["object"]["message"]
        vk_user_id = msg_obj["from_id"]
        
        # Принудительно очищаем текст и переводим в нижний регистр
        text = msg_obj["text"].lower().strip()
        
        # Лог на входящее сообщение
        print(f"\n[ВК Входящее] От пользователя {vk_user_id} пришел текст: '{text}'")
        
        # --- ЛОГИКА СВОДКИ И АНАЛИТИКИ ---
        if text in ["сводка", "план", "аналитика"]:
            print(f"[Сводка] Пользователь запросил аналитический отчет.")
            
            # Ищем интеграцию пользователя в БД, чтобы взять его токен Яндекса
            result_user = await db.execute(select(User).where(User.vk_user_id == vk_user_id))
            user = result_user.scalar_one_or_none()
            
            if user:
                from models.models import CalendarIntegration
                result_int = await db.execute(
                    select(CalendarIntegration).where(CalendarIntegration.user_id == user.id, CalendarIntegration.status == "active")
                )
                integration = result_int.scalar_one_or_none()
                
                if integration:
                    current_events = await GoogleCalendarService.get_upcoming_events(integration.access_token)
                else:
                    current_events = []
            else:
                current_events = []
                
            # Генерируем текст отчета и отправляем
            report = generate_weekly_summary(current_events)
            await vk_client.send_message(user_id=vk_user_id, message=report)
            return PlainTextResponse("ok")
        
        # --- НОВАЯ ИСПРАВЛЕННАЯ ЛОГИКА ДЛЯ ЯНДЕКС.КАЛЕНДАРЯ ---
        if text.startswith("подключить"):
            parts = msg_obj["text"].split() # Берем оригинальный текст (с сохранением регистра пароля!)
            
            # Проверяем пользователя в базе, если нет — регистрируем
            result = await db.execute(select(User).where(User.vk_user_id == vk_user_id))
            user = result.scalar_one_or_none()
            if not user:
                user = User(vk_user_id=vk_user_id)
                db.add(user)
                await db.flush()
                
                default_settings = NotificationSetting(user_id=user.id)
                db.add(default_settings)
                await db.commit()
            
            # Если пользователь написал просто "подключить", отправляем ему инструкцию
            if len(parts) < 3:
                instructions = (
                    f"🍏 ИНТЕГРАЦИЯ С ЯНДЕКС.КАЛЕНДАРЕМ\n\n"
                    f"Чтобы бот присылал уведомления, пришлите ваш логин и пароль приложения.\n\n"
                    f"Как получить пароль за 1 минуту:\n"
                    f"1. Зайдите в Яндекс ID ➔ Безопасность ➔ Пароли приложений.\n"
                    f"2. Создайте пароль с типом 'Календарь'.\n\n"
                    f"ВВЕДИТЕ КОМАНДУ В ФОРМАТЕ:\n"
                    f"подключить ваш_логин@yandex.ru ваш_пароль_приложения"
                )
                await vk_client.send_message(user_id=vk_user_id, message=instructions)
                return PlainTextResponse("ok")
                
            # Если пользователь передал логин и пароль
            email = parts[1].lower()
            app_password = parts[2]
            
            username = email.split("@")[0]
            access_token_str = f"{username}:{app_password}"
            
            from models.models import CalendarIntegration
            result_int = await db.execute(select(CalendarIntegration).where(CalendarIntegration.user_id == user.id))
            integration = result_int.scalar_one_or_none()
            expires_at = datetime.utcnow() + timedelta(days=365) # Пароль приложения условно бессрочный
            
            if integration:
                integration.access_token = access_token_str
                integration.status = "active"
                integration.expires_at = expires_at
                integration.provider = "yandex"
            else:
                integration = CalendarIntegration(
                    user_id=user.id,
                    provider="yandex",
                    access_token=access_token_str,
                    expires_at=expires_at,
                    status="active"
                )
                db.add(integration)
                
            await db.commit()
            
            success_msg = "✅ Яндекс.Календарь успешно подключен! Бот уже начал сканирование ваших живых событий."
            await vk_client.send_message(user_id=vk_user_id, message=success_msg)
            return PlainTextResponse("ok")

        # --- ЛОГИКА КОМАНД ОТКЛАДЫВАНИЯ (SNOOZE) ---
        cmd_type, cmd_value = parse_snooze_command(text)
        print(f"[Парсер команды] Результат: тип={cmd_type}, значение={cmd_value}")
        
        if cmd_type:
            result = await db.execute(select(User).where(User.vk_user_id == vk_user_id))
            user = result.scalar_one_or_none()
            
            if not user:
                print(f"[БД] Пользователь {vk_user_id} не найден. Регистрируем...")
                user = User(vk_user_id=vk_user_id)
                db.add(user)
                await db.commit()
                await db.refresh(user)
            
            if cmd_type == "cancel":
                user.snooze_until = None
                response_text = "Напоминание успешно отменено. Уведомления снова включены!"
            else:
                if cmd_type == "minutes":
                    snooze_time = datetime.utcnow() + timedelta(minutes=cmd_value)
                    unit = "минут"
                else:
                    snooze_time = datetime.utcnow() + timedelta(hours=cmd_value)
                    unit = "часов"
                
                user.snooze_until = snooze_time
                response_text = f"Напоминание успешно отложено на {cmd_value} {unit}."
                print(f"[БД] Для юзера {vk_user_id} установлено snooze_until = {snooze_time}")
            
            await db.commit()
            
            print(f"[ВК Отправка] Пытаемся отправить текст: '{response_text}'")
            await vk_client.send_message(user_id=vk_user_id, message=response_text)
            
            return PlainTextResponse("ok")
        else:
            print(f"[Помощь] Текст '{text}' не подошел под команды. Выводим интерактивную справку.")
            help_message = (
                "🤖 ДОБРО ПОЖАЛОВАТЬ В СЕРВИС УВЕДОМЛЕНИЙ!\n"
                "Я помогаю вам не проспать важные дела и гибко управлять расписанием прямо из ВК.\n\n"
                "📋 ВОТ ЧТО Я УМЕЮ И ЗАЧЕМ ЭТО НУЖНО:\n\n"
                "1️⃣ Команда: подключить [логин] [пароль]\n"
                "❓ Зачем это: Связывает бота с вашим реальным Яндекс.Календарем. Бот начнет каждую минуту проверять ваши события в фоне, присылать напоминания и предупреждать о накладках.\n\n"
                "2️⃣ Команда: сводка (или 'план', 'аналитика')\n"
                "❓ Зачем это: Выдает полный аналитический отчет на 7 дней вперед. Вы увидите общее число задач, список дел, критически важные встречи и свободные дни для отдыха.\n\n"
                "3️⃣ Команда: отложи на Х минут / часов (например: 'отложи на 15 минут', 'отложи на 2 часа')\n"
                "❓ Зачем это: Если вам пришло уведомление о событии, но вы заняты — вы можете временно усыпить бота. Он пересчитает время и не будет вас тревожить указанный срок.\n\n"
                "4️⃣ Команда: отмена (или 'включи уведомления')\n"
                "❓ Зачем это: Мгновенно выключает режим сна (snooze) и возвращает бота к стандартному расписанию.\n\n"
                "💡 Просто введите одну из команд ( например: сводка ), чтобы проверить её в действии!"
                )
        
        await vk_client.send_message(user_id=vk_user_id, message=help_message)
        return PlainTextResponse("ok")

    return PlainTextResponse("ok")