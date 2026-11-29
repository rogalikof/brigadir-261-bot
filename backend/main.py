import os
import re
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
from urllib.parse import parse_qsl, quote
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
STORAGE_CHAT_ID = os.getenv("STORAGE_CHAT_ID", "").strip()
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
    DateTime, ForeignKey, UniqueConstraint, select, func, delete, text, LargeBinary
)

from fastapi import (
    FastAPI, Depends, HTTPException, Query, UploadFile,
    File, Form, Header, BackgroundTasks
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse, HTMLResponse
from pydantic import BaseModel

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, BufferedInputFile
from aiogram.client.session.aiohttp import AiohttpSession

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    username = Column(String(255), nullable=True)
    role = Column(String(50), default="student", nullable=False)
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
    status = Column(String(30), default="pending", nullable=False)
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
    lesson_type = Column(String(20), nullable=False, default="")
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
    is_locked = Column(Boolean, default=False, nullable=False)
    __table_args__ = (UniqueConstraint("schedule_id", "user_id", name="uq_schedule_user_attendance"),)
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
    file_data = Column(LargeBinary, nullable=True)
    mime_type = Column(String(120), nullable=True)
    original_name = Column(String(255), nullable=True)
    telegram_file_id = Column(String(255), nullable=True)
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


def norm_fio(text_val: str) -> str:
    return " ".join((text_val or "").lower().replace("ё", "е").split())


def clean_fio_line(line: str) -> str:
    cleaned = re.sub(r'^\s*\d+\s*[.)\-:]\s*', '', line or '')
    return " ".join(cleaned.strip().split())


def match_fio_score(entered: str, candidate: str) -> float:
    e_norm, c_norm = norm_fio(entered), norm_fio(candidate)
    if not e_norm or not c_norm: return 0.0
    if e_norm == c_norm: return 1.0
    e_tokens, c_tokens = e_norm.split(), c_norm.split()
    if len(e_tokens) <= len(c_tokens):
        matched_scores, used = [], set()
        for et in e_tokens:
            best, best_idx = 0.0, -1
            for idx, ct in enumerate(c_tokens):
                if idx in used: continue
                sc = 1.0 if ct == et else (0.92 if len(et) >= 3 and ct.startswith(et) else SequenceMatcher(None, et, ct).ratio())
                if sc > best: best, best_idx = sc, idx
            if best_idx >= 0 and best >= 0.76:
                used.add(best_idx); matched_scores.append(best)
        if len(matched_scores) == len(e_tokens):
            return sum(matched_scores) / len(matched_scores)
    return SequenceMatcher(None, e_norm, c_norm).ratio()


def get_effective_role(user: User) -> str:
    if user.is_blocked: return "blocked"
    if user.role == "admin": return "admin"
    if user.deputy_until and user.deputy_until > datetime.utcnow(): return "deputy"
    if user.is_guest: return "guest"
    return "student"


def validate_telegram_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    if not init_data or not bot_token: return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash: return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated_hash, received_hash): return None
        user_raw = parsed.get("user")
        return json.loads(user_raw) if user_raw else parsed
    except Exception: return None


async def get_current_user(
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    x_dev_telegram_id: Optional[int] = Header(None, alias="X-Dev-Telegram-Id"),
    db: AsyncSession = Depends(get_db)
) -> Optional[User]:
    telegram_id, first_name, last_name, username = None, "", "", None
    if x_telegram_init_data:
        user_info = validate_telegram_init_data(x_telegram_init_data, BOT_TOKEN)
        if user_info and "id" in user_info:
            telegram_id = user_info["id"]
            first_name, last_name, username = user_info.get("first_name", ""), user_info.get("last_name", ""), user_info.get("username")
    elif x_dev_telegram_id:
        telegram_id, first_name, last_name = x_dev_telegram_id, "Студент", "Тест"
    else:
        telegram_id, first_name, last_name = 100000002, "Алексей", "Петров"

    if not telegram_id: return None
    user = (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
    full_name = f"{first_name} {last_name}".strip() or f"User_{telegram_id}"

    if not user:
        user = User(telegram_id=telegram_id, full_name=full_name, username=username, role="student", notify_enabled=True, profile_completed=False, is_active=True)
        db.add(user); await db.commit(); await db.refresh(user)
    else:
        changed = False
        if username and user.username != username: user.username = username; changed = True
        if not user.is_active: user.is_active = True; changed = True
        if changed: await db.commit(); await db.refresh(user)
    return user


async def require_user(user: Optional[User] = Depends(get_current_user)) -> User:
    if not user: raise HTTPException(status_code=401, detail="Необходима авторизация")
    if user.is_blocked: raise HTTPException(status_code=403, detail="Ваш доступ заблокирован старостой")
    return user


async def require_member(user: User = Depends(require_user)) -> User:
    if user.is_guest: raise HTTPException(status_code=403, detail="В режиме гостя доступно только чтение")
    return user


async def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != "admin": raise HTTPException(status_code=403, detail="Доступно только старосте")
    return user


async def require_attendance_editor(user: User = Depends(require_user)) -> User:
    if get_effective_role(user) not in ("admin", "deputy"): raise HTTPException(status_code=403, detail="Доступно только старосте или его заму")
    return user


TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY", os.getenv("HTTPS_PROXY", "")).strip()


def create_bot() -> Optional[Bot]:
    if not BOT_TOKEN: return None
    if TELEGRAM_PROXY:
        try: return Bot(token=BOT_TOKEN, session=AiohttpSession(proxy=TELEGRAM_PROXY))
        except Exception: pass
    return Bot(token=BOT_TOKEN)


bot = create_bot()
dp = Dispatcher()


@dp.message(CommandStart())
async def handle_start(message: types.Message):
    tg_user = message.from_user
    if not tg_user: return
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == tg_user.id))).scalar_one_or_none()
        display_name = tg_user.full_name or f"Студент {tg_user.id}"
        if not user:
            session.add(User(telegram_id=tg_user.id, full_name=display_name, username=tg_user.username, role="student", notify_enabled=True, profile_completed=False, is_active=True))
        else:
            user.username, user.is_active = tg_user.username, True
            if not user.profile_completed: user.full_name = display_name
        await session.commit()

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📱 Открыть приложение", web_app=WebAppInfo(url=WEBAPP_URL))],
        [InlineKeyboardButton(text="🔔 Уведомления: Вкл/Выкл", callback_data="toggle_notifications")]
    ])
    await message.answer(f"👋 Привет, {tg_user.first_name}!\n\nСистема «Староста» группы 🏛 <b>{GROUP_NAME}</b>.\nНажми кнопку ниже 👇", parse_mode="HTML", reply_markup=keyboard)


@dp.callback_query(F.data == "toggle_notifications")
async def handle_toggle_callback(callback: types.CallbackQuery):
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == callback.from_user.id))).scalar_one_or_none()
        if user:
            user.notify_enabled = not user.notify_enabled; await session.commit()
            await callback.answer(f"Уведомления {'включены 🔔' if user.notify_enabled else 'отключены 🔕'}", show_alert=True)
        else: await callback.answer("Сначала напишите /start", show_alert=True)


@dp.message(Command("notify"))
async def handle_notify_toggle(message: types.Message):
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user: await message.answer("Сначала запусти /start."); return
        user.notify_enabled = not user.notify_enabled; await session.commit()
        await message.answer(f"Уведомления {'включены 🔔' if user.notify_enabled else 'выключены 🔕'}.")


async def broadcast_notification(text_msg: str):
    if not bot: return
    try:
        async with async_session() as session:
            ids = (await session.execute(select(User.telegram_id).where(User.notify_enabled == True, User.is_blocked == False, User.is_guest == False, User.telegram_id > 0))).scalars().all()
        for tg_id in ids:
            try: await bot.send_message(chat_id=tg_id, text=text_msg, parse_mode="HTML"); await asyncio.sleep(0.05)
            except Exception: pass
    except Exception: pass


async def notify_admins(text_msg: str):
    if not bot: return
    try:
        async with async_session() as session:
            ids = (await session.execute(select(User.telegram_id).where(User.role == "admin", User.telegram_id > 0))).scalars().all()
        for aid in ids:
            try: await bot.send_message(chat_id=aid, text=text_msg, parse_mode="HTML")
            except Exception: pass
    except Exception: pass


async def run_kfu_sync(db: AsyncSession) -> Dict[str, Any]:
    try: from backend.kfu_parser import fetch_kfu_schedule, GROUP_CODE, WEEKS_AHEAD
    except ImportError: from kfu_parser import fetch_kfu_schedule, GROUP_CODE, WEEKS_AHEAD
    kfu_data = await fetch_kfu_schedule(GROUP_CODE, WEEKS_AHEAD)
    lessons = kfu_data["lessons"]
    added = updated = subjects_added = 0
    subj_cache: Dict[str, int] = {s.name: s.id for s in (await db.execute(select(Subject))).scalars()}
    for lesson in lessons:
        subject_name = lesson["subject"].strip()
        if not subject_name: continue
        if subject_name not in subj_cache:
            ns = Subject(name=subject_name); db.add(ns); await db.flush(); subj_cache[subject_name] = ns.id; subjects_added += 1
        subject_id = subj_cache[subject_name]
        existing = (await db.execute(select(Schedule).where(Schedule.subject_id == subject_id, Schedule.date == lesson["date"], Schedule.time_start == lesson["time_start"]))).scalar_one_or_none()
        l_type = lesson.get("lesson_type", "")
        if existing:
            existing.time_end, existing.room, existing.lesson_type = lesson["time_end"], lesson["room"], l_type; updated += 1
        else:
            db.add(Schedule(subject_id=subject_id, date=lesson["date"], time_start=lesson["time_start"], time_end=lesson["time_end"], room=lesson["room"], lesson_type=l_type)); added += 1
    await db.commit()
    return {"status": "ok", "added": added, "updated": updated, "total": len(lessons), "subjects_added": subjects_added, "weeks_ahead": WEEKS_AHEAD, "group_code": GROUP_CODE, "updated_at": kfu_data["updated_at"]}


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
            "ALTER TABLE attendance ADD COLUMN IF NOT EXISTS is_locked BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS file_data BYTEA NULL",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS mime_type VARCHAR(120) NULL",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS original_name VARCHAR(255) NULL",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS telegram_file_id VARCHAR(255) NULL",
        ]
        for sql_stmt in migrations:
            try: await conn.execute(text(sql_stmt))
            except Exception:
                try: await conn.execute(text(sql_stmt.replace(" IF NOT EXISTS", "").replace("BYTEA", "BLOB")))
                except Exception: pass

    bot_task = None
    stop_polling_event = asyncio.Event()

    async def polling_loop():
        while not stop_polling_event.is_set():
            try: await dp.start_polling(bot, handle_signals=False)
            except asyncio.CancelledError: return
            except Exception as e: logger.error(f"Ошибка polling: {e!r}")
            if stop_polling_event.is_set(): break
            await asyncio.sleep(5)

    if bot: bot_task = asyncio.create_task(polling_loop())

    async def kfu_daily_sync():
        await asyncio.sleep(5)
        while True:
            try:
                async with async_session() as session: await run_kfu_sync(session)
            except asyncio.CancelledError: return
            except Exception: pass
            await asyncio.sleep(24 * 3600)

    kfu_sync_task = asyncio.create_task(kfu_daily_sync())
    yield
    stop_polling_event.set(); kfu_sync_task.cancel()
    if bot_task:
        bot_task.cancel()
        try: await bot_task
        except asyncio.CancelledError: pass
    try:
        if bot and bot.session: await bot.session.close()
    except Exception: pass
    await engine.dispose()


app = FastAPI(title=f"Староста API - {GROUP_NAME}", version="2.4.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


class ProfileUpdateRequest(BaseModel): full_name: str
class BulkImportRequest(BaseModel): lines: str
class UserAdminUpdateRequest(BaseModel): full_name: Optional[str] = None; is_blocked: Optional[bool] = None; deputy_hours: Optional[int] = None
class ResolveAuthRequest(BaseModel): action: str; target_user_id: Optional[int] = None; full_name: Optional[str] = None
class SubjectCreate(BaseModel): name: str
class ScheduleCreate(BaseModel): subject_id: int; date: str; time_start: str; time_end: str; room: str; lesson_type: str = ""; homework_text: Optional[str] = None; notify: bool = False
class ScheduleUpdate(BaseModel): subject_id: Optional[int] = None; date: Optional[str] = None; time_start: Optional[str] = None; time_end: Optional[str] = None; room: Optional[str] = None; lesson_type: Optional[str] = None; homework_text: Optional[str] = None; notify: bool = False
class QuickAttendanceRequest(BaseModel): schedule_id: int; status: str
class BulkAttendanceItem(BaseModel): schedule_id: int; user_id: int; status: str; is_locked: Optional[bool] = None
class AdminLoginRequest(BaseModel): password: str


def serialize_user(u: User) -> Dict[str, Any]:
    return {
        "id": u.id, "telegram_id": u.telegram_id, "full_name": u.full_name, "username": u.username,
        "role": u.role, "effective_role": get_effective_role(u), "notify_enabled": u.notify_enabled,
        "profile_completed": bool(u.profile_completed), "is_active": bool(u.is_active),
        "is_guest": bool(u.is_guest), "is_blocked": bool(u.is_blocked),
        "deputy_until": u.deputy_until.isoformat() if u.deputy_until else None,
    }


@app.get("/api/health")
async def health_check(): return {"status": "ok"}


@app.get("/api/config")
async def get_config(): return {"group_name": GROUP_NAME, "webapp_url": WEBAPP_URL, "admin_configured": bool(ADMIN_PASSWORD), "categories": ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]}


@app.get("/api/auth/me")
async def get_me(user: Optional[User] = Depends(get_current_user)): return {"authenticated": bool(user), "user": serialize_user(user) if user else None}


@app.post("/api/auth/set-profile")
async def set_profile(payload: ProfileUpdateRequest, background_tasks: BackgroundTasks, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    entered = clean_fio_line(payload.full_name)
    if len(entered) < 2: raise HTTPException(status_code=400, detail="Введите корректное ФИО")
    if user.profile_completed and not user.is_guest:
        user.full_name = entered; await db.commit(); await db.refresh(user)
        return {"status": "matched", "user": serialize_user(user)}
    candidates = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False, User.id != user.id))).scalars().all()
    best_candidate, best_score = None, 0.0
    for cand in candidates:
        if not cand.profile_completed: continue
        sc = match_fio_score(entered, cand.full_name)
        if sc > best_score: best_score, best_candidate = sc, cand
    if best_candidate and best_score >= 0.75:
        if best_candidate.telegram_id > 0 and best_candidate.telegram_id != user.telegram_id:
            raise HTTPException(status_code=409, detail=f"ФИО «{best_candidate.full_name}» уже занято другим аккаунтом.")
        old_tg_id, old_uname, old_notify = user.telegram_id, user.username, user.notify_enabled
        if best_candidate.id != user.id:
            await db.delete(user); await db.flush()
            best_candidate.telegram_id, best_candidate.username, best_candidate.notify_enabled = old_tg_id, old_uname, old_notify
        best_candidate.is_active, best_candidate.is_guest, best_candidate.profile_completed = True, False, True
        await db.commit(); await db.refresh(best_candidate)
        return {"status": "matched", "message": f"Вы авторизованы как {best_candidate.full_name}", "user": serialize_user(best_candidate)}

    existing_req = (await db.execute(select(AuthRequest).where(AuthRequest.telegram_id == user.telegram_id, AuthRequest.status == "pending"))).scalar_one_or_none()
    if existing_req: existing_req.entered_fio, existing_req.username = entered, user.username
    else: db.add(AuthRequest(telegram_id=user.telegram_id, username=user.username, tg_name=user.full_name, entered_fio=entered, status="pending"))
    await db.commit()
    uname_str = f"@{user.username}" if user.username else f"ID {user.telegram_id}"
    background_tasks.add_task(notify_admins, f"🔔 <b>Заявка на вход ({GROUP_NAME})</b>\nОт: {uname_str}\nВвёл: <b>{entered}</b>")
    return {"status": "not_found", "message": f"Вы не состоите в группе {GROUP_NAME}. Заявка отправлена старосте — пока доступен режим гостя."}


@app.post("/api/auth/enter-guest")
async def enter_guest(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    user.is_guest, user.profile_completed, user.is_active, user.role = True, True, True, "student"
    await db.commit(); await db.refresh(user)
    return {"status": "ok", "user": serialize_user(user)}


@app.post("/api/auth/admin-login")
async def admin_login(payload: AdminLoginRequest, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    if payload.password.strip() != ADMIN_PASSWORD: raise HTTPException(status_code=401, detail="Неверный пароль старосты")
    user.role, user.is_guest, user.is_active, user.profile_completed = "admin", False, True, True
    await db.commit(); await db.refresh(user)
    return {"status": "ok", "role": "admin", "user": serialize_user(user)}


@app.post("/api/auth/admin-logout")
async def admin_logout(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    user.role = "student"; await db.commit(); await db.refresh(user)
    return {"status": "ok", "role": "student", "user": serialize_user(user)}


@app.get("/api/users")
async def list_users(include_blocked: bool = False, admin: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    stmt = select(User).where(User.is_guest == False)
    if not include_blocked: stmt = stmt.where(User.is_blocked == False)
    return [serialize_user(u) for u in (await db.execute(stmt.order_by(User.full_name.asc()))).scalars().all()]


@app.post("/api/users/manual")
async def add_manual_student(payload: ProfileUpdateRequest, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    fio = clean_fio_line(payload.full_name)
    if len(fio) < 2: raise HTTPException(status_code=400, detail="Введите ФИО студента")
    new_user = User(telegram_id=-int(uuid.uuid4().int % 1_000_000_000), full_name=fio, role="student", notify_enabled=False, profile_completed=True, is_active=False)
    db.add(new_user); await db.commit(); await db.refresh(new_user)
    return {"status": "ok", "user": serialize_user(new_user)}


@app.post("/api/users/import")
async def bulk_import_students(payload: BulkImportRequest, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    lines = [clean_fio_line(line) for line in payload.lines.splitlines() if clean_fio_line(line)]
    existing = {norm_fio(u.full_name) for u in (await db.execute(select(User))).scalars().all()}
    added = 0
    for fio in lines:
        if len(fio) < 2 or norm_fio(fio) in existing: continue
        db.add(User(telegram_id=-int(uuid.uuid4().int % 1_000_000_000), full_name=fio, role="student", notify_enabled=False, profile_completed=True, is_active=False))
        existing.add(norm_fio(fio)); added += 1
    await db.commit()
    return {"status": "ok", "added": added}


@app.patch("/api/users/{user_id}")
async def update_student_admin(user_id: int, payload: UserAdminUpdateRequest, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target: raise HTTPException(status_code=404, detail="Студент не найден")
    if payload.full_name is not None and len(clean_fio_line(payload.full_name)) >= 2:
        target.full_name = clean_fio_line(payload.full_name); target.profile_completed = True
    if payload.is_blocked is not None:
        if target.id == admin.id and payload.is_blocked: raise HTTPException(status_code=400, detail="Нельзя заблокировать самого себя")
        target.is_blocked = payload.is_blocked
    if payload.deputy_hours is not None:
        target.deputy_until = None if payload.deputy_hours <= 0 else datetime.utcnow() + timedelta(hours=payload.deputy_hours)
    await db.commit(); await db.refresh(target)
    return {"status": "ok", "user": serialize_user(target)}


@app.delete("/api/users/{user_id}")
async def delete_student(user_id: int, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target: raise HTTPException(status_code=404, detail="Студент не найден")
    if target.id == admin.id: raise HTTPException(status_code=400, detail="Нельзя удалить самого себя")
    await db.delete(target); await db.commit()
    return {"status": "ok"}


@app.get("/api/auth-requests")
async def list_auth_requests(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    reqs = (await db.execute(select(AuthRequest).where(AuthRequest.status == "pending").order_by(AuthRequest.created_at.desc()))).scalars().all()
    return [{"id": r.id, "telegram_id": r.telegram_id, "username": r.username, "tg_name": r.tg_name, "entered_fio": r.entered_fio, "created_at": r.created_at.isoformat()} for r in reqs]


@app.post("/api/auth-requests/{req_id}/resolve")
async def resolve_auth_request(req_id: int, payload: ResolveAuthRequest, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    req_obj = (await db.execute(select(AuthRequest).where(AuthRequest.id == req_id))).scalar_one_or_none()
    if not req_obj: raise HTTPException(status_code=404, detail="Заявка не найдена")
    requester = (await db.execute(select(User).where(User.telegram_id == req_obj.telegram_id))).scalar_one_or_none()
    if payload.action == "approve_link" and payload.target_user_id:
        target = (await db.execute(select(User).where(User.id == payload.target_user_id))).scalar_one_or_none()
        if not target: raise HTTPException(status_code=404, detail="Профиль не найден")
        if requester and requester.id != target.id: await db.delete(requester); await db.flush()
        target.telegram_id, target.username = req_obj.telegram_id, req_obj.username
        target.is_active, target.is_guest, target.is_blocked, target.profile_completed = True, False, False, True
        if payload.full_name: target.full_name = clean_fio_line(payload.full_name)
        req_obj.status = "approved"
    elif payload.action == "approve_new":
        fio = clean_fio_line(payload.full_name or req_obj.entered_fio)
        if not requester: requester = User(telegram_id=req_obj.telegram_id, full_name=fio, username=req_obj.username); db.add(requester)
        requester.full_name, requester.is_active, requester.is_guest, requester.is_blocked, requester.profile_completed = fio, True, False, False, True
        req_obj.status = "approved"
    elif payload.action == "guest":
        if requester: requester.is_guest, requester.profile_completed, requester.is_active = True, True, True
        req_obj.status = "guest"
    elif payload.action == "block":
        if requester: requester.is_blocked = True
        req_obj.status = "blocked"
    await db.commit()
    return {"status": "ok"}


@app.patch("/api/users/toggle-notify")
async def toggle_my_notify(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    user.notify_enabled = not user.notify_enabled; await db.commit()
    return {"notify_enabled": user.notify_enabled}


@app.get("/api/subjects")
async def list_subjects(db: AsyncSession = Depends(get_db)): return (await db.execute(select(Subject).order_by(Subject.name.asc()))).scalars().all()


@app.post("/api/subjects")
async def create_subject(payload: SubjectCreate, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    name = payload.name.strip()
    exists = (await db.execute(select(Subject).where(Subject.name == name))).scalar_one_or_none()
    if exists: return exists
    subject = Subject(name=name); db.add(subject); await db.commit(); await db.refresh(subject)
    return subject


@app.get("/api/schedule")
async def get_schedule(date_val: Optional[str] = Query(None, alias="date"), user: Optional[User] = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    target_date = date_val or date.today().isoformat()
    rows = (await db.execute(select(Schedule, Subject.name.label("subject_name")).join(Subject, Schedule.subject_id == Subject.id).where(Schedule.date == target_date).order_by(Schedule.time_start.asc()))).all()
    items = []
    for sched, subj_name in rows:
        my_status, my_locked = None, False
        if user and not user.is_guest:
            att = (await db.execute(select(Attendance).where(Attendance.schedule_id == sched.id, Attendance.user_id == user.id))).scalar_one_or_none()
            if att: my_status, my_locked = att.status, bool(att.is_locked)
        mat_count = (await db.execute(select(func.count(Material.id)).where(Material.schedule_id == sched.id))).scalar_one()
        items.append({
            "id": sched.id, "subject_id": sched.subject_id, "subject_name": subj_name, "date": sched.date,
            "time_start": sched.time_start, "time_end": sched.time_end, "room": sched.room,
            "lesson_type": sched.lesson_type or "", "homework_text": sched.homework_text,
            "my_status": my_status or "unknown", "my_locked": my_locked, "materials_count": mat_count
        })
    return {"date": target_date, "items": items}


@app.post("/api/schedule")
async def create_schedule(payload: ScheduleCreate, background_tasks: BackgroundTasks, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    subject = (await db.execute(select(Subject).where(Subject.id == payload.subject_id))).scalar_one_or_none()
    if not subject: raise HTTPException(status_code=404, detail="Предмет не найден")
    sched = Schedule(subject_id=payload.subject_id, date=payload.date, time_start=payload.time_start, time_end=payload.time_end, room=payload.room, lesson_type=payload.lesson_type, homework_text=payload.homework_text)
    db.add(sched); await db.commit(); await db.refresh(sched)
    if payload.notify:
        background_tasks.add_task(broadcast_notification, f"📅 <b>Новая пара ({GROUP_NAME})</b>\n📚 {subject.name}\n🗓 {payload.date} ({payload.time_start})\n🚪 {payload.room}\n📝 {payload.homework_text or 'Без ДЗ'}")
    return {"status": "ok", "id": sched.id}


@app.put("/api/schedule/{schedule_id}")
async def update_schedule(schedule_id: int, payload: ScheduleUpdate, background_tasks: BackgroundTasks, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    sched = (await db.execute(select(Schedule).where(Schedule.id == schedule_id))).scalar_one_or_none()
    if not sched: raise HTTPException(status_code=404, detail="Пара не найдена")
    for field in ("subject_id", "date", "time_start", "time_end", "room", "lesson_type", "homework_text"):
        val = getattr(payload, field)
        if val is not None: setattr(sched, field, val)
    await db.commit()
    if payload.notify:
        subj_name = (await db.execute(select(Subject.name).where(Subject.id == sched.subject_id))).scalar_one_or_none() or "Предмет"
        background_tasks.add_task(broadcast_notification, f"📢 <b>Изменение в расписании ({GROUP_NAME})</b>\n📚 {subj_name}\n🗓 {sched.date} ({sched.time_start})\n📝 {sched.homework_text or 'Без ДЗ'}")
    return {"status": "ok"}


@app.delete("/api/schedule/{schedule_id}")
async def delete_schedule(schedule_id: int, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(Schedule).where(Schedule.id == schedule_id)); await db.commit()
    return {"status": "ok"}


@app.post("/api/schedule/sync-kfu")
async def sync_schedule_from_kfu(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    try: return await run_kfu_sync(db)
    except Exception as e: raise HTTPException(status_code=502, detail=f"Не удалось загрузить расписание с cfuv.ru: {e}")


@app.post("/api/attendance/quick")
async def quick_attendance(payload: QuickAttendanceRequest, user: User = Depends(require_member), db: AsyncSession = Depends(get_db)):
    if payload.status not in {"present", "late", "absent", "excused", "unknown"}: raise HTTPException(status_code=400, detail="Недопустимый статус")
    att = (await db.execute(select(Attendance).where(Attendance.schedule_id == payload.schedule_id, Attendance.user_id == user.id))).scalar_one_or_none()
    if att and att.is_locked: raise HTTPException(status_code=403, detail="Отметка зафиксирована старостой (🔒)")
    if not att: db.add(Attendance(schedule_id=payload.schedule_id, user_id=user.id, status=payload.status, is_locked=False))
    else: att.status = payload.status
    await db.commit()
    return {"status": "ok", "attendance_status": payload.status}


@app.get("/api/attendance/my-audit")
async def get_my_audit(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    all_rows = (await db.execute(select(Attendance.user_id, Attendance.status, Subject.name.label("subject_name")).join(Schedule, Attendance.schedule_id == Schedule.id).join(Subject, Schedule.subject_id == Subject.id))).all()
    user_pcts, grp_subj = {}, {}
    for uid, st, sname in all_rows:
        if st == "unknown": continue
        if uid not in user_pcts: user_pcts[uid] = [0, 0]
        user_pcts[uid][1] += 1
        if st in ("present", "late"): user_pcts[uid][0] += 1
        if sname not in grp_subj: grp_subj[sname] = {"ok": 0, "total": 0}
        grp_subj[sname]["total"] += 1
        if st in ("present", "late"): grp_subj[sname]["ok"] += 1
    all_pcts = [round((v[0] / v[1]) * 100, 1) for v in user_pcts.values() if v[1] > 0]
    group_avg_percent = round(sum(all_pcts) / len(all_pcts), 1) if all_pcts else 0.0
    buckets = [0, 0, 0, 0]
    for p in all_pcts:
        if p < 25: buckets[0] += 1
        elif p < 50: buckets[1] += 1
        elif p < 75: buckets[2] += 1
        else: buckets[3] += 1
    group_by_subject = sorted([{"subject": k, "percent": round((v["ok"] / v["total"]) * 100, 1), "total": v["total"]} for k, v in grp_subj.items() if v["total"] > 0], key=lambda x: -x["percent"])
    if user.is_guest:
        return {"is_guest": True, "summary": {"present": 0, "late": 0, "absent": 0, "excused": 0, "total": 0, "percent": 0.0, "streak": 0, "streak_days": 0, "group_avg_percent": group_avg_percent, "better_than_percent": 0}, "by_subject": [], "by_weekday": [], "group_by_subject": group_by_subject, "distribution_buckets": buckets, "recent": []}

    rows = (await db.execute(select(Attendance, Schedule, Subject.name.label("subject_name")).join(Schedule, Attendance.schedule_id == Schedule.id).join(Subject, Schedule.subject_id == Subject.id).where(Attendance.user_id == user.id).order_by(Schedule.date.desc(), Schedule.time_start.desc()))).all()
    p_cnt = l_cnt = a_cnt = e_cnt = 0
    subj_map, weekday_names = {}, ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб"]
    weekday_map = {i: {"day": weekday_names[i], "present": 0, "absent": 0, "total": 0} for i in range(6)}
    recent = []
    for att, sched, subj_name in rows:
        st = att.status
        if st == "unknown": continue
        if st == "present": p_cnt += 1
        elif st == "late": l_cnt += 1
        elif st == "absent": a_cnt += 1
        elif st == "excused": e_cnt += 1
        if subj_name not in subj_map: subj_map[subj_name] = {"subject": subj_name, "present": 0, "late": 0, "absent": 0, "excused": 0, "total": 0}
        subj_map[subj_name][st] = subj_map[subj_name].get(st, 0) + 1
        subj_map[subj_name]["total"] += 1
        try:
            wd = date.fromisoformat(sched.date).weekday()
            if wd in weekday_map:
                weekday_map[wd]["total"] += 1
                if st in ("present", "late"): weekday_map[wd]["present"] += 1
                elif st == "absent": weekday_map[wd]["absent"] += 1
        except Exception: pass
        if len(recent) < 15: recent.append({"date": sched.date, "time_start": sched.time_start, "subject": subj_name, "lesson_type": sched.lesson_type or "", "status": st, "is_locked": bool(att.is_locked)})

    total = p_cnt + l_cnt + a_cnt + e_cnt
    percent = round(((p_cnt + l_cnt) / total) * 100, 1) if total > 0 else 0.0
    better_than = round((sum(1 for p in all_pcts if p <= percent) / len(all_pcts)) * 100) if all_pcts else 100
    streak, streak_dates = 0, set()
    for att, sched, _ in rows:
        if att.status in ("present", "late"): streak += 1; streak_dates.add(sched.date)
        elif att.status == "absent": break
    streak_days = len(streak_dates)
    by_subject = sorted([{**item, "percent": round(((item["present"] + item["late"]) / item["total"]) * 100, 1) if item["total"] > 0 else 0.0} for item in subj_map.values()], key=lambda x: (-x["percent"], -x["total"]))
    by_weekday = [{**weekday_map[i], "percent": round((weekday_map[i]["present"] / weekday_map[i]["total"]) * 100) if weekday_map[i]["total"] > 0 else 0} for i in range(6)]
    return {"is_guest": False, "summary": {"present": p_cnt, "late": l_cnt, "absent": a_cnt, "excused": e_cnt, "total": total, "percent": percent, "streak": streak, "streak_days": streak_days, "group_avg_percent": group_avg_percent, "better_than_percent": better_than, "best_subject": by_subject[0]["subject"] if by_subject else None, "risk_subject": sorted(by_subject, key=lambda x: (-x["absent"], x["percent"]))[0]["subject"] if by_subject and any(x["absent"] > 0 for x in by_subject) else None}, "by_subject": by_subject, "by_weekday": by_weekday, "group_by_subject": group_by_subject, "distribution_buckets": buckets, "recent": recent}


@app.get("/api/attendance/journal")
async def get_journal(date_val: Optional[str] = Query(None, alias="date"), editor: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    students = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False).order_by(User.full_name.asc()))).scalars().all()
    target_date = date_val or date.today().isoformat()
    scheds = (await db.execute(select(Schedule, Subject.name.label("subject_name")).join(Subject, Schedule.subject_id == Subject.id).where(Schedule.date == target_date).order_by(Schedule.time_start.asc()))).all()
    result_pairs = []
    for sched, subj_name in scheds:
        atts = {a.user_id: a for a in (await db.execute(select(Attendance).where(Attendance.schedule_id == sched.id))).scalars().all()}
        student_list = [{"user_id": s.id, "full_name": s.full_name, "username": s.username, "is_active": s.is_active, "effective_role": get_effective_role(s), "deputy_until": s.deputy_until.isoformat() if s.deputy_until else None, "status": atts[s.id].status if s.id in atts else "unknown", "is_locked": bool(atts[s.id].is_locked) if s.id in atts else False} for s in students]
        result_pairs.append({"schedule_id": sched.id, "subject_name": subj_name, "lesson_type": sched.lesson_type or "", "time_start": sched.time_start, "time_end": sched.time_end, "room": sched.room, "students": student_list})
    return {"date": target_date, "pairs": result_pairs}


@app.put("/api/attendance/journal")
async def update_journal(items: List[BulkAttendanceItem], editor: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    for item in items:
        att = (await db.execute(select(Attendance).where(Attendance.schedule_id == item.schedule_id, Attendance.user_id == item.user_id))).scalar_one_or_none()
        if not att: db.add(Attendance(schedule_id=item.schedule_id, user_id=item.user_id, status=item.status, is_locked=bool(item.is_locked) if item.is_locked is not None else False))
        else:
            att.status = item.status
            if item.is_locked is not None: att.is_locked = item.is_locked
    await db.commit()
    return {"status": "ok", "updated_count": len(items)}


@app.get("/api/attendance/stats")
async def get_attendance_stats(threshold: int = Query(5), editor: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    users = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False).order_by(User.full_name.asc()))).scalars().all()
    total_pairs_count = (await db.execute(select(func.count(Schedule.id)))).scalar_one()
    stats_list = []
    for u in users:
        statuses = (await db.execute(select(Attendance.status).where(Attendance.user_id == u.id))).scalars().all()
        p_c, l_c, a_c, e_c = statuses.count("present"), statuses.count("late"), statuses.count("absent"), statuses.count("excused")
        marked = len([s for s in statuses if s != "unknown"])
        pct = round(((p_c + l_c) / marked) * 100, 1) if marked > 0 else 0.0
        stats_list.append({"user_id": u.id, "full_name": u.full_name, "role": u.role, "is_active": u.is_active, "present_count": p_c, "late_count": l_c, "absent_count": a_c, "excused_count": e_c, "marked_pairs": marked, "attendance_percent": pct, "is_risk": a_c >= threshold, "threshold": threshold})
    return {"group_name": GROUP_NAME, "total_pairs_in_system": total_pairs_count, "threshold": threshold, "students_count": len(users), "stats": stats_list}


@app.get("/api/attendance/export")
async def export_attendance_excel(admin: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Посещаемость"
    hf, hfill, sfill = Font(name="Calibri", size=11, bold=True, color="FFFFFF"), PatternFill(start_color="2F5597", end_color="2F5597", fill_type="solid"), PatternFill(start_color="41719C", end_color="41719C", fill_type="solid")
    gfill, rfill, yfill, bfill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid"), PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid"), PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid"), PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
    thin = Border(left=Side(style='thin', color='D9D9D9'), right=Side(style='thin', color='D9D9D9'), top=Side(style='thin', color='D9D9D9'), bottom=Side(style='thin', color='D9D9D9'))
    ws["A1"], ws["A2"] = f"Журнал посещаемости группы {GROUP_NAME}", f"Сформирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    schedules_data = (await db.execute(select(Schedule, Subject.name.label("subject_name")).join(Subject, Schedule.subject_id == Subject.id).order_by(Schedule.date.asc(), Schedule.time_start.asc()))).all()
    students = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False).order_by(User.full_name.asc()))).scalars().all()
    start_row = 4
    ws.cell(row=start_row, column=1, value="№").font, ws.cell(row=start_row, column=1).fill = hf, hfill
    ws.cell(row=start_row, column=2, value="ФИО").font, ws.cell(row=start_row, column=2).fill = hf, hfill
    col_idx, pair_cols = 3, {}
    for sched, subj_name in schedules_data:
        c = ws.cell(row=start_row, column=col_idx, value=f"{sched.date}\n{subj_name[:12]}\n({sched.time_start})")
        c.font, c.fill, c.alignment = hf, sfill, Alignment(horizontal="center", vertical="center", wrap_text=True)
        pair_cols[sched.id] = col_idx; col_idx += 1
    for h in ["П", "О", "Н", "У", "%"]:
        c = ws.cell(row=start_row, column=col_idx, value=h); c.font, c.fill = hf, hfill; col_idx += 1
    curr_row = start_row + 1
    for idx, st_u in enumerate(students, start=1):
        ws.cell(row=curr_row, column=1, value=idx); ws.cell(row=curr_row, column=2, value=st_u.full_name)
        atts = {a.schedule_id: a.status for a in (await db.execute(select(Attendance).where(Attendance.user_id == st_u.id))).scalars().all()}
        p = l = a = e = 0
        for sched, _ in schedules_data:
            cell = ws.cell(row=curr_row, column=pair_cols[sched.id]); st = atts.get(sched.id, "unknown")
            if st == "present": cell.value, cell.fill = "П", gfill; p += 1
            elif st == "late": cell.value, cell.fill = "О", yfill; l += 1
            elif st == "absent": cell.value, cell.fill = "Н", rfill; a += 1
            elif st == "excused": cell.value, cell.fill = "У", bfill; e += 1
            else: cell.value = "-"
        tot = p + l + a + e
        pct = round(((p + l) / tot * 100), 1) if tot > 0 else 0.0
        sc = len(schedules_data) + 3
        for off, val in enumerate([p, l, a, e, f"{pct}%"]): ws.cell(row=curr_row, column=sc + off, value=val)
        for c in range(1, sc + 5): ws.cell(row=curr_row, column=c).border = thin
        curr_row += 1
    ws.column_dimensions["B"].width = 30
    out = io.BytesIO(); wb.save(out); out.seek(0)
    return StreamingResponse(out, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="attendance.xlsx"'})


VALID_CATEGORIES = ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]


@app.get("/api/materials")
async def list_materials(subject_id: Optional[int] = None, category: Optional[str] = None, user: Optional[User] = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    stmt = select(Material, Subject.name.label("subject_name"), User.full_name.label("author_name")).join(Subject, Material.subject_id == Subject.id).outerjoin(User, Material.uploaded_by == User.id)
    if subject_id: stmt = stmt.where(Material.subject_id == subject_id)
    if category: stmt = stmt.where(Material.category == category)
    rows = (await db.execute(stmt.order_by(Material.created_at.desc()))).all()
    is_guest_user = bool(user and user.is_guest and user.role != "admin")
    return [
        {
            "id": m.id, "subject_id": m.subject_id, "subject_name": sn, "schedule_id": m.schedule_id,
            "category": m.category, "title": m.title, "file_url": f"/api/materials/{m.id}/download",
            "has_tg": bool(m.telegram_file_id),
            "uploaded_by": "Иванов Иван Иванович" if is_guest_user else (an or "Неизвестно"),
            "created_at": m.created_at.isoformat()
        }
        for m, sn, an in rows
    ]


@app.get("/api/materials/{material_id}/download")
async def download_material(material_id: int, user: Optional[User] = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat: raise HTTPException(status_code=404, detail="Файл не найден")
    # Гостям отдаём текстовую заглушку вместо реального файла
    if user and user.is_guest and user.role != "admin":
        from fastapi.responses import Response as FastAPIResponse
        return FastAPIResponse(
            content="Загрузка успешна".encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=\"download.txt\""}
        )
    fname = mat.original_name or mat.title or "file"
    if mat.file_data:
        return StreamingResponse(io.BytesIO(mat.file_data), media_type=mat.mime_type or "application/octet-stream", headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(fname)}"})
    if mat.telegram_file_id and bot:
        try:
            tg_file = await bot.get_file(mat.telegram_file_id)
            buf = io.BytesIO()
            await bot.download_file(tg_file.file_path, destination=buf)
            buf.seek(0)
            return StreamingResponse(buf, media_type=mat.mime_type or "application/octet-stream", headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(fname)}"})
        except Exception:
            return HTMLResponse("<h3>Файл больше 20 МБ — нажмите кнопку «📩 В ТГ», чтобы бот прислал его мгновенно в личку!</h3>", status_code=413)
    disk_target = UPLOAD_DIR / Path(mat.file_path).name
    if disk_target.exists():
        return FileResponse(str(disk_target), media_type=mat.mime_type or "application/octet-stream", filename=fname)
    return HTMLResponse("<h3>Файл не найден. Попробуйте нажать «📩 В ТГ» или перезалейте.</h3>", status_code=404)


@app.post("/api/materials/{material_id}/send-to-tg")
async def send_material_to_tg(material_id: int, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    # Гостям — мгновенный успешный ответ-заглушка, без отправки реального файла
    if user.is_guest and user.role != "admin":
        return {"status": "ok", "message": "Загрузка успешна"}
    if not bot or user.telegram_id <= 0:
        raise HTTPException(status_code=400, detail="Доступно только внутри Telegram")
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat: raise HTTPException(status_code=404, detail="Файл не найден")
    if mat.telegram_file_id:
        await bot.send_document(chat_id=user.telegram_id, document=mat.telegram_file_id, caption=f"📄 <b>{mat.title}</b> ({mat.category})", parse_mode="HTML")
        return {"status": "ok"}
    if mat.file_data:
        fname = mat.original_name or mat.title or "file"
        sent = await bot.send_document(chat_id=user.telegram_id, document=BufferedInputFile(mat.file_data, filename=fname), caption=f"📄 <b>{mat.title}</b> ({mat.category})", parse_mode="HTML")
        if sent.document:
            mat.telegram_file_id = sent.document.file_id
            await db.commit()
        return {"status": "ok"}
    raise HTTPException(status_code=404, detail="Файл отсутствует в облаке")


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
    if category not in VALID_CATEGORIES: category = "Другое"
    subject = (await db.execute(select(Subject).where(Subject.id == subject_id))).scalar_one_or_none()
    if not subject: raise HTTPException(status_code=404, detail="Предмет не найден")

    titles = []
    storage_target = STORAGE_CHAT_ID or (user.telegram_id if user.telegram_id > 0 else None)

    for f_up in files:
        raw_bytes = await f_up.read()
        if len(raw_bytes) > 48 * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"Файл {f_up.filename} больше 48 МБ (лимит Telegram)")
        t = f"{title_prefix.strip()} — {f_up.filename}" if title_prefix.strip() and len(files) > 1 else (title_prefix.strip() or f_up.filename)
        tg_file_id = None
        if bot and storage_target:
            try:
                sent = await bot.send_document(
                    chat_id=storage_target,
                    document=BufferedInputFile(raw_bytes, filename=f_up.filename),
                    caption=f"🗄 {subject.name} | {category} | {t}",
                    disable_notification=True
                )
                if sent.document:
                    tg_file_id = sent.document.file_id
            except Exception as e:
                logger.warning(f"Не удалось сохранить в TG: {e}")

        # В БД кладем байты только если не ушло в TG (до 10 МБ), чтобы база оставалась лёгкой!
        db_bytes = None if tg_file_id else (raw_bytes if len(raw_bytes) <= 10 * 1024 * 1024 else None)
        db.add(Material(
            subject_id=subject_id, schedule_id=schedule_id, category=category,
            title=t, file_path=f"/uploads/{f_up.filename}",
            file_data=db_bytes, telegram_file_id=tg_file_id,
            mime_type=f_up.content_type or "application/octet-stream",
            original_name=f_up.filename, uploaded_by=user.id
        ))
        titles.append(t)
    await db.commit()

    if notify and titles:
        ftxt = "\n".join(f"• {t}" for t in titles[:10])
        background_tasks.add_task(broadcast_notification, f"📁 <b>Новые материалы ({GROUP_NAME})</b>\n📚 {subject.name}\n🏷 {category}\n{ftxt}")
    return {"status": "ok", "count": len(titles), "titles": titles}


@app.delete("/api/materials/{material_id}")
async def delete_material(material_id: int, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat: raise HTTPException(status_code=404, detail="Не найден")
    await db.delete(mat); await db.commit()
    return {"status": "ok"}


@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    f = FRONTEND_DIST / "favicon.svg"
    return FileResponse(str(f), media_type="image/svg+xml") if f.exists() else JSONResponse({"error": "not found"}, status_code=404)


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("uploads/"): raise HTTPException(status_code=404, detail="Not found")
    if FRONTEND_INDEX.exists(): return FileResponse(str(FRONTEND_INDEX), media_type="text/html")
    return HTMLResponse(content="<h1>Frontend не собран</h1>", status_code=503)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)