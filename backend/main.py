"""
Telegram-бот и WebApp API "Староста" для студенческой группы С(ПГС)-б-о 261 АСиА
Единый модуль запуска FastAPI + Aiogram 3
"""

import os
import hmac
import hashlib
import json
import io
import uuid
import asyncio
import logging
from pathlib import Path
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from urllib.parse import parse_qsl
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# Загружаем .env из корня проекта или из backend
BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
ENV_PATH = ROOT_DIR / ".env"
if not ENV_PATH.exists():
    ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "12345").strip()
GROUP_NAME = os.getenv("GROUP_NAME", "С(ПГС)-б-о 261 АСиА").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com").strip()
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = BASE_DIR / "starosta.db"

# Поддержка и локального SQLite, и облачного PostgreSQL (Supabase/Render)
RAW_DB_URL = os.getenv("DATABASE_URL", "").strip()
if RAW_DB_URL:
    if RAW_DB_URL.startswith("postgres://"):
        DATABASE_URL = RAW_DB_URL.replace("postgres://", "postgresql+asyncpg://", 1)
    elif RAW_DB_URL.startswith("postgresql://") and "+asyncpg" not in RAW_DB_URL:
        DATABASE_URL = RAW_DB_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
    else:
        DATABASE_URL = RAW_DB_URL
else:
    DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

# Логирование
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("starosta")

# SQLAlchemy
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy import (
    Column, Integer, BigInteger, String, Text, Boolean,
    DateTime, ForeignKey, UniqueConstraint, select, func, delete, text
)

# FastAPI & Starlette
from fastapi import (
    FastAPI, Depends, HTTPException, Query, UploadFile,
    File, Form, Header, status, BackgroundTasks
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse, HTMLResponse
from pydantic import BaseModel

# Aiogram 3
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from aiogram.client.session.aiohttp import AiohttpSession

# OpenPyXL
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ==========================================
# 1. МОДЕЛИ БАЗЫ ДАННЫХ
# ==========================================
Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    username = Column(String(255), nullable=True)
    role = Column(String(50), default="student", nullable=False)  # "admin" | "student"
    notify_enabled = Column(Boolean, default=True, nullable=False)
    profile_completed = Column(Boolean, default=False, nullable=False)

    attendances = relationship("Attendance", back_populates="user", cascade="all, delete-orphan")
    materials = relationship("Material", back_populates="author")


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False, unique=True)

    schedules = relationship("Schedule", back_populates="subject", cascade="all, delete-orphan")
    materials = relationship("Material", back_populates="subject", cascade="all, delete-orphan")


class Schedule(Base):
    __tablename__ = "schedule"

    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    date = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    time_start = Column(String(10), nullable=False)        # HH:MM
    time_end = Column(String(10), nullable=False)          # HH:MM
    room = Column(String(255), nullable=False, default="")
    homework_text = Column(Text, nullable=True)

    subject = relationship("Subject", back_populates="schedules")
    attendances = relationship("Attendance", back_populates="schedule", cascade="all, delete-orphan")
    materials = relationship("Material", back_populates="schedule")


class Attendance(Base):
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    schedule_id = Column(Integer, ForeignKey("schedule.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(20), default="unknown", nullable=False)  # present, late, absent, excused, unknown

    __table_args__ = (
        UniqueConstraint("schedule_id", "user_id", name="uq_schedule_user_attendance"),
    )

    schedule = relationship("Schedule", back_populates="attendances")
    user = relationship("User", back_populates="attendances")


class Material(Base):
    __tablename__ = "materials"

    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    schedule_id = Column(Integer, ForeignKey("schedule.id", ondelete="SET NULL"), nullable=True)
    category = Column(String(50), nullable=False)
    title = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    subject = relationship("Subject", back_populates="materials")
    schedule = relationship("Schedule", back_populates="materials")
    author = relationship("User", back_populates="materials")


engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db():
    async with async_session() as session:
        yield session


# ==========================================
# 2. ВАЛИДАЦИЯ INIT_DATA И АВТОРИЗАЦИЯ
# ==========================================
def validate_telegram_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None

        data_check_list = [f"{k}={v}" for k, v in sorted(parsed.items())]
        data_check_string = "\n".join(data_check_list)

        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return None

        user_raw = parsed.get("user")
        if user_raw:
            return json.loads(user_raw)
        return parsed
    except Exception as e:
        logger.warning(f"Ошибка проверки initData: {e}")
        return None


async def get_current_user(
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    x_dev_telegram_id: Optional[int] = Header(None, alias="X-Dev-Telegram-Id"),
    db: AsyncSession = Depends(get_db)
) -> Optional[User]:
    telegram_id = None
    first_name = ""
    last_name = ""
    username = None

    if x_telegram_init_data:
        user_info = validate_telegram_init_data(x_telegram_init_data, BOT_TOKEN)
        if user_info and "id" in user_info:
            telegram_id = user_info["id"]
            first_name = user_info.get("first_name", "")
            last_name = user_info.get("last_name", "")
            username = user_info.get("username")
    elif x_dev_telegram_id:
        telegram_id = x_dev_telegram_id
        first_name = "Студент"
        last_name = "Тест"
    else:
        telegram_id = 100000002
        first_name = "Алексей"
        last_name = "Петров"

    if not telegram_id:
        return None

    stmt = select(User).where(User.telegram_id == telegram_id)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    full_name = f"{first_name} {last_name}".strip() or f"User_{telegram_id}"

    if not user:
        user = User(
            telegram_id=telegram_id,
            full_name=full_name,
            username=username,
            role="student",
            notify_enabled=True
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    return user


async def require_user(user: Optional[User] = Depends(get_current_user)) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Необходима авторизация через Telegram WebApp"
        )
    return user


async def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступно только старосте / администратору"
        )
    return user


# ==========================================
# 3. AIOGRAM 3 BOT
# ==========================================
TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY", os.getenv("HTTPS_PROXY", "")).strip()


def create_bot() -> Optional[Bot]:
    if not BOT_TOKEN:
        return None
    if TELEGRAM_PROXY:
        try:
            session = AiohttpSession(proxy=TELEGRAM_PROXY)
            logger.info(f"Telegram-бот подключен через прокси: {TELEGRAM_PROXY}")
            return Bot(token=BOT_TOKEN, session=session)
        except Exception as e:
            logger.warning(f"Не удалось подключить прокси: {e}")
    return Bot(token=BOT_TOKEN)


bot = create_bot()
dp = Dispatcher()


@dp.message(CommandStart())
async def handle_start(message: types.Message):
    tg_user = message.from_user
    if not tg_user:
        return

    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == tg_user.id)
        res = await session.execute(stmt)
        user = res.scalar_one_or_none()

        display_name = tg_user.full_name or f"Студент {tg_user.id}"

        if not user:
            user = User(
                telegram_id=tg_user.id,
                full_name=display_name,
                username=tg_user.username,
                role="student",
                notify_enabled=True
            )
            session.add(user)
            await session.commit()
        else:
            user.full_name = display_name
            user.username = tg_user.username
            await session.commit()

    role_text = "👑 Староста (Администратор)" if user.role == "admin" else "🎓 Студент"

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📱 Открыть приложение",
                    web_app=WebAppInfo(url=WEBAPP_URL)
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔔 Уведомления: Вкл/Выкл",
                    callback_data="toggle_notifications"
                )
            ]
        ]
    )

    greeting = (
        f"👋 Привет, {tg_user.first_name}!\n\n"
        f"Добро пожаловать в систему «Староста» для студенческой группы 🏛 <b>{GROUP_NAME}</b>.\n\n"
        f"Твой статус: <b>{role_text}</b>\n\n"
        f"Через Mini App ты можешь:\n"
        f"• Смотреть расписание пар КФУ и актуальное домашнее задание\n"
        f"• Отмечать присутствие на занятиях\n"
        f"• Скачивать учебные материалы (конспекты, методички, шпаргалки)\n"
        f"• Следить за журналом посещаемости и статистикой\n\n"
        f"Нажми кнопку ниже, чтобы войти в приложение 👇"
    )

    await message.answer(greeting, parse_mode="HTML", reply_markup=keyboard)


@dp.callback_query(F.data == "toggle_notifications")
async def handle_toggle_callback(callback: types.CallbackQuery):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == callback.from_user.id)
        res = await session.execute(stmt)
        user = res.scalar_one_or_none()
        if user:
            user.notify_enabled = not user.notify_enabled
            await session.commit()
            status_str = "включены 🔔" if user.notify_enabled else "отключены 🔕"
            await callback.answer(f"Уведомления {status_str}", show_alert=True)
        else:
            await callback.answer("Сначала напишите /start", show_alert=True)


@dp.message(Command("help"))
async def handle_help(message: types.Message):
    text = (
        f"ℹ️ <b>Справка бота «Староста» ({GROUP_NAME})</b>\n\n"
        f"/start — Регистрация и кнопка запуска WebApp\n"
        f"/help — Данная справка\n"
        f"/status — Твой профиль и статус уведомлений\n"
        f"/notify — Переключить уведомления об изменениях в расписании и новых файлах\n"
    )
    await message.answer(text, parse_mode="HTML")


@dp.message(Command("status"))
async def handle_status(message: types.Message):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == message.from_user.id)
        res = await session.execute(stmt)
        user = res.scalar_one_or_none()

    if not user:
        await message.answer("Ты еще не зарегистрирован в базе. Отправь /start.")
        return

    role_str = "Староста (Админ)" if user.role == "admin" else "Студент"
    notify_str = "Включены ✅" if user.notify_enabled else "Выключены ❌"

    msg = (
        f"👤 <b>Профиль студента:</b>\n"
        f"ФИО: {user.full_name}\n"
        f"Группа: {GROUP_NAME}\n"
        f"Роль: <b>{role_str}</b>\n"
        f"Уведомления: <b>{notify_str}</b>"
    )
    await message.answer(msg, parse_mode="HTML")


@dp.message(Command("notify"))
async def handle_notify_toggle(message: types.Message):
    async with async_session() as session:
        stmt = select(User).where(User.telegram_id == message.from_user.id)
        res = await session.execute(stmt)
        user = res.scalar_one_or_none()
        if not user:
            await message.answer("Сначала запусти /start.")
            return

        user.notify_enabled = not user.notify_enabled
        await session.commit()
        state = "включены 🔔" if user.notify_enabled else "выключены 🔕"
        await message.answer(f"Уведомления успешно {state}.")


# ==========================================
# 4. РАССЫЛКА УВЕДОМЛЕНИЙ
# ==========================================
async def broadcast_notification(text: str):
    if not bot:
        logger.warning("Бот не инициализирован, пропуск отправки уведомления.")
        return

    try:
        async with async_session() as session:
            stmt = select(User.telegram_id).where(User.notify_enabled == True)
            res = await session.execute(stmt)
            telegram_ids = res.scalars().all()

        logger.info(f"Рассылка уведомления {len(telegram_ids)} получателям...")
        for tg_id in telegram_ids:
            try:
                await bot.send_message(chat_id=tg_id, text=text, parse_mode="HTML")
                await asyncio.sleep(0.05)
            except Exception as e:
                logger.debug(f"Не удалось отправить уведомление пользователю {tg_id}: {e}")
    except Exception as e:
        logger.error(f"Ошибка в broadcast_notification: {e}")


# ==========================================
# 5. СИНХРОНИЗАЦИЯ РАСПИСАНИЯ КФУ (ОБЩАЯ ФУНКЦИЯ)
# ==========================================
async def run_kfu_sync(db: AsyncSession) -> Dict[str, Any]:
    try:
        from backend.kfu_parser import fetch_kfu_schedule, GROUP_CODE, WEEKS_AHEAD
    except ImportError:
        from kfu_parser import fetch_kfu_schedule, GROUP_CODE, WEEKS_AHEAD

    kfu_data = await fetch_kfu_schedule(GROUP_CODE, WEEKS_AHEAD)
    lessons = kfu_data["lessons"]
    added = 0
    updated = 0
    subjects_added = 0

    subj_cache: Dict[str, int] = {}
    subj_rows = await db.execute(select(Subject))
    for s in subj_rows.scalars():
        subj_cache[s.name] = s.id

    for lesson in lessons:
        subject_name = lesson["subject"].strip()
        if not subject_name:
            continue

        if subject_name not in subj_cache:
            new_subj = Subject(name=subject_name)
            db.add(new_subj)
            await db.flush()
            subj_cache[subject_name] = new_subj.id
            subjects_added += 1

        subject_id = subj_cache[subject_name]

        stmt = select(Schedule).where(
            Schedule.subject_id == subject_id,
            Schedule.date == lesson["date"],
            Schedule.time_start == lesson["time_start"],
        )
        res = await db.execute(stmt)
        existing = res.scalar_one_or_none()

        if existing:
            existing.time_end = lesson["time_end"]
            existing.room = lesson["room"]
            updated += 1
        else:
            db.add(Schedule(
                subject_id=subject_id,
                date=lesson["date"],
                time_start=lesson["time_start"],
                time_end=lesson["time_end"],
                room=lesson["room"],
                homework_text=None,
            ))
            added += 1

    await db.commit()
    return {
        "status": "ok",
        "added": added,
        "updated": updated,
        "total": len(lessons),
        "subjects_added": subjects_added,
        "weeks_ahead": WEEKS_AHEAD,
        "group_code": GROUP_CODE,
        "updated_at": kfu_data["updated_at"],
    }


# ==========================================
# 6. FASTAPI ПРИЛОЖЕНИЕ И LIFESPAN
# ==========================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        try:
            await conn.execute(text("ALTER TABLE users ADD COLUMN profile_completed BOOLEAN NOT NULL DEFAULT FALSE"))
        except Exception:
            pass
    logger.info("Таблицы базы данных проверены/созданы.")

    bot_task = None
    stop_polling_event = asyncio.Event()

    async def polling_loop():
        retry_delay = 5
        while not stop_polling_event.is_set():
            try:
                logger.info("Запуск Telegram-бота (polling)...")
                await dp.start_polling(bot, handle_signals=False)
                logger.warning(f"Polling завершился. Переподключение через {retry_delay}с...")
            except asyncio.CancelledError:
                logger.info("Polling отменён.")
                return
            except Exception as e:
                logger.error(f"Ошибка polling: {e!r}. Повтор через {retry_delay}с...")
            if stop_polling_event.is_set():
                break
            await asyncio.sleep(retry_delay)

    if bot:
        bot_task = asyncio.create_task(polling_loop())

    async def kfu_daily_sync():
        await asyncio.sleep(2)
        while True:
            try:
                logger.info("Автосинхронизация расписания КФУ...")
                async with async_session() as session:
                    res = await run_kfu_sync(session)
                logger.info(f"Авто-КФУ sync: +{res['added']} new, ~{res['updated']} updated, {res['subjects_added']} subjects")
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.error(f"Ошибка автосинхронизации КФУ: {e!r}")

            await asyncio.sleep(24 * 3600)

    kfu_sync_task = asyncio.create_task(kfu_daily_sync())

    yield

    stop_polling_event.set()
    if kfu_sync_task:
        kfu_sync_task.cancel()
    if bot_task:
        bot_task.cancel()
        try:
            await bot_task
        except asyncio.CancelledError:
            pass
    try:
        if bot and bot.session:
            await bot.session.close()
    except Exception:
        pass
    await engine.dispose()
    logger.info("Приложение остановлено.")


app = FastAPI(
    title=f"Староста API - {GROUP_NAME}",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"

app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")
    logger.info(f"Frontend assets смонтированы из {FRONTEND_DIST / 'assets'}")
else:
    logger.warning(f"Frontend assets НЕ НАЙДЕНЫ: {FRONTEND_DIST / 'assets'} — сделайте npm run build в /frontend")


# ==========================================
# 7. PYDANTIC СХЕМЫ
# ==========================================
class UserResponse(BaseModel):
    id: int
    telegram_id: int
    full_name: str
    username: Optional[str]
    role: str
    notify_enabled: bool


class SubjectCreate(BaseModel):
    name: str


class SubjectResponse(BaseModel):
    id: int
    name: str


class ScheduleCreate(BaseModel):
    subject_id: int
    date: str
    time_start: str
    time_end: str
    room: str
    homework_text: Optional[str] = None
    notify: bool = False


class ScheduleUpdate(BaseModel):
    subject_id: Optional[int] = None
    date: Optional[str] = None
    time_start: Optional[str] = None
    time_end: Optional[str] = None
    room: Optional[str] = None
    homework_text: Optional[str] = None
    notify: bool = False


class QuickAttendanceRequest(BaseModel):
    schedule_id: int
    status: str


class BulkAttendanceItem(BaseModel):
    schedule_id: int
    user_id: int
    status: str


class AdminLoginRequest(BaseModel):
    password: str


# ==========================================
# 8. API ЭНДПОИНТЫ
# ==========================================
@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


@app.get("/api/config")
async def get_config():
    return {
        "group_name": GROUP_NAME,
        "webapp_url": WEBAPP_URL,
        "admin_configured": bool(ADMIN_PASSWORD),
        "categories": ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]
    }


@app.get("/api/auth/me")
async def get_me(user: Optional[User] = Depends(get_current_user)):
    if not user:
        return {"authenticated": False, "user": None}
    return {
        "authenticated": True,
        "user": {
            "id": user.id,
            "telegram_id": user.telegram_id,
            "full_name": user.full_name,
            "username": user.username,
            "role": user.role,
            "notify_enabled": user.notify_enabled,
            "profile_completed": bool(getattr(user, "profile_completed", False))
        }
    }
class ProfileUpdateRequest(BaseModel):
    full_name: str


@app.post("/api/auth/set-profile")
async def set_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    fio = " ".join(payload.full_name.strip().split())
    if len(fio) < 3:
        raise HTTPException(status_code=400, detail="Введите корректное ФИО")
    user.full_name = fio
    user.profile_completed = True
    await db.commit()
    await db.refresh(user)
    return {"status": "ok", "full_name": user.full_name, "profile_completed": True}


@app.post("/api/users/manual")
async def add_manual_student(
    payload: ProfileUpdateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    fio = " ".join(payload.full_name.strip().split())
    if len(fio) < 3:
        raise HTTPException(status_code=400, detail="Введите ФИО студента")
    synthetic_tg_id = -int(uuid.uuid4().int % 1_000_000_000)
    new_user = User(
        telegram_id=synthetic_tg_id,
        full_name=fio,
        username=None,
        role="student",
        notify_enabled=False,
        profile_completed=True
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return {"status": "ok", "id": new_user.id, "full_name": new_user.full_name}


@app.delete("/api/users/{user_id}")
async def delete_student(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(User).where(User.id == user_id)
    target = (await db.execute(stmt)).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Студент не найден")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="Нельзя удалить самого себя")
    await db.delete(target)
    await db.commit()
    return {"status": "ok"}

@app.post("/api/auth/admin-login")
async def admin_login(
    payload: AdminLoginRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    if payload.password.strip() != ADMIN_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный пароль старосты"
        )
    user.role = "admin"
    await db.commit()
    await db.refresh(user)
    return {"status": "ok", "role": "admin", "message": "Режим старосты успешно активирован"}


@app.post("/api/auth/admin-logout")
async def admin_logout(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    user.role = "student"
    await db.commit()
    await db.refresh(user)
    return {"status": "ok", "role": "student", "message": "Режим старосты деактивирован"}


@app.get("/api/users", response_model=List[UserResponse])
async def list_users(db: AsyncSession = Depends(get_db)):
    stmt = select(User).order_by(User.full_name.asc())
    res = await db.execute(stmt)
    return res.scalars().all()


@app.patch("/api/users/{user_id}/role")
async def update_user_role(
    user_id: int,
    role: str = Query(..., pattern="^(admin|student)$"),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(User).where(User.id == user_id)
    res = await db.execute(stmt)
    target = res.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    target.role = role
    await db.commit()
    return {"status": "ok", "user_id": user_id, "new_role": role}


@app.patch("/api/users/toggle-notify")
async def toggle_my_notify(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    user.notify_enabled = not user.notify_enabled
    await db.commit()
    return {"notify_enabled": user.notify_enabled}


# --- ПРЕДМЕТЫ ---
@app.get("/api/subjects", response_model=List[SubjectResponse])
async def list_subjects(db: AsyncSession = Depends(get_db)):
    stmt = select(Subject).order_by(Subject.name.asc())
    res = await db.execute(stmt)
    return res.scalars().all()


@app.post("/api/subjects", response_model=SubjectResponse)
async def create_subject(
    payload: SubjectCreate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Название не может быть пустым")
    stmt = select(Subject).where(Subject.name == name)
    exists = (await db.execute(stmt)).scalar_one_or_none()
    if exists:
        return exists
    subject = Subject(name=name)
    db.add(subject)
    await db.commit()
    await db.refresh(subject)
    return subject


# --- РАСПИСАНИЕ И ДЗ ---
@app.get("/api/schedule")
async def get_schedule(
    date_val: Optional[str] = Query(None, alias="date", description="YYYY-MM-DD"),
    user: Optional[User] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    target_date = date_val or date.today().isoformat()

    stmt = (
        select(Schedule, Subject.name.label("subject_name"))
        .join(Subject, Schedule.subject_id == Subject.id)
        .where(Schedule.date == target_date)
        .order_by(Schedule.time_start.asc())
    )
    res = await db.execute(stmt)
    rows = res.all()

    items = []
    for sched, subj_name in rows:
        my_status = None
        if user:
            att_stmt = select(Attendance.status).where(
                Attendance.schedule_id == sched.id,
                Attendance.user_id == user.id
            )
            my_status = (await db.execute(att_stmt)).scalar_one_or_none()

        mat_count_stmt = select(func.count(Material.id)).where(Material.schedule_id == sched.id)
        mat_count = (await db.execute(mat_count_stmt)).scalar_one()

        items.append({
            "id": sched.id,
            "subject_id": sched.subject_id,
            "subject_name": subj_name,
            "date": sched.date,
            "time_start": sched.time_start,
            "time_end": sched.time_end,
            "room": sched.room,
            "homework_text": sched.homework_text,
            "my_status": my_status or "unknown",
            "materials_count": mat_count
        })

    return {"date": target_date, "items": items}


@app.post("/api/schedule")
async def create_schedule(
    payload: ScheduleCreate,
    background_tasks: BackgroundTasks,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Subject).where(Subject.id == payload.subject_id)
    subject = (await db.execute(stmt)).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=404, detail="Предмет не найден")

    schedule = Schedule(
        subject_id=payload.subject_id,
        date=payload.date,
        time_start=payload.time_start,
        time_end=payload.time_end,
        room=payload.room,
        homework_text=payload.homework_text
    )
    db.add(schedule)
    await db.commit()
    await db.refresh(schedule)

    if payload.notify:
        msg = (
            f"📅 <b>Новая пара в расписании ({GROUP_NAME})!</b>\n\n"
            f"📚 <b>Предмет:</b> {subject.name}\n"
            f"🗓 <b>Дата:</b> {payload.date}\n"
            f"⏰ <b>Время:</b> {payload.time_start} - {payload.time_end}\n"
            f"🚪 <b>Аудитория:</b> {payload.room}\n"
            f"📝 <b>ДЗ:</b> {payload.homework_text or 'Не задано'}"
        )
        background_tasks.add_task(broadcast_notification, msg)

    return {"status": "ok", "id": schedule.id}


@app.put("/api/schedule/{schedule_id}")
async def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdate,
    background_tasks: BackgroundTasks,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Schedule).where(Schedule.id == schedule_id)
    schedule = (await db.execute(stmt)).scalar_one_or_none()
    if not schedule:
        raise HTTPException(status_code=404, detail="Пара не найдена")

    if payload.subject_id is not None:
        schedule.subject_id = payload.subject_id
    if payload.date is not None:
        schedule.date = payload.date
    if payload.time_start is not None:
        schedule.time_start = payload.time_start
    if payload.time_end is not None:
        schedule.time_end = payload.time_end
    if payload.room is not None:
        schedule.room = payload.room
    if payload.homework_text is not None:
        schedule.homework_text = payload.homework_text

    await db.commit()
    await db.refresh(schedule)

    sub_stmt = select(Subject.name).where(Subject.id == schedule.subject_id)
    subject_name = (await db.execute(sub_stmt)).scalar_one_or_none() or "Предмет"

    if payload.notify:
        msg = (
            f"📢 <b>Изменение в расписании ({GROUP_NAME})!</b>\n\n"
            f"📚 <b>Предмет:</b> {subject_name}\n"
            f"🗓 <b>Дата:</b> {schedule.date}\n"
            f"⏰ <b>Время:</b> {schedule.time_start} - {schedule.time_end}\n"
            f"🚪 <b>Аудитория:</b> {schedule.room}\n"
            f"📝 <b>ДЗ:</b> {schedule.homework_text or 'Не задано'}"
        )
        background_tasks.add_task(broadcast_notification, msg)

    return {"status": "ok", "schedule_id": schedule_id}


@app.delete("/api/schedule/{schedule_id}")
async def delete_schedule(
    schedule_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    stmt = delete(Schedule).where(Schedule.id == schedule_id)
    await db.execute(stmt)
    await db.commit()
    return {"status": "ok"}


@app.post("/api/schedule/sync-kfu")
async def sync_schedule_from_kfu(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    logger.info(f"Запуск синхронизации расписания КФУ пользователем {admin.full_name}")
    try:
        result = await run_kfu_sync(db)
    except Exception as e:
        logger.error(f"Ошибка загрузки КФУ: {e}")
        raise HTTPException(status_code=502, detail=f"Не удалось загрузить расписание с cfuv.ru: {e}")

    if bot and admin.telegram_id:
        try:
            await bot.send_message(
                chat_id=admin.telegram_id,
                text=(
                    f"✅ Расписание обновлено с cfuv.ru!\n"
                    f"📚 Добавлено пар: {result['added']}\n"
                    f"🔄 Обновлено пар: {result['updated']}\n"
                    f"📖 Новых предметов: {result['subjects_added']}\n"
                    f"📅 На {result['weeks_ahead']} недель вперёд"
                )
            )
        except Exception:
            pass

    return result


# --- ПОСЕЩАЕМОСТЬ ---
@app.post("/api/attendance/quick")
async def quick_attendance(
    payload: QuickAttendanceRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    allowed_statuses = {"present", "late", "absent", "excused", "unknown"}
    if payload.status not in allowed_statuses:
        raise HTTPException(status_code=400, detail="Недопустимый статус")

    stmt = select(Schedule).where(Schedule.id == payload.schedule_id)
    sched = (await db.execute(stmt)).scalar_one_or_none()
    if not sched:
        raise HTTPException(status_code=404, detail="Пара не найдена")

    att_stmt = select(Attendance).where(
        Attendance.schedule_id == payload.schedule_id,
        Attendance.user_id == user.id
    )
    att = (await db.execute(att_stmt)).scalar_one_or_none()

    if not att:
        att = Attendance(
            schedule_id=payload.schedule_id,
            user_id=user.id,
            status=payload.status
        )
        db.add(att)
    else:
        att.status = payload.status

    await db.commit()
    return {"status": "ok", "attendance_status": payload.status}


@app.get("/api/attendance/journal")
async def get_journal(
    schedule_id: Optional[int] = Query(None),
    date_val: Optional[str] = Query(None, alias="date"),
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    users_stmt = select(User).order_by(User.full_name.asc())
    students = (await db.execute(users_stmt)).scalars().all()

    if schedule_id:
        sched_stmt = (
            select(Schedule, Subject.name.label("subject_name"))
            .join(Subject, Schedule.subject_id == Subject.id)
            .where(Schedule.id == schedule_id)
        )
        sched_row = (await db.execute(sched_stmt)).first()
        if not sched_row:
            raise HTTPException(status_code=404, detail="Пара не найдена")
        sched, subj_name = sched_row

        att_stmt = select(Attendance).where(Attendance.schedule_id == schedule_id)
        atts = {a.user_id: a.status for a in (await db.execute(att_stmt)).scalars().all()}

        items = [
            {
                "user_id": s.id,
                "full_name": s.full_name,
                "role": s.role,
                "status": atts.get(s.id, "unknown")
            }
            for s in students
        ]

        return {
            "schedule": {
                "id": sched.id,
                "subject_name": subj_name,
                "date": sched.date,
                "time_start": sched.time_start,
                "time_end": sched.time_end,
                "room": sched.room
            },
            "students": items
        }

    target_date = date_val or date.today().isoformat()
    schedules_stmt = (
        select(Schedule, Subject.name.label("subject_name"))
        .join(Subject, Schedule.subject_id == Subject.id)
        .where(Schedule.date == target_date)
        .order_by(Schedule.time_start.asc())
    )
    scheds = (await db.execute(schedules_stmt)).all()

    result_pairs = []
    for sched, subj_name in scheds:
        att_stmt = select(Attendance).where(Attendance.schedule_id == sched.id)
        atts = {a.user_id: a.status for a in (await db.execute(att_stmt)).scalars().all()}
        student_list = [
            {
                "user_id": s.id,
                "full_name": s.full_name,
                "status": atts.get(s.id, "unknown")
            }
            for s in students
        ]
        result_pairs.append({
            "schedule_id": sched.id,
            "subject_name": subj_name,
            "time_start": sched.time_start,
            "time_end": sched.time_end,
            "room": sched.room,
            "students": student_list
        })

    return {"date": target_date, "pairs": result_pairs}


@app.put("/api/attendance/journal")
async def update_journal(
    items: List[BulkAttendanceItem],
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    for item in items:
        att_stmt = select(Attendance).where(
            Attendance.schedule_id == item.schedule_id,
            Attendance.user_id == item.user_id
        )
        att = (await db.execute(att_stmt)).scalar_one_or_none()
        if not att:
            db.add(Attendance(
                schedule_id=item.schedule_id,
                user_id=item.user_id,
                status=item.status
            ))
        else:
            att.status = item.status

    await db.commit()
    return {"status": "ok", "updated_count": len(items)}


@app.get("/api/attendance/stats")
async def get_attendance_stats(
    threshold: int = Query(5, description="Порог пропущенных пар для тревожного флага"),
    db: AsyncSession = Depends(get_db)
):
    users_stmt = select(User).order_by(User.full_name.asc())
    users = (await db.execute(users_stmt)).scalars().all()

    total_pairs_count = (await db.execute(select(func.count(Schedule.id)))).scalar_one()

    stats_list = []
    for u in users:
        atts_stmt = select(Attendance.status).where(Attendance.user_id == u.id)
        statuses = (await db.execute(atts_stmt)).scalars().all()

        present_cnt = statuses.count("present")
        late_cnt = statuses.count("late")
        absent_cnt = statuses.count("absent")
        excused_cnt = statuses.count("excused")
        marked_total = len(statuses)

        attendance_percent = 0.0
        if marked_total > 0:
            attendance_percent = round(((present_cnt + late_cnt) / marked_total) * 100, 1)

        stats_list.append({
            "user_id": u.id,
            "full_name": u.full_name,
            "role": u.role,
            "present_count": present_cnt,
            "late_count": late_cnt,
            "absent_count": absent_cnt,
            "excused_count": excused_cnt,
            "marked_pairs": marked_total,
            "attendance_percent": attendance_percent,
            "is_risk": absent_cnt >= threshold,
            "threshold": threshold
        })

    return {
        "group_name": GROUP_NAME,
        "total_pairs_in_system": total_pairs_count,
        "threshold": threshold,
        "students_count": len(users),
        "stats": stats_list
    }


@app.get("/api/attendance/export")
async def export_attendance_excel(
    date_from: Optional[str] = Query(None, description="YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="YYYY-MM-DD"),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Посещаемость"

    title_font = Font(name="Calibri", size=15, bold=True, color="1F497D")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2F5597", end_color="2F5597", fill_type="solid")
    sub_header_fill = PatternFill(start_color="41719C", end_color="41719C", fill_type="solid")

    green_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    red_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    yellow_fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
    blue_fill = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")

    thin_border = Border(
        left=Side(style='thin', color='D9D9D9'),
        right=Side(style='thin', color='D9D9D9'),
        top=Side(style='thin', color='D9D9D9'),
        bottom=Side(style='thin', color='D9D9D9')
    )

    ws.merge_cells("A1:G1")
    ws["A1"] = f"Журнал посещаемости группы {GROUP_NAME}"
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    ws["A2"] = f"Сформирован: {now_str}"
    ws["A2"].font = Font(name="Calibri", size=10, italic=True)

    sched_query = (
        select(Schedule, Subject.name.label("subject_name"))
        .join(Subject, Schedule.subject_id == Subject.id)
    )
    if date_from:
        sched_query = sched_query.where(Schedule.date >= date_from)
    if date_to:
        sched_query = sched_query.where(Schedule.date <= date_to)
    sched_query = sched_query.order_by(Schedule.date.asc(), Schedule.time_start.asc())

    schedules_data = (await db.execute(sched_query)).all()
    students = (await db.execute(select(User).order_by(User.full_name.asc()))).scalars().all()

    start_row = 4
    ws.cell(row=start_row, column=1, value="№").font = header_font
    ws.cell(row=start_row, column=1).fill = header_fill
    ws.cell(row=start_row, column=1).alignment = Alignment(horizontal="center", vertical="center")

    ws.cell(row=start_row, column=2, value="ФИО Студента").font = header_font
    ws.cell(row=start_row, column=2).fill = header_fill
    ws.cell(row=start_row, column=2).alignment = Alignment(horizontal="left", vertical="center")

    col_idx = 3
    pair_cols = {}
    for sched, subj_name in schedules_data:
        cell = ws.cell(row=start_row, column=col_idx)
        short_name = subj_name[:14] + ".." if len(subj_name) > 14 else subj_name
        cell.value = f"{sched.date}\n{short_name}\n({sched.time_start})"
        cell.font = header_font
        cell.fill = sub_header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        pair_cols[sched.id] = col_idx
        col_idx += 1

    summary_headers = ["Присутствовал", "Опоздал", "Пропущено", "Уважительная", "% Посещ."]
    for h in summary_headers:
        cell = ws.cell(row=start_row, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        col_idx += 1

    curr_row = start_row + 1
    for idx, student in enumerate(students, start=1):
        ws.cell(row=curr_row, column=1, value=idx).alignment = Alignment(horizontal="center")
        ws.cell(row=curr_row, column=2, value=student.full_name).alignment = Alignment(horizontal="left")

        att_stmt = select(Attendance).where(Attendance.user_id == student.id)
        atts = {a.schedule_id: a.status for a in (await db.execute(att_stmt)).scalars().all()}

        p_cnt, l_cnt, a_cnt, e_cnt = 0, 0, 0, 0

        for sched, _ in schedules_data:
            c_idx = pair_cols[sched.id]
            cell = ws.cell(row=curr_row, column=c_idx)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            st = atts.get(sched.id, "unknown")

            if st == "present":
                cell.value = "П"
                cell.fill = green_fill
                p_cnt += 1
            elif st == "late":
                cell.value = "О"
                cell.fill = yellow_fill
                l_cnt += 1
            elif st == "absent":
                cell.value = "Н"
                cell.fill = red_fill
                a_cnt += 1
            elif st == "excused":
                cell.value = "У"
                cell.fill = blue_fill
                e_cnt += 1
            else:
                cell.value = "-"

        total_marked = p_cnt + l_cnt + a_cnt + e_cnt
        pct = round(((p_cnt + l_cnt) / total_marked * 100), 1) if total_marked > 0 else 0.0

        sum_col = len(schedules_data) + 3
        ws.cell(row=curr_row, column=sum_col, value=p_cnt).alignment = Alignment(horizontal="center")
        ws.cell(row=curr_row, column=sum_col + 1, value=l_cnt).alignment = Alignment(horizontal="center")
        ws.cell(row=curr_row, column=sum_col + 2, value=a_cnt).alignment = Alignment(horizontal="center")
        ws.cell(row=curr_row, column=sum_col + 3, value=e_cnt).alignment = Alignment(horizontal="center")
        ws.cell(row=curr_row, column=sum_col + 4, value=f"{pct}%").alignment = Alignment(horizontal="center")

        for c in range(1, sum_col + 5):
            ws.cell(row=curr_row, column=c).border = thin_border

        curr_row += 1

    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if "\n" in val_str:
                lines = val_str.split("\n")
                max_len = max(max_len, max(len(line) for line in lines))
            else:
                max_len = max(max_len, len(val_str))
        ws.column_dimensions[col_letter].width = max(max_len + 3, 10)
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 28
    ws.row_dimensions[start_row].height = 42

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"attendance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


# --- УЧЕБНЫЕ МАТЕРИАЛЫ ---
VALID_CATEGORIES = ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]


@app.get("/api/materials/categories")
async def get_material_categories():
    return VALID_CATEGORIES


@app.get("/api/materials")
async def list_materials(
    subject_id: Optional[int] = None,
    schedule_id: Optional[int] = None,
    category: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    stmt = (
        select(Material, Subject.name.label("subject_name"), User.full_name.label("author_name"))
        .join(Subject, Material.subject_id == Subject.id)
        .outerjoin(User, Material.uploaded_by == User.id)
    )
    if subject_id:
        stmt = stmt.where(Material.subject_id == subject_id)
    if schedule_id:
        stmt = stmt.where(Material.schedule_id == schedule_id)
    if category:
        stmt = stmt.where(Material.category == category)

    stmt = stmt.order_by(Material.created_at.desc())
    res = await db.execute(stmt)
    rows = res.all()

    return [
        {
            "id": mat.id,
            "subject_id": mat.subject_id,
            "subject_name": subj_name,
            "schedule_id": mat.schedule_id,
            "category": mat.category,
            "title": mat.title,
            "file_url": mat.file_path,
            "uploaded_by": author_name or "Неизвестно",
            "created_at": mat.created_at.isoformat()
        }
        for mat, subj_name, author_name in rows
    ]


@app.post("/api/materials/upload")
async def upload_material(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(...),
    category: str = Form(...),
    subject_id: int = Form(...),
    schedule_id: Optional[int] = Form(None),
    notify: bool = Form(False),
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    if category not in VALID_CATEGORIES:
        category = "Другое"

    sub_stmt = select(Subject).where(Subject.id == subject_id)
    subject = (await db.execute(sub_stmt)).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=404, detail="Предмет не найден")

    safe_filename = f"{uuid.uuid4().hex[:10]}_{file.filename}"
    disk_path = UPLOAD_DIR / safe_filename

    contents = await file.read()
    with open(disk_path, "wb") as f:
        f.write(contents)

    public_url = f"/uploads/{safe_filename}"

    material = Material(
        subject_id=subject_id,
        schedule_id=schedule_id,
        category=category,
        title=title.strip() or file.filename,
        file_path=public_url,
        uploaded_by=user.id,
        created_at=datetime.utcnow()
    )
    db.add(material)
    await db.commit()
    await db.refresh(material)

    if notify:
        schedule_info = ""
        if schedule_id:
            sched_stmt = select(Schedule).where(Schedule.id == schedule_id)
            sched = (await db.execute(sched_stmt)).scalar_one_or_none()
            if sched:
                schedule_info = f"к паре {sched.date} ({sched.time_start})"

        msg = (
            f"📁 <b>Новый учебный материал ({GROUP_NAME})!</b>\n\n"
            f"📚 <b>Предмет:</b> {subject.name}\n"
            f"🏷 <b>Категория:</b> {category}\n"
            f"📄 <b>Название:</b> {material.title}\n"
            f"👤 <b>Загрузил:</b> {user.full_name}\n"
        )
        if schedule_info:
            msg += f"🕒 <b>Привязка:</b> {schedule_info}\n"
        msg += f"\nМатериал доступен для скачивания в приложении 📱"

        background_tasks.add_task(broadcast_notification, msg)

    return {
        "status": "ok",
        "material_id": material.id,
        "file_url": public_url,
        "title": material.title
    }


@app.delete("/api/materials/{material_id}")
async def delete_material(
    material_id: int,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Material).where(Material.id == material_id)
    mat = (await db.execute(stmt)).scalar_one_or_none()
    if not mat:
        raise HTTPException(status_code=404, detail="Материал не найден")

    if user.role != "admin" and mat.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Нет прав на удаление этого файла")

    try:
        fname = Path(mat.file_path).name
        target = UPLOAD_DIR / fname
        if target.exists():
            target.unlink()
    except Exception as e:
        logger.warning(f"Не удалось удалить файл с диска: {e}")

    await db.delete(mat)
    await db.commit()
    return {"status": "ok"}


# ==========================================
# 9. SPA FALLBACK + ТОЧКА ВХОДА
# ==========================================
@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    f = FRONTEND_DIST / "favicon.svg"
    if f.exists():
        return FileResponse(str(f), media_type="image/svg+xml")
    return JSONResponse({"error": "not found"}, status_code=404)


@app.get("/icons.svg", include_in_schema=False)
async def icons_svg():
    f = FRONTEND_DIST / "icons.svg"
    if f.exists():
        return FileResponse(str(f), media_type="image/svg+xml")
    return JSONResponse({"error": "not found"}, status_code=404)


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("uploads/"):
        raise HTTPException(status_code=404, detail="Not found")
    if FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX), media_type="text/html")
    return HTMLResponse(
        content="<h1>Frontend не собран: выполните cd frontend && npm run build</h1>",
        status_code=503
    )


if __name__ == "__main__":
    import uvicorn
    print("=" * 60)
    print(f"🚀 Запуск сервера «Староста» для группы: {GROUP_NAME}")
    print(f"📡 API & Web: http://{HOST}:{PORT}")
    print(f"📖 Swagger Docs: http://localhost:{PORT}/docs")
    print("=" * 60)
    uvicorn.run(app, host=HOST, port=PORT)