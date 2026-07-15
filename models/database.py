import sys
import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from models.models import Base

# Подсказываем Python, что искать файлы настроек нужно в том числе в корневой папке
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings

engine = create_async_engine(settings.DATABASE_URL, echo=True)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)