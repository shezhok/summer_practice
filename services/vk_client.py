import asyncio
import random
import httpx
import logging
from typing import Optional

# Исправили name на встроенную переменную name
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

class VKClient:
    # Исправили: теперь это НАСТОЯЩИЙ конструктор с __ с двух сторон
    def __init__(self, token: str):
        self.token = token
        self.api_version = "5.131"  # Стабильная и проверенная версия API ВК
        self.base_url = "https://api.vk.com/method/"

    async def send_message(self, user_id: int, message: str, max_retries: int = 3) -> Optional[int]:
        """
        Отправляет сообщение пользователю в ВК с логикой повторных попыток.
        Возвращает message_id в случае успеха или None при ошибке.
        """
        url = f"{self.base_url}messages.send"
        params = {
            "user_id": user_id,
            "message": message,
            "random_id": random.randint(1, 2147483647),  
            "access_token": self.token,
            "v": self.api_version
        }

        async with httpx.AsyncClient() as client:
            for attempt in range(1, max_retries + 1):
                try:
                    # Отправляем через data=params, чтобы httpx закодировал форму правильно
                    response = await client.post(url, data=params)
                    result = response.json()

                    if "error" in result:
                        error_msg = result["error"]["error_msg"]
                        logger.error(f"VK API Error: {error_msg} (Attempt {attempt})")
                        raise Exception(error_msg)
                    
                    # ВК возвращает ID отправленного сообщения
                    return result.get("response")
                            
                except Exception as e:
                    if attempt == max_retries:
                        logger.error(f"Failed to send message to {user_id} after {max_retries} attempts. Error: {e}")
                        return None
                    
                    sleep_time = 2 ** attempt
                    logger.info(f"Retrying in {sleep_time} seconds due to error: {e}")
                    await asyncio.sleep(sleep_time)