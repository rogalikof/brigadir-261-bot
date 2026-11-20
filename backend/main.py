"""
Telegram-бот и WebApp API "Староста" для студенческой группы С(ПГС)-б-о 261 АСиА
"""

import os
import hmac
import hashlib
import json
import io
import uuid
import asyncio
import logging
from difflib import SequenceMatcher
from pathlib import Path
from datetime import datetime, date, timedelta
from typing import Optional, List, Dict, Any
from urllib.parse import parse_qsl
from contextlib import asynccontextmanager

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
ENV_PATH = ROOT_DIR / ".env"
if not ENV_PATH.exists():
    ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "12345").strip()
GROUP_NAME = os.getenv("GROUP_NAME", "С(ПГС)-б-о 261 АСиА").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com").strip()
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = BASE_DIR / "starosta.db"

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

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("starosta")

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy import (
    Column, Integer, BigInteger, String, Text, Boolean,
    DateTime, ForeignKey, UniqueConstraint, select, func, delete, text
)

from fastapi import (
    FastAPI, Depends, HTTPException, Query, UploadFile,
    File, Form, Header, status, BackgroundTasks
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse, HTMLResponse
from pydantic import BaseModel

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from aiogram.client.session.aiohttp import AiohttpSession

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
    is_active = Column(Boolean, default=False, nullable=False)
    is_guest = Column(Boolean, default=False, nullable=False)
    is_blocked = Column(Boolean, default=False, nullable=False)
    deputy_until = Column(DateTime, nullable=True)

    attendances = relationship("Attendance", back_populates="user", cascade="all, delete-orphan")
    materials = relationship("Material", back_populates="author")


class AuthRequest(Base):
    __tablename__ = "auth_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, index=True, nullable=False)
    username = Column(String(255), nullable=True)
    tg_name = Column(String(255), nullable=True)
    entered_fio = Column(String(255), nullable=False)
    status = Column(String(30), default="pending", nullable=False)  # pending | approved | guest | blocked
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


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
    date = Column(String(10), nullable=False, index=True)
    time_start = Column(String(10), nullable=False)
    time_end = Column(String(10), nullable=False)
    room = Column(String(255), nullable=False, default="")
    lesson_type = Column(String(20), nullable=False, default="")  # ЛК | ПЗ | ЛР
    homework_text = Column(Text, nullable=True)

    subject = relationship("Subject", back_populates="schedules")
    attendances = relationship("Attendance", back_populates="schedule", cascade="all, delete-orphan")
    materials = relationship("Material", back_populates="schedule")


class Attendance(Base):
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    schedule_id = Column(Integer, ForeignKey("schedule.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(20), default="unknown", nullable=False)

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
# 2. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ (ФИО, РОЛИ, AUTH)
# ==========================================
def norm_fio(text_val: str) -> str:
    return " ".join((text_val or "").lower().replace("ё", "е").split())


def match_fio_score(entered: str, candidate: str) -> float:
    e_norm = norm_fio(entered)
    c_norm = norm_fio(candidate)
    if not e_norm or not c_norm:
        return 0.0
    if e_norm == c_norm:
        return 1.0

    e_tokens = e_norm.split()
    c_tokens = c_norm.split()

    # Если все введённые слова совпадают (или почти совпадают) со словами кандидата
    if len(e_tokens) <= len(c_tokens):
        matched_scores = []
        used = set()
        for et in e_tokens:
            best = 0.0
            best_idx = -1
            for idx, ct in enumerate(c_tokens):
                if idx in used:
                    continue
                if ct == et:
                    sc = 1.0
                elif len(et) >= 3 and ct.startswith(et):
                    sc = 0.92
                else:
                    sc = SequenceMatcher(None, et, ct).ratio()
                if sc > best:
                    best = sc
                    best_idx = idx
            if best_idx >= 0 and best >= 0.76:
                used.add(best_idx)
                matched_scores.append(best)
        if len(matched_scores) == len(e_tokens):
            return sum(matched_scores) / len(matched_scores)

    return SequenceMatcher(None, e_norm, c_norm).ratio()


def get_effective_role(user: User) -> str:
    if user.is_blocked:
        return "blocked"
    if user.role == "admin":
        return "admin"
    if user.deputy_until and user.deputy_until > datetime.utcnow():
        return "deputy"
    if user.is_guest:
        return "guest"
    return "student"


def validate_telegram_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None

        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return None

        user_raw = parsed.get("user")
        return json.loads(user_raw) if user_raw else parsed
    except Exception as e:
        logger.warning(f"Ошибка initData: {e}")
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

    res = await db.execute(select(User).where(User.telegram_id == telegram_id))
    user = res.scalar_one_or_none()
    full_name = f"{first_name} {last_name}".strip() or f"User_{telegram_id}"

    if not user:
        user = User(
            telegram_id=telegram_id,
            full_name=full_name,
            username=username,
            role="student",
            notify_enabled=True,
            profile_completed=False,
            is_active=True,
            is_guest=False,
            is_blocked=False
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        changed = False
        if username and user.username != username:
            user.username = username
            changed = True
        if not user.is_active:
            user.is_active = True
            changed = True
        if changed:
            await db.commit()
            await db.refresh(user)

    return user


async def require_user(user: Optional[User] = Depends(get_current_user)) -> User:
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    if user.is_blocked:
        raise HTTPException(status_code=403, detail="Ваш доступ заблокирован старостой")
    return user


async def require_member(user: User = Depends(require_user)) -> User:
    if user.is_guest:
        raise HTTPException(status_code=403, detail="В режиме гостя доступно только чтение")
    return user


async def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Доступно только старосте")
    return user


async def require_attendance_editor(user: User = Depends(require_user)) -> User:
    eff = get_effective_role(user)
    if eff not in ("admin", "deputy"):
        raise HTTPException(status_code=403, detail="Доступно только старосте или его заму")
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
        res = await session.execute(select(User).where(User.telegram_id == tg_user.id))
        user = res.scalar_one_or_none()
        display_name = tg_user.full_name or f"Студент {tg_user.id}"

        if not user:
            user = User(
                telegram_id=tg_user.id,
                full_name=display_name,
                username=tg_user.username,
                role="student",
                notify_enabled=True,
                profile_completed=False,
                is_active=True
            )
            session.add(user)
            await session.commit()
        else:
            # ВАЖНО: не перезаписываем full_name, если профиль уже заполнен!
            user.username = tg_user.username
            user.is_active = True
            if not user.profile_completed:
                user.full_name = display_name
            await session.commit()

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📱 Открыть приложение", web_app=WebAppInfo(url=WEBAPP_URL))],
            [InlineKeyboardButton(text="🔔 Уведомления: Вкл/Выкл", callback_data="toggle_notifications")]
        ]
    )

    greeting = (
        f"👋 Привет, {tg_user.first_name}!\n\n"
        f"Добро пожаловать в систему «Староста» группы 🏛 <b>{GROUP_NAME}</b>.\n\n"
        f"Нажми кнопку ниже, чтобы открыть приложение 👇"
    )
    await message.answer(greeting, parse_mode="HTML", reply_markup=keyboard)


@dp.callback_query(F.data == "toggle_notifications")
async def handle_toggle_callback(callback: types.CallbackQuery):
    async with async_session() as session:
        res = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = res.scalar_one_or_none()
        if user:
            user.notify_enabled = not user.notify_enabled
            await session.commit()
            s = "включены 🔔" if user.notify_enabled else "отключены 🔕"
            await callback.answer(f"Уведомления {s}", show_alert=True)
        else:
            await callback.answer("Сначала напишите /start", show_alert=True)


@dp.message(Command("notify"))
async def handle_notify_toggle(message: types.Message):
    async with async_session() as session:
        res = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = res.scalar_one_or_none()
        if not user:
            await message.answer("Сначала запусти /start.")
            return
        user.notify_enabled = not user.notify_enabled
        await session.commit()
        state = "включены 🔔" if user.notify_enabled else "выключены 🔕"
        await message.answer(f"Уведомления {state}.")


# ==========================================
# 4. РАССЫЛКИ И УВЕДОМЛЕНИЯ
# ==========================================
async def broadcast_notification(text_msg: str):
    if not bot:
        return
    try:
        async with async_session() as session:
            stmt = select(User.telegram_id).where(
                User.notify_enabled == True,
                User.is_blocked == False,
                User.is_guest == False,
                User.telegram_id > 0
            )
            telegram_ids = (await session.execute(stmt)).scalars().all()

        for tg_id in telegram_ids:
            try:
                await bot.send_message(chat_id=tg_id, text=text_msg, parse_mode="HTML")
                await asyncio.sleep(0.05)
            except Exception:
                pass
    except Exception as e:
        logger.error(f"Ошибка broadcast: {e}")


async def notify_admins(text_msg: str):
    if not bot:
        return
    try:
        async with async_session() as session:
            stmt = select(User.telegram_id).where(User.role == "admin", User.telegram_id > 0)
            admin_ids = (await session.execute(stmt)).scalars().all()
        for aid in admin_ids:
            try:
                await bot.send_message(chat_id=aid, text=text_msg, parse_mode="HTML")
            except Exception:
                pass
    except Exception:
        pass


# ==========================================
# 5. СИНХРОНИЗАЦИЯ РАСПИСАНИЯ КФУ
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
    for s in (await db.execute(select(Subject))).scalars():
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
        existing = (await db.execute(stmt)).scalar_one_or_none()
        l_type = lesson.get("lesson_type", "")

        if existing:
            existing.time_end = lesson["time_end"]
            existing.room = lesson["room"]
            existing.lesson_type = l_type
            updated += 1
        else:
            db.add(Schedule(
                subject_id=subject_id,
                date=lesson["date"],
                time_start=lesson["time_start"],
                time_end=lesson["time_end"],
                room=lesson["room"],
                lesson_type=l_type,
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
# 6. LIFESPAN И МИГРАЦИИ
# ==========================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        migrations = [
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_completed BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_guest BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_blocked BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS deputy_until TIMESTAMP NULL",
            "ALTER TABLE schedule ADD COLUMN IF NOT EXISTS lesson_type VARCHAR(20) NOT NULL DEFAULT ''",
        ]
        for sql_stmt in migrations:
            try:
                await conn.execute(text(sql_stmt))
            except Exception:
                # SQLite fallback без IF NOT EXISTS
                try:
                    await conn.execute(text(sql_stmt.replace(" IF NOT EXISTS", "")))
                except Exception:
                    pass

    bot_task = None
    stop_polling_event = asyncio.Event()

    async def polling_loop():
        while not stop_polling_event.is_set():
            try:
                await dp.start_polling(bot, handle_signals=False)
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.error(f"Ошибка polling: {e!r}")
            if stop_polling_event.is_set():
                break
            await asyncio.sleep(5)

    if bot:
        bot_task = asyncio.create_task(polling_loop())

    async def kfu_daily_sync():
        await asyncio.sleep(5)
        while True:
            try:
                async with async_session() as session:
                    await run_kfu_sync(session)
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.warning(f"Авто-КФУ sync пропущен: {e}")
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


app = FastAPI(title=f"Староста API - {GROUP_NAME}", version="2.0.0", lifespan=lifespan)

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


# ==========================================
# 7. PYDANTIC СХЕМЫ
# ==========================================
class ProfileUpdateRequest(BaseModel):
    full_name: str


class BulkImportRequest(BaseModel):
    lines: str


class UserAdminUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    is_blocked: Optional[bool] = None
    deputy_hours: Optional[int] = None  # 0 = снять зама, >0 = назначить на N часов


class ResolveAuthRequest(BaseModel):
    action: str  # approve_link | approve_new | guest | block
    target_user_id: Optional[int] = None
    full_name: Optional[str] = None


class SubjectCreate(BaseModel):
    name: str


class ScheduleCreate(BaseModel):
    subject_id: int
    date: str
    time_start: str
    time_end: str
    room: str
    lesson_type: str = ""
    homework_text: Optional[str] = None
    notify: bool = False


class ScheduleUpdate(BaseModel):
    subject_id: Optional[int] = None
    date: Optional[str] = None
    time_start: Optional[str] = None
    time_end: Optional[str] = None
    room: Optional[str] = None
    lesson_type: Optional[str] = None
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
# 8. API ЭНДПОИНТЫ (AUTH, ПРОФИЛЬ, ЗАЯВКИ)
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


def serialize_user(u: User) -> Dict[str, Any]:
    eff = get_effective_role(u)
    return {
        "id": u.id,
        "telegram_id": u.telegram_id,
        "full_name": u.full_name,
        "username": u.username,
        "role": u.role,
        "effective_role": eff,
        "notify_enabled": u.notify_enabled,
        "profile_completed": bool(u.profile_completed),
        "is_active": bool(u.is_active),
        "is_guest": bool(u.is_guest),
        "is_blocked": bool(u.is_blocked),
        "deputy_until": u.deputy_until.isoformat() if u.deputy_until else None,
    }


@app.get("/api/auth/me")
async def get_me(user: Optional[User] = Depends(get_current_user)):
    if not user:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": serialize_user(user)}


@app.post("/api/auth/set-profile")
async def set_profile(
    payload: ProfileUpdateRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    entered = " ".join(payload.full_name.strip().split())
    if len(entered) < 2:
        raise HTTPException(status_code=400, detail="Введите корректное ФИО")

    # Если студент уже привязан к группе и просто редактирует имя в своём личном кабинете
    if user.profile_completed and not user.is_guest:
        user.full_name = entered
        await db.commit()
        await db.refresh(user)
        return {"status": "matched", "user": serialize_user(user)}

    # Ищем совпадение в предварительно загруженном списке группы
    stmt = select(User).where(
        User.is_guest == False,
        User.is_blocked == False,
        User.id != user.id
    )
    candidates = (await db.execute(stmt)).scalars().all()

    best_candidate = None
    best_score = 0.0
    for cand in candidates:
        # Проверяем совпадение только среди реальных/предсозданных студентов (или тех, у кого profile_completed=True)
        if not cand.profile_completed:
            continue
        sc = match_fio_score(entered, cand.full_name)
        if sc > best_score:
            best_score = sc
            best_candidate = cand

    if best_candidate and best_score >= 0.75:
        # Проверка анти-дубля: если это ФИО уже привязано к другому реальному Telegram ID
        if best_candidate.telegram_id > 0 and best_candidate.telegram_id != user.telegram_id:
            raise HTTPException(
                status_code=409,
                detail=f"ФИО «{best_candidate.full_name}» уже занято другим аккаунтом (@{best_candidate.username or 'скрыт'}). Обратитесь к старосте."
            )

        # Связываем текущий Telegram-аккаунт с найденным профилем из списка группы
        old_tg_id = user.telegram_id
        old_username = user.username
        old_notify = user.notify_enabled

        if best_candidate.id != user.id:
            await db.delete(user)
            await db.flush()
            best_candidate.telegram_id = old_tg_id
            best_candidate.username = old_username
            best_candidate.notify_enabled = old_notify

        best_candidate.is_active = True
        best_candidate.is_guest = False
        best_candidate.profile_completed = True
        await db.commit()
        await db.refresh(best_candidate)
        return {
            "status": "matched",
            "message": f"Вы авторизованы как {best_candidate.full_name}",
            "user": serialize_user(best_candidate)
        }

    # Если совпадение не найдено — создаём заявку старосте (если ещё не создана pending)
    existing_req = (await db.execute(
        select(AuthRequest).where(
            AuthRequest.telegram_id == user.telegram_id,
            AuthRequest.status == "pending"
        )
    )).scalar_one_or_none()

    if existing_req:
        existing_req.entered_fio = entered
        existing_req.username = user.username
    else:
        db.add(AuthRequest(
            telegram_id=user.telegram_id,
            username=user.username,
            tg_name=user.full_name,
            entered_fio=entered,
            status="pending"
        ))
    await db.commit()

    uname_str = f"@{user.username}" if user.username else f"ID {user.telegram_id}"
    background_tasks.add_task(
        notify_admins,
        f"🔔 <b>Заявка на вход в группу ({GROUP_NAME})</b>\n"
        f"Пользователь: {uname_str}\n"
        f"Ввёл ФИО: <b>{entered}</b>\n\n"
        f"Зайдите во вкладку «Заявки» в приложении, чтобы подтвердить или оставить в гостях."
    )

    return {
        "status": "not_found",
        "message": f"Вы не состоите в списке группы {GROUP_NAME}. Заявка отправлена старосте — пока вы можете зайти в режиме гостя."
    }


@app.post("/api/auth/enter-guest")
async def enter_guest(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    user.is_guest = True
    user.profile_completed = True
    user.is_active = True
    user.role = "student"
    await db.commit()
    await db.refresh(user)
    return {"status": "ok", "user": serialize_user(user)}


@app.post("/api/auth/admin-login")
async def admin_login(
    payload: AdminLoginRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    if payload.password.strip() != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Неверный пароль старосты")
    user.role = "admin"
    user.is_guest = False
    user.is_active = True
    user.profile_completed = True
    await db.commit()
    await db.refresh(user)
    return {"status": "ok", "role": "admin", "user": serialize_user(user)}


@app.post("/api/auth/admin-logout")
async def admin_logout(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db)
):
    user.role = "student"
    await db.commit()
    await db.refresh(user)
    return {"status": "ok", "role": "student", "user": serialize_user(user)}


# --- УПРАВЛЕНИЕ СТУДЕНТАМИ, ЗАЯВКАМИ, ЧС, ЗАМОМ (СТАРОСТА) ---
@app.get("/api/users")
async def list_users(
    include_blocked: bool = False,
    admin: User = Depends(require_attendance_editor),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(User).where(User.is_guest == False)
    if not include_blocked:
        stmt = stmt.where(User.is_blocked == False)
    stmt = stmt.order_by(User.full_name.asc())
    users = (await db.execute(stmt)).scalars().all()
    return [serialize_user(u) for u in users]


@app.post("/api/users/manual")
async def add_manual_student(
    payload: ProfileUpdateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    fio = " ".join(payload.full_name.strip().split())
    if len(fio) < 2:
        raise HTTPException(status_code=400, detail="Введите ФИО студента")
    synthetic_tg_id = -int(uuid.uuid4().int % 1_000_000_000)
    new_user = User(
        telegram_id=synthetic_tg_id,
        full_name=fio,
        role="student",
        notify_enabled=False,
        profile_completed=True,
        is_active=False,
        is_guest=False,
        is_blocked=False
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return {"status": "ok", "user": serialize_user(new_user)}


@app.post("/api/users/import")
async def bulk_import_students(
    payload: BulkImportRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    lines = [" ".join(line.strip().split()) for line in payload.lines.splitlines() if line.strip()]
    existing = {norm_fio(u.full_name) for u in (await db.execute(select(User))).scalars().all()}
    added = 0
    for fio in lines:
        if len(fio) < 2 or norm_fio(fio) in existing:
            continue
        synthetic_tg_id = -int(uuid.uuid4().int % 1_000_000_000)
        db.add(User(
            telegram_id=synthetic_tg_id,
            full_name=fio,
            role="student",
            notify_enabled=False,
            profile_completed=True,
            is_active=False,
            is_guest=False,
            is_blocked=False
        ))
        existing.add(norm_fio(fio))
        added += 1
    await db.commit()
    return {"status": "ok", "added": added}


@app.patch("/api/users/{user_id}")
async def update_student_admin(
    user_id: int,
    payload: UserAdminUpdateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Студент не найден")

    if payload.full_name is not None and len(payload.full_name.strip()) >= 2:
        target.full_name = " ".join(payload.full_name.strip().split())
        target.profile_completed = True
    if payload.is_blocked is not None:
        if target.id == admin.id and payload.is_blocked:
            raise HTTPException(status_code=400, detail="Нельзя заблокировать самого себя")
        target.is_blocked = payload.is_blocked
    if payload.deputy_hours is not None:
        if payload.deputy_hours <= 0:
            target.deputy_until = None
        else:
            target.deputy_until = datetime.utcnow() + timedelta(hours=payload.deputy_hours)

    await db.commit()
    await db.refresh(target)
    return {"status": "ok", "user": serialize_user(target)}


@app.delete("/api/users/{user_id}")
async def delete_student(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Студент не найден")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="Нельзя удалить самого себя")
    await db.delete(target)
    await db.commit()
    return {"status": "ok"}


@app.get("/api/auth-requests")
async def list_auth_requests(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(AuthRequest).where(AuthRequest.status == "pending").order_by(AuthRequest.created_at.desc())
    reqs = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "telegram_id": r.telegram_id,
            "username": r.username,
            "tg_name": r.tg_name,
            "entered_fio": r.entered_fio,
            "status": r.status,
            "created_at": r.created_at.isoformat()
        }
        for r in reqs
    ]


@app.post("/api/auth-requests/{req_id}/resolve")
async def resolve_auth_request(
    req_id: int,
    payload: ResolveAuthRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    req_obj = (await db.execute(select(AuthRequest).where(AuthRequest.id == req_id))).scalar_one_or_none()
    if not req_obj:
        raise HTTPException(status_code=404, detail="Заявка не найдена")

    requester = (await db.execute(select(User).where(User.telegram_id == req_obj.telegram_id))).scalar_one_or_none()

    if payload.action == "approve_link" and payload.target_user_id:
        target = (await db.execute(select(User).where(User.id == payload.target_user_id))).scalar_one_or_none()
        if not target:
            raise HTTPException(status_code=404, detail="Профиль из списка не найден")
        if requester and requester.id != target.id:
            await db.delete(requester)
            await db.flush()
        target.telegram_id = req_obj.telegram_id
        target.username = req_obj.username
        target.is_active = True
        target.is_guest = False
        target.is_blocked = False
        target.profile_completed = True
        if payload.full_name and len(payload.full_name.strip()) >= 2:
            target.full_name = " ".join(payload.full_name.strip().split())
        req_obj.status = "approved"
    elif payload.action == "approve_new":
        fio = " ".join((payload.full_name or req_obj.entered_fio).strip().split())
        if not requester:
            requester = User(telegram_id=req_obj.telegram_id, full_name=fio, username=req_obj.username)
            db.add(requester)
        requester.full_name = fio
        requester.is_active = True
        requester.is_guest = False
        requester.is_blocked = False
        requester.profile_completed = True
        req_obj.status = "approved"
    elif payload.action == "guest":
        if requester:
            requester.is_guest = True
            requester.profile_completed = True
            requester.is_active = True
        req_obj.status = "guest"
    elif payload.action == "block":
        if requester:
            requester.is_blocked = True
        req_obj.status = "blocked"
    else:
        raise HTTPException(status_code=400, detail="Неизвестное действие")

    await db.commit()
    return {"status": "ok"}


@app.patch("/api/users/toggle-notify")
async def toggle_my_notify(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    user.notify_enabled = not user.notify_enabled
    await db.commit()
    return {"notify_enabled": user.notify_enabled}


# --- ПРЕДМЕТЫ ---
@app.get("/api/subjects")
async def list_subjects(db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(Subject).order_by(Subject.name.asc()))).scalars().all()


@app.post("/api/subjects")
async def create_subject(payload: SubjectCreate, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Название не может быть пустым")
    exists = (await db.execute(select(Subject).where(Subject.name == name))).scalar_one_or_none()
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
    date_val: Optional[str] = Query(None, alias="date"),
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
    rows = (await db.execute(stmt)).all()

    items = []
    for sched, subj_name in rows:
        my_status = None
        if user and not user.is_guest:
            my_status = (await db.execute(
                select(Attendance.status).where(Attendance.schedule_id == sched.id, Attendance.user_id == user.id)
            )).scalar_one_or_none()

        mat_count = (await db.execute(select(func.count(Material.id)).where(Material.schedule_id == sched.id))).scalar_one()

        items.append({
            "id": sched.id,
            "subject_id": sched.subject_id,
            "subject_name": subj_name,
            "date": sched.date,
            "time_start": sched.time_start,
            "time_end": sched.time_end,
            "room": sched.room,
            "lesson_type": sched.lesson_type or "",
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
    subject = (await db.execute(select(Subject).where(Subject.id == payload.subject_id))).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=404, detail="Предмет не найден")

    schedule = Schedule(
        subject_id=payload.subject_id,
        date=payload.date,
        time_start=payload.time_start,
        time_end=payload.time_end,
        room=payload.room,
        lesson_type=payload.lesson_type,
        homework_text=payload.homework_text
    )
    db.add(schedule)
    await db.commit()
    await db.refresh(schedule)

    if payload.notify:
        msg = (
            f"📅 <b>Новая пара в расписании ({GROUP_NAME})!</b>\n\n"
            f"📚 <b>Предмет:</b> {subject.name} {f'[{payload.lesson_type}]' if payload.lesson_type else ''}\n"
            f"🗓 <b>Дата:</b> {payload.date} ({payload.time_start} - {payload.time_end})\n"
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
    schedule = (await db.execute(select(Schedule).where(Schedule.id == schedule_id))).scalar_one_or_none()
    if not schedule:
        raise HTTPException(status_code=404, detail="Пара не найдена")

    for field in ("subject_id", "date", "time_start", "time_end", "room", "lesson_type", "homework_text"):
        val = getattr(payload, field)
        if val is not None:
            setattr(schedule, field, val)

    await db.commit()
    await db.refresh(schedule)

    subject_name = (await db.execute(select(Subject.name).where(Subject.id == schedule.subject_id))).scalar_one_or_none() or "Предмет"

    if payload.notify:
        msg = (
            f"📢 <b>Изменение в расписании ({GROUP_NAME})!</b>\n\n"
            f"📚 <b>Предмет:</b> {subject_name}\n"
            f"🗓 <b>Дата:</b> {schedule.date} ({schedule.time_start} - {schedule.time_end})\n"
            f"🚪 <b>Аудитория:</b> {schedule.room}\n"
            f"📝 <b>ДЗ:</b> {schedule.homework_text or 'Не задано'}"
        )
        background_tasks.add_task(broadcast_notification, msg)

    return {"status": "ok", "schedule_id": schedule_id}


@app.delete("/api/schedule/{schedule_id}")
async def delete_schedule(schedule_id: int, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(Schedule).where(Schedule.id == schedule_id))
    await db.commit()
    return {"status": "ok"}


@app.post("/api/schedule/sync-kfu")
async def sync_schedule_from_kfu(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    try:
        return await run_kfu_sync(db)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Не удалось загрузить расписание с cfuv.ru: {e}")


# --- ПОСЕЩАЕМОСТЬ И ЛИЧНЫЙ АУДИТ СТУДЕНТА ---
@app.post("/api/attendance/quick")
async def quick_attendance(
    payload: QuickAttendanceRequest,
    user: User = Depends(require_member),
    db: AsyncSession = Depends(get_db)
):
    if payload.status not in {"present", "late", "absent", "excused", "unknown"}:
        raise HTTPException(status_code=400, detail="Недопустимый статус")

    sched = (await db.execute(select(Schedule).where(Schedule.id == payload.schedule_id))).scalar_one_or_none()
    if not sched:
        raise HTTPException(status_code=404, detail="Пара не найдена")

    att = (await db.execute(
        select(Attendance).where(Attendance.schedule_id == payload.schedule_id, Attendance.user_id == user.id)
    )).scalar_one_or_none()

    if not att:
        db.add(Attendance(schedule_id=payload.schedule_id, user_id=user.id, status=payload.status))
    else:
        att.status = payload.status
    await db.commit()
    return {"status": "ok", "attendance_status": payload.status}


@app.get("/api/attendance/my-audit")
async def get_my_audit(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    """Личный расширенный аудит посещаемости студента (диаграммы, предметы, стрик)"""
    if user.is_guest:
        return {
            "is_guest": True,
            "summary": {"present": 0, "late": 0, "absent": 0, "excused": 0, "total": 0, "percent": 0.0, "streak": 0},
            "by_subject": [],
            "recent": []
        }

    stmt = (
        select(Attendance, Schedule, Subject.name.label("subject_name"))
        .join(Schedule, Attendance.schedule_id == Schedule.id)
        .join(Subject, Schedule.subject_id == Subject.id)
        .where(Attendance.user_id == user.id)
        .order_by(Schedule.date.desc(), Schedule.time_start.desc())
    )
    rows = (await db.execute(stmt)).all()

    p_cnt = l_cnt = a_cnt = e_cnt = 0
    subj_map: Dict[str, Dict[str, Any]] = {}
    recent = []

    for att, sched, subj_name in rows:
        st = att.status
        if st == "unknown":
            continue
        if st == "present":
            p_cnt += 1
        elif st == "late":
            l_cnt += 1
        elif st == "absent":
            a_cnt += 1
        elif st == "excused":
            e_cnt += 1

        if subj_name not in subj_map:
            subj_map[subj_name] = {"subject": subj_name, "present": 0, "late": 0, "absent": 0, "excused": 0, "total": 0}
        subj_map[subj_name][st] = subj_map[subj_name].get(st, 0) + 1
        subj_map[subj_name]["total"] += 1

        if len(recent) < 15:
            recent.append({
                "date": sched.date,
                "time_start": sched.time_start,
                "subject": subj_name,
                "lesson_type": sched.lesson_type or "",
                "status": st
            })

    total = p_cnt + l_cnt + a_cnt + e_cnt
    percent = round(((p_cnt + l_cnt) / total) * 100, 1) if total > 0 else 0.0

    # Серия без прогулов (streak) с самых последних отмеченных пар
    streak = 0
    for att, _, _ in rows:
        if att.status in ("present", "late"):
            streak += 1
        elif att.status == "absent":
            break

    by_subject = []
    for item in subj_map.values():
        t = item["total"]
        item["percent"] = round(((item["present"] + item["late"]) / t) * 100, 1) if t > 0 else 0.0
        by_subject.append(item)
    by_subject.sort(key=lambda x: (-x["percent"], -x["total"]))

    best_subject = by_subject[0]["subject"] if by_subject else None
    risk_subject = sorted(by_subject, key=lambda x: (-x["absent"], x["percent"]))[0]["subject"] if by_subject and any(x["absent"] > 0 for x in by_subject) else None

    return {
        "is_guest": False,
        "summary": {
            "present": p_cnt,
            "late": l_cnt,
            "absent": a_cnt,
            "excused": e_cnt,
            "total": total,
            "percent": percent,
            "streak": streak,
            "best_subject": best_subject,
            "risk_subject": risk_subject
        },
        "by_subject": by_subject,
        "recent": recent
    }


@app.get("/api/attendance/journal")
async def get_journal(
    date_val: Optional[str] = Query(None, alias="date"),
    editor: User = Depends(require_attendance_editor),
    db: AsyncSession = Depends(get_db)
):
    """Журнал всей группы (доступен ТОЛЬКО старосте и временному заму)"""
    students = (await db.execute(
        select(User).where(User.is_guest == False, User.is_blocked == False).order_by(User.full_name.asc())
    )).scalars().all()

    target_date = date_val or date.today().isoformat()
    scheds = (await db.execute(
        select(Schedule, Subject.name.label("subject_name"))
        .join(Subject, Schedule.subject_id == Subject.id)
        .where(Schedule.date == target_date)
        .order_by(Schedule.time_start.asc())
    )).all()

    result_pairs = []
    for sched, subj_name in scheds:
        atts = {a.user_id: a.status for a in (await db.execute(select(Attendance).where(Attendance.schedule_id == sched.id))).scalars().all()}
        student_list = [
            {
                "user_id": s.id,
                "full_name": s.full_name,
                "username": s.username,
                "is_active": s.is_active,
                "effective_role": get_effective_role(s),
                "deputy_until": s.deputy_until.isoformat() if s.deputy_until else None,
                "status": atts.get(s.id, "unknown")
            }
            for s in students
        ]
        result_pairs.append({
            "schedule_id": sched.id,
            "subject_name": subj_name,
            "lesson_type": sched.lesson_type or "",
            "time_start": sched.time_start,
            "time_end": sched.time_end,
            "room": sched.room,
            "students": student_list
        })

    return {"date": target_date, "pairs": result_pairs}


@app.put("/api/attendance/journal")
async def update_journal(
    items: List[BulkAttendanceItem],
    editor: User = Depends(require_attendance_editor),
    db: AsyncSession = Depends(get_db)
):
    for item in items:
        att = (await db.execute(
            select(Attendance).where(Attendance.schedule_id == item.schedule_id, Attendance.user_id == item.user_id)
        )).scalar_one_or_none()
        if not att:
            db.add(Attendance(schedule_id=item.schedule_id, user_id=item.user_id, status=item.status))
        else:
            att.status = item.status
    await db.commit()
    return {"status": "ok", "updated_count": len(items)}


@app.get("/api/attendance/stats")
async def get_attendance_stats(
    threshold: int = Query(5),
    editor: User = Depends(require_attendance_editor),
    db: AsyncSession = Depends(get_db)
):
    users = (await db.execute(
        select(User).where(User.is_guest == False, User.is_blocked == False).order_by(User.full_name.asc())
    )).scalars().all()
    total_pairs_count = (await db.execute(select(func.count(Schedule.id)))).scalar_one()

    stats_list = []
    for u in users:
        statuses = (await db.execute(select(Attendance.status).where(Attendance.user_id == u.id))).scalars().all()
        present_cnt = statuses.count("present")
        late_cnt = statuses.count("late")
        absent_cnt = statuses.count("absent")
        excused_cnt = statuses.count("excused")
        marked_total = len([s for s in statuses if s != "unknown"])
        pct = round(((present_cnt + late_cnt) / marked_total) * 100, 1) if marked_total > 0 else 0.0

        stats_list.append({
            "user_id": u.id,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "present_count": present_cnt,
            "late_count": late_cnt,
            "absent_count": absent_cnt,
            "excused_count": excused_cnt,
            "marked_pairs": marked_total,
            "attendance_percent": pct,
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
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    admin: User = Depends(require_attendance_editor),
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
        left=Side(style='thin', color='D9D9D9'), right=Side(style='thin', color='D9D9D9'),
        top=Side(style='thin', color='D9D9D9'), bottom=Side(style='thin', color='D9D9D9')
    )

    ws.merge_cells("A1:G1")
    ws["A1"] = f"Журнал посещаемости группы {GROUP_NAME}"
    ws["A1"].font = title_font
    ws["A2"] = f"Сформирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}"

    sched_query = select(Schedule, Subject.name.label("subject_name")).join(Subject, Schedule.subject_id == Subject.id)
    if date_from:
        sched_query = sched_query.where(Schedule.date >= date_from)
    if date_to:
        sched_query = sched_query.where(Schedule.date <= date_to)
    schedules_data = (await db.execute(sched_query.order_by(Schedule.date.asc(), Schedule.time_start.asc()))).all()
    students = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False).order_by(User.full_name.asc()))).scalars().all()

    start_row = 4
    ws.cell(row=start_row, column=1, value="№").font = header_font
    ws.cell(row=start_row, column=1).fill = header_fill
    ws.cell(row=start_row, column=2, value="ФИО Студента").font = header_font
    ws.cell(row=start_row, column=2).fill = header_fill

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

    for h in ["Присутствовал", "Опоздал", "Пропущено", "Уважительная", "% Посещ."]:
        c = ws.cell(row=start_row, column=col_idx, value=h)
        c.font = header_font
        c.fill = header_fill
        col_idx += 1

    curr_row = start_row + 1
    for idx, student in enumerate(students, start=1):
        ws.cell(row=curr_row, column=1, value=idx).alignment = Alignment(horizontal="center")
        ws.cell(row=curr_row, column=2, value=student.full_name)
        atts = {a.schedule_id: a.status for a in (await db.execute(select(Attendance).where(Attendance.user_id == student.id))).scalars().all()}
        p_cnt = l_cnt = a_cnt = e_cnt = 0

        for sched, _ in schedules_data:
            cell = ws.cell(row=curr_row, column=pair_cols[sched.id])
            cell.alignment = Alignment(horizontal="center", vertical="center")
            st = atts.get(sched.id, "unknown")
            if st == "present":
                cell.value, cell.fill = "П", green_fill
                p_cnt += 1
            elif st == "late":
                cell.value, cell.fill = "О", yellow_fill
                l_cnt += 1
            elif st == "absent":
                cell.value, cell.fill = "Н", red_fill
                a_cnt += 1
            elif st == "excused":
                cell.value, cell.fill = "У", blue_fill
                e_cnt += 1
            else:
                cell.value = "-"

        total_marked = p_cnt + l_cnt + a_cnt + e_cnt
        pct = round(((p_cnt + l_cnt) / total_marked * 100), 1) if total_marked > 0 else 0.0
        sum_col = len(schedules_data) + 3
        for offset, val in enumerate([p_cnt, l_cnt, a_cnt, e_cnt, f"{pct}%"]):
            ws.cell(row=curr_row, column=sum_col + offset, value=val).alignment = Alignment(horizontal="center")
        for c in range(1, sum_col + 5):
            ws.cell(row=curr_row, column=c).border = thin_border
        curr_row += 1

    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 30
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


# --- БАЗА ЗНАНИЙ (В ТОМ ЧИСЛЕ МУЛЬТИЗАГРУЗКА) ---
VALID_CATEGORIES = ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]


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

    rows = (await db.execute(stmt.order_by(Material.created_at.desc()))).all()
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


@app.post("/api/materials/upload-batch")
async def upload_materials_batch(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    title_prefix: str = Form(""),
    category: str = Form("Конспект"),
    subject_id: int = Form(...),
    schedule_id: Optional[int] = Form(None),
    notify: bool = Form(False),
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    if category not in VALID_CATEGORIES:
        category = "Другое"
    subject = (await db.execute(select(Subject).where(Subject.id == subject_id))).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=404, detail="Предмет не найден")

    uploaded_titles = []
    for file in files:
        safe_filename = f"{uuid.uuid4().hex[:10]}_{file.filename}"
        disk_path = UPLOAD_DIR / safe_filename
        contents = await file.read()
        with open(disk_path, "wb") as f:
            f.write(contents)

        clean_title = f"{title_prefix.strip()} — {file.filename}" if title_prefix.strip() and len(files) > 1 else (title_prefix.strip() or file.filename)
        db.add(Material(
            subject_id=subject_id,
            schedule_id=schedule_id,
            category=category,
            title=clean_title,
            file_path=f"/uploads/{safe_filename}",
            uploaded_by=user.id,
            created_at=datetime.utcnow()
        ))
        uploaded_titles.append(clean_title)

    await db.commit()

    if notify and uploaded_titles:
        files_text = "\n".join(f"• {t}" for t in uploaded_titles[:10])
        if len(uploaded_titles) > 10:
            files_text += f"\n...и ещё {len(uploaded_titles) - 10} шт."
        msg = (
            f"📁 <b>Новые материалы ({GROUP_NAME})!</b>\n\n"
            f"📚 <b>Предмет:</b> {subject.name}\n"
            f"🏷 <b>Категория:</b> {category}\n"
            f"📄 <b>Файлы ({len(uploaded_titles)} шт.):</b>\n{files_text}\n\n"
            f"Доступно в приложении в разделе «База знаний» 📱"
        )
        background_tasks.add_task(broadcast_notification, msg)

    return {"status": "ok", "count": len(uploaded_titles), "titles": uploaded_titles}


@app.delete("/api/materials/{material_id}")
async def delete_material(material_id: int, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat:
        raise HTTPException(status_code=404, detail="Материал не найден")
    try:
        target = UPLOAD_DIR / Path(mat.file_path).name
        if target.exists():
            target.unlink()
    except Exception:
        pass
    await db.delete(mat)
    await db.commit()
    return {"status": "ok"}


# ==========================================
# 9. SPA FALLBACK И ЗАПУСК
# ==========================================
@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    f = FRONTEND_DIST / "favicon.svg"
    return FileResponse(str(f), media_type="image/svg+xml") if f.exists() else JSONResponse({"error": "not found"}, status_code=404)


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("uploads/"):
        raise HTTPException(status_code=404, detail="Not found")
    if FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX), media_type="text/html")
    return HTMLResponse(content="<h1>Frontend не собран</h1>", status_code=503)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)