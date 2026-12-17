import os
import re
import time
import hmac
import hashlib
import json
import io
import uuid
import asyncio
import logging
from collections import defaultdict, deque
from html import escape as html_escape
from difflib import SequenceMatcher
from pathlib import Path
from datetime import datetime, date, timedelta, timezone
from typing import Optional, List, Dict, Any, Tuple, Sequence
from urllib.parse import parse_qsl, quote, urlparse
from contextlib import asynccontextmanager

try:
    from zoneinfo import ZoneInfo
    CRIMEA_TZ = ZoneInfo("Europe/Moscow")
except Exception:
    CRIMEA_TZ = timezone(timedelta(hours=3))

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
ALLOW_DEV_AUTH = os.getenv("ALLOW_DEV_AUTH", "").strip().lower() == "true"
ADMIN_TELEGRAM_ID = os.getenv("ADMIN_TELEGRAM_ID", "").strip()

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
    DateTime, ForeignKey, UniqueConstraint, select, func, delete, text, LargeBinary,
    or_, and_
)

from fastapi import (
    FastAPI, Depends, HTTPException, Query, UploadFile,
    File, Form, Header, BackgroundTasks, Request
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse, HTMLResponse, Response
from pydantic import BaseModel

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, BufferedInputFile
from aiogram.client.session.aiohttp import AiohttpSession

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

Base = declarative_base()

PHANTOM_NAMES = {"алексей петров", "студент тест"}

_rate_buckets: Dict[str, deque] = defaultdict(deque)
_admin_fail_tracker: Dict[str, List[float]] = defaultdict(list)
_admin_lock_until: Dict[str, float] = {}
_auth_notify_cooldown: Dict[int, float] = {}
_bot_msg_cooldown: Dict[int, float] = {}


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_sliding_rate_limit(key: str, limit: int, window_sec: int) -> bool:
    now = time.time()
    q = _rate_buckets[key]
    cutoff = now - window_sec
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


class AppSetting(Base):
    __tablename__ = "app_settings"
    key = Column(String(100), primary_key=True)
    value = Column(String(500), nullable=False)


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
    ever_guest = Column(Boolean, default=False, nullable=False)
    is_blocked = Column(Boolean, default=False, nullable=False)
    access_status = Column(String(30), default="pending", nullable=False)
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
    subgroup = Column(Integer, default=0, nullable=False)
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
    if not e_norm or not c_norm:
        return 0.0
    if e_norm == c_norm:
        return 1.0
    e_tokens, c_tokens = e_norm.split(), c_norm.split()
    if len(e_tokens) <= len(c_tokens):
        matched_scores, used = [], set()
        for et in e_tokens:
            best, best_idx = 0.0, -1
            for idx, ct in enumerate(c_tokens):
                if idx in used:
                    continue
                sc = 1.0 if ct == et else (0.92 if len(et) >= 3 and ct.startswith(et) else SequenceMatcher(None, et, ct).ratio())
                if sc > best:
                    best, best_idx = sc, idx
            if best_idx >= 0 and best >= 0.76:
                used.add(best_idx)
                matched_scores.append(best)
        if len(matched_scores) == len(e_tokens):
            return sum(matched_scores) / len(matched_scores)
    return SequenceMatcher(None, e_norm, c_norm).ratio()


def get_effective_role(user: User) -> str:
    if user.is_blocked or user.access_status == "blocked":
        return "blocked"
    if user.role == "admin":
        return "admin"
    if user.deputy_until and user.deputy_until > datetime.utcnow():
        return "deputy"
    if user.is_guest or user.access_status == "guest":
        return "guest"
    if user.access_status != "approved":
        return "pending"
    return "student"


async def get_student_subgroup_map(db: AsyncSession) -> Dict[int, int]:
    ids = (await db.execute(
        select(User.id)
        .where(User.is_guest == False, User.is_blocked == False, User.access_status == "approved")
        .order_by(User.full_name.asc(), User.id.asc())
    )).scalars().all()
    return {uid: (1 if idx < 14 else 2) for idx, uid in enumerate(ids)}


def validate_telegram_init_data(init_data: str, bot_token: str, max_age_sec: int = 86400) -> Optional[Dict[str, Any]]:
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        auth_date_raw = parsed.get("auth_date")
        if not auth_date_raw or not str(auth_date_raw).isdigit():
            return None
        auth_ts = int(auth_date_raw)
        now_ts = int(time.time())
        if now_ts - auth_ts > max_age_sec or auth_ts - now_ts > 300:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated_hash, received_hash):
            return None
        user_raw = parsed.get("user")
        return json.loads(user_raw) if user_raw else parsed
    except Exception:
        return None


def extract_tg_identity(
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    x_dev_telegram_id: Optional[int] = Header(None, alias="X-Dev-Telegram-Id"),
) -> Optional[Dict[str, Any]]:
    if x_telegram_init_data:
        user_info = validate_telegram_init_data(x_telegram_init_data, BOT_TOKEN)
        if user_info and "id" in user_info:
            try:
                tg_id = int(user_info["id"])
            except (TypeError, ValueError):
                tg_id = 0
            if tg_id > 0:
                return {
                    "telegram_id": tg_id,
                    "first_name": (user_info.get("first_name") or "").strip(),
                    "last_name": (user_info.get("last_name") or "").strip(),
                    "username": user_info.get("username"),
                }
    if ALLOW_DEV_AUTH and x_dev_telegram_id and int(x_dev_telegram_id) > 0:
        return {
            "telegram_id": int(x_dev_telegram_id),
            "first_name": "",
            "last_name": "",
            "username": None,
        }
    return None


async def get_current_user(
    identity: Optional[Dict[str, Any]] = Depends(extract_tg_identity),
    db: AsyncSession = Depends(get_db)
) -> Optional[User]:
    if not identity:
        return None
    telegram_id = identity["telegram_id"]
    user = (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
    if not user:
        return None
    changed = False
    username = identity.get("username")
    if username and user.username != username:
        user.username = username
        changed = True
    if user.access_status in ("approved", "guest") and not user.is_blocked and not user.is_active:
        user.is_active = True
        changed = True
    if changed:
        await db.commit()
        await db.refresh(user)
    return user


async def require_viewer(user: Optional[User] = Depends(get_current_user)) -> User:
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация через Telegram и разрешение старосты")
    if user.is_blocked or user.access_status == "blocked":
        raise HTTPException(status_code=403, detail="Ваш доступ заблокирован старостой")
    if user.access_status not in ("approved", "guest"):
        raise HTTPException(status_code=403, detail="Ожидайте подтверждения доступа старостой")
    return user


async def require_member(user: User = Depends(require_viewer)) -> User:
    if user.is_guest or user.access_status != "approved":
        raise HTTPException(status_code=403, detail="В режиме гостя доступно только чтение")
    return user


async def require_admin(user: User = Depends(require_member)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Доступно только старосте")
    return user


async def require_attendance_editor(user: User = Depends(require_member)) -> User:
    if get_effective_role(user) not in ("admin", "deputy"):
        raise HTTPException(status_code=403, detail="Доступно только старосте или его заму")
    return user


TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY", os.getenv("HTTPS_PROXY", "")).strip()


def create_bot() -> Optional[Bot]:
    if not BOT_TOKEN:
        return None
    if TELEGRAM_PROXY:
        try:
            return Bot(token=BOT_TOKEN, session=AiohttpSession(proxy=TELEGRAM_PROXY))
        except Exception:
            pass
    return Bot(token=BOT_TOKEN)


bot = create_bot()
dp = Dispatcher()


def build_member_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📱 Открыть приложение", web_app=WebAppInfo(url=WEBAPP_URL))],
        [InlineKeyboardButton(text="🔔 Уведомления: Вкл/Выкл", callback_data="toggle_notifications")]
    ])


def build_guest_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📱 Открыть приложение (Гость)", web_app=WebAppInfo(url=WEBAPP_URL))]
    ])


def build_unverified_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔐 Проверить ФИО и войти", web_app=WebAppInfo(url=WEBAPP_URL))],
        [InlineKeyboardButton(text="👁 Запросить гостевой доступ", callback_data="request_guest_access")]
    ])


def build_admin_request_markup(req_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👁 Разрешить гостя", callback_data=f"auth_req:guest:{req_id}"),
            InlineKeyboardButton(text="🚫 Заблокировать", callback_data=f"auth_req:block:{req_id}"),
        ],
        [InlineKeyboardButton(text="📱 Открыть профиль / заявки", web_app=WebAppInfo(url=WEBAPP_URL))]
    ])


async def get_admin_telegram_ids(session: AsyncSession) -> List[int]:
    ids = list((await session.execute(
        select(User.telegram_id).where(User.role == "admin", User.is_blocked == False, User.telegram_id > 0)
    )).scalars().all())
    if ADMIN_TELEGRAM_ID.isdigit():
        aid = int(ADMIN_TELEGRAM_ID)
        if aid > 0 and aid not in ids:
            ids.append(aid)
    return ids


async def notify_admins_auth_request(req_id: int, tg_id: int, username: Optional[str], tg_name: Optional[str], entered_fio: str):
    if not bot:
        return
    now = time.time()
    if now - _auth_notify_cooldown.get(tg_id, 0) < 300:
        return
    _auth_notify_cooldown[tg_id] = now

    try:
        async with async_session() as session:
            ids = await get_admin_telegram_ids(session)
        uname_str = f"@{html_escape(username)}" if username else f"ID {tg_id}"
        tg_label = html_escape(tg_name or "Без имени")
        fio_label = html_escape(entered_fio)
        text_msg = (
            f"🔔 <b>Новый запрос на вход ({html_escape(GROUP_NAME)})</b>\n"
            f"👤 Профиль ТГ: <b>{tg_label}</b> ({uname_str})\n"
            f"📝 Ввёл: <b>{fio_label}</b>\n\n"
            f"Без вашего разрешения пользователь не попадёт в бота и список группы.\n"
            f"Заявка также продублирована в вашем Профиле в приложении."
        )
        markup = build_admin_request_markup(req_id)
        for aid in ids:
            try:
                await bot.send_message(chat_id=aid, text=text_msg, parse_mode="HTML", reply_markup=markup)
            except Exception:
                pass
    except Exception:
        pass


async def send_tg_direct_message(tg_id: int, text_msg: str, reply_markup: Optional[InlineKeyboardMarkup] = None):
    if not bot or not tg_id or tg_id <= 0:
        return
    try:
        await bot.send_message(chat_id=tg_id, text=text_msg, parse_mode="HTML", reply_markup=reply_markup)
    except Exception:
        pass


async def get_latest_auth_request(session: AsyncSession, telegram_id: int) -> Optional[AuthRequest]:
    return (await session.execute(
        select(AuthRequest).where(AuthRequest.telegram_id == telegram_id).order_by(AuthRequest.created_at.desc(), AuthRequest.id.desc()).limit(1)
    )).scalar_one_or_none()


async def is_tg_blocked(session: AsyncSession, telegram_id: int, user: Optional[User] = None) -> bool:
    if user and (user.is_blocked or user.access_status == "blocked"):
        return True
    if not user:
        latest = await get_latest_auth_request(session, telegram_id)
        if latest and latest.status == "blocked":
            return True
    return False


async def verify_or_create_request(
    db: AsyncSession,
    telegram_id: int,
    username: Optional[str],
    tg_name: str,
    entered_fio: str
) -> Dict[str, Any]:
    entered = clean_fio_line(entered_fio)[:120]
    if len(entered) < 2:
        return {"status": "invalid", "detail": "Введите корректное ФИО"}

    user = (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
    if await is_tg_blocked(db, telegram_id, user):
        return {"status": "blocked", "detail": "Ваш доступ заблокирован старостой"}

    if user and user.access_status == "approved" and not user.is_guest and user.profile_completed:
        user.full_name = entered
        if username:
            user.username = username
        await db.commit()
        await db.refresh(user)
        return {"status": "matched", "user": user, "message": "Имя обновлено"}

    candidates = (await db.execute(
        select(User).where(
            User.is_guest == False,
            User.is_blocked == False,
            User.access_status == "approved",
            User.profile_completed == True,
        )
    )).scalars().all()
    best_candidate, best_score = None, 0.0
    for cand in candidates:
        if user and cand.id == user.id:
            continue
        sc = match_fio_score(entered, cand.full_name)
        if sc > best_score:
            best_score, best_candidate = sc, cand

    if best_candidate and best_score >= 0.75:
        if best_candidate.telegram_id > 0 and best_candidate.telegram_id != telegram_id:
            return {"status": "conflict", "detail": f"ФИО «{best_candidate.full_name}» уже занято другим аккаунтом."}
        old_notify = user.notify_enabled if user else True
        if user and user.id != best_candidate.id:
            await db.delete(user)
            await db.flush()
        best_candidate.telegram_id = telegram_id
        best_candidate.username = username
        best_candidate.notify_enabled = old_notify
        best_candidate.is_active = True
        best_candidate.is_guest = False
        best_candidate.ever_guest = False
        best_candidate.is_blocked = False
        best_candidate.access_status = "approved"
        best_candidate.profile_completed = True
        pending_reqs = (await db.execute(
            select(AuthRequest).where(AuthRequest.telegram_id == telegram_id, AuthRequest.status == "pending")
        )).scalars().all()
        for pr in pending_reqs:
            pr.status = "approved"
        await db.commit()
        await db.refresh(best_candidate)
        return {"status": "matched", "user": best_candidate, "message": f"Вы авторизованы как {best_candidate.full_name}"}

    existing_req = (await db.execute(
        select(AuthRequest).where(AuthRequest.telegram_id == telegram_id, AuthRequest.status == "pending")
    )).scalar_one_or_none()
    if existing_req:
        existing_req.entered_fio = entered
        existing_req.username = username
        existing_req.tg_name = tg_name
        existing_req.created_at = datetime.utcnow()
        req_obj = existing_req
    else:
        req_obj = AuthRequest(
            telegram_id=telegram_id,
            username=username,
            tg_name=tg_name,
            entered_fio=entered,
            status="pending",
        )
        db.add(req_obj)
    await db.commit()
    await db.refresh(req_obj)
    return {
        "status": "pending",
        "request": req_obj,
        "message": f"Вы не состоите в группе {GROUP_NAME}. Заявка отправлена старосте — ожидайте разрешения (режим гостя или блокировка)."
    }


async def apply_auth_request_decision(
    db: AsyncSession,
    req_obj: AuthRequest,
    action: str,
    target_user_id: Optional[int] = None,
    full_name: Optional[str] = None,
) -> Dict[str, Any]:
    if action not in ("approve_link", "approve_new", "guest", "block"):
        raise HTTPException(status_code=400, detail="Недопустимое действие")

    requester = (await db.execute(select(User).where(User.telegram_id == req_obj.telegram_id))).scalar_one_or_none()
    notify_text = None
    notify_markup = None

    if action == "approve_link":
        if not target_user_id:
            raise HTTPException(status_code=400, detail="Выберите студента для привязки")
        target = (await db.execute(select(User).where(User.id == target_user_id))).scalar_one_or_none()
        if not target:
            raise HTTPException(status_code=404, detail="Профиль не найден")
        if requester and requester.id != target.id:
            await db.delete(requester)
            await db.flush()
        target.telegram_id = req_obj.telegram_id
        target.username = req_obj.username
        target.is_active = True
        target.is_guest = False
        target.ever_guest = False
        target.is_blocked = False
        target.access_status = "approved"
        target.profile_completed = True
        if full_name:
            target.full_name = clean_fio_line(full_name)
        req_obj.status = "approved"
        notify_text = f"✅ Староста подтвердил ваш вход в группу <b>{html_escape(GROUP_NAME)}</b> как <b>{html_escape(target.full_name)}</b>!"
        notify_markup = build_member_keyboard()
    elif action == "approve_new":
        fio = clean_fio_line(full_name or req_obj.entered_fio or req_obj.tg_name or f"Студент {req_obj.telegram_id}")
        if not requester:
            requester = User(telegram_id=req_obj.telegram_id, full_name=fio, username=req_obj.username)
            db.add(requester)
        requester.full_name = fio
        requester.username = req_obj.username
        requester.is_active = True
        requester.is_guest = False
        requester.ever_guest = False
        requester.is_blocked = False
        requester.access_status = "approved"
        requester.profile_completed = True
        requester.notify_enabled = True
        req_obj.status = "approved"
        notify_text = f"✅ Староста добавил вас в группу <b>{html_escape(GROUP_NAME)}</b>!"
        notify_markup = build_member_keyboard()
    elif action == "guest":
        raw_entered = (req_obj.entered_fio or "").strip()
        fallback_name = raw_entered if raw_entered and raw_entered != "Запрос гостевого доступа" else ""
        guest_name = clean_fio_line(req_obj.tg_name or fallback_name) or f"Гость {req_obj.telegram_id}"
        if not requester:
            requester = User(telegram_id=req_obj.telegram_id, full_name=guest_name, username=req_obj.username, role="student")
            db.add(requester)
        requester.full_name = guest_name
        requester.username = req_obj.username
        requester.role = "student"
        requester.is_active = True
        requester.is_guest = True
        requester.ever_guest = True
        requester.is_blocked = False
        requester.access_status = "guest"
        requester.profile_completed = True
        requester.notify_enabled = False
        req_obj.status = "guest"
        notify_text = f"👁 Староста разрешил вам просмотр в режиме <b>гостя</b> для группы <b>{html_escape(GROUP_NAME)}</b>."
        notify_markup = build_guest_keyboard()
    elif action == "block":
        blk_name = clean_fio_line(req_obj.tg_name or req_obj.entered_fio or "") or f"ID {req_obj.telegram_id}"
        if not requester:
            requester = User(telegram_id=req_obj.telegram_id, full_name=blk_name, username=req_obj.username, role="student", ever_guest=False)
            db.add(requester)
        requester.username = req_obj.username
        requester.is_active = False
        requester.is_guest = True
        requester.is_blocked = True
        requester.access_status = "blocked"
        requester.profile_completed = True
        requester.notify_enabled = False
        req_obj.status = "blocked"
        notify_text = f"🚫 Староста заблокировал вам доступ к боту группы <b>{html_escape(GROUP_NAME)}</b>."

    other_pending = (await db.execute(
        select(AuthRequest).where(
            AuthRequest.telegram_id == req_obj.telegram_id,
            AuthRequest.status == "pending",
            AuthRequest.id != req_obj.id,
        )
    )).scalars().all()
    for op in other_pending:
        op.status = req_obj.status

    await db.commit()
    return {
        "status": "ok",
        "resolved_status": req_obj.status,
        "notify_tg_id": req_obj.telegram_id,
        "notify_text": notify_text,
        "notify_markup": notify_markup,
    }


def format_schedule_digest_message(target_date_str: str, student_sub: int, pairs: Sequence[Any]) -> Optional[str]:
    my_pairs = [(sc, sn) for sc, sn in pairs if (sc.subgroup or 0) in (0, student_sub)]
    if not my_pairs:
        return None
    try:
        dt_obj = date.fromisoformat(target_date_str)
        wd_names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        date_label = f"{dt_obj.strftime('%d.%m.%Y')} ({wd_names[dt_obj.weekday()]})"
    except Exception:
        date_label = target_date_str

    lines = [
        f"🌙 <b>Расписание на завтра • {html_escape(date_label)}</b>",
        f"👥 <b>{html_escape(GROUP_NAME)}</b> ({student_sub} подгруппа)",
        "",
    ]
    for idx, (sc, subj_name) in enumerate(my_pairs, start=1):
        ltype = f" [{html_escape(sc.lesson_type)}]" if sc.lesson_type else ""
        sub_tag = f" ({sc.subgroup} ПГ)" if sc.subgroup in (1, 2) else ""
        lines.append(f"{idx}. <b>{html_escape(sc.time_start)}–{html_escape(sc.time_end)}</b> • {html_escape(subj_name)}{ltype}{sub_tag}")
        lines.append(f"   🚪 Ауд. {html_escape(sc.room or '—')}")
        if sc.homework_text and sc.homework_text.strip():
            lines.append(f"   📝 ДЗ: {html_escape(sc.homework_text.strip())}")
        lines.append("")
    return "\n".join(lines).strip()


async def send_tomorrow_schedule_digest(force: bool = False) -> int:
    if not bot:
        return 0
    now_local = datetime.now(CRIMEA_TZ)
    tomorrow_str = (now_local.date() + timedelta(days=1)).isoformat()

    async with async_session() as session:
        if not force:
            setting = (await session.execute(select(AppSetting).where(AppSetting.key == "last_auto_schedule_date"))).scalar_one_or_none()
            if setting and setting.value == tomorrow_str:
                return 0
            if setting:
                setting.value = tomorrow_str
            else:
                session.add(AppSetting(key="last_auto_schedule_date", value=tomorrow_str))
            await session.commit()

        rows = (await session.execute(
            select(Schedule, Subject.name.label("subject_name"))
            .join(Subject, Schedule.subject_id == Subject.id)
            .where(Schedule.date == tomorrow_str)
            .order_by(Schedule.time_start.asc(), Schedule.subgroup.asc())
        )).all()
        if not rows:
            return 0

        sub_map = await get_student_subgroup_map(session)
        recipients = (await session.execute(
            select(User).where(
                User.notify_enabled == True,
                User.is_blocked == False,
                User.is_guest == False,
                User.access_status == "approved",
                User.telegram_id > 0,
            )
        )).scalars().all()

    sent_count = 0
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📱 Открыть приложение", web_app=WebAppInfo(url=WEBAPP_URL))]
    ])
    for u in recipients:
        u_sub = sub_map.get(u.id, 1)
        msg_text = format_schedule_digest_message(tomorrow_str, u_sub, rows)
        if not msg_text:
            continue
        try:
            await bot.send_message(chat_id=u.telegram_id, text=msg_text, parse_mode="HTML", reply_markup=markup)
            sent_count += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    logger.info(f"Авторасписание на {tomorrow_str}: отправлено {sent_count} сообщений")
    return sent_count


@dp.message(CommandStart())
async def handle_start(message: types.Message):
    tg_user = message.from_user
    if not tg_user:
        return
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == tg_user.id))).scalar_one_or_none()
        if await is_tg_blocked(session, tg_user.id, user):
            await message.answer("🚫 Ваш доступ к боту ограничен старостой.")
            return

        if user and user.access_status == "approved" and not user.is_guest:
            user.username, user.is_active = tg_user.username, True
            await session.commit()
            await message.answer(
                f"👋 Привет, {html_escape(tg_user.first_name or 'студент')}!\n\nСистема «Староста» группы 🏛 <b>{html_escape(GROUP_NAME)}</b>.\nНажми кнопку ниже 👇",
                parse_mode="HTML",
                reply_markup=build_member_keyboard(),
            )
            return

        if user and (user.is_guest or user.access_status == "guest"):
            user.username, user.is_active = tg_user.username, True
            await session.commit()
            await message.answer(
                f"👁 Привет, {html_escape(tg_user.first_name or 'гость')}!\n\nВы авторизованы в режиме <b>гостя</b> (только просмотр) группы 🏛 <b>{html_escape(GROUP_NAME)}</b>.",
                parse_mode="HTML",
                reply_markup=build_guest_keyboard(),
            )
            return

        latest_req = await get_latest_auth_request(session, tg_user.id)
        if latest_req and latest_req.status == "pending":
            await message.answer(
                f"⏳ Ваша заявка на вход в группу 🏛 <b>{html_escape(GROUP_NAME)}</b> ожидает решения старосты.\n\nЕсли вы студент группы, можете отправить сюда своё <b>ФИО</b> или проверить статус в приложении 👇",
                parse_mode="HTML",
                reply_markup=build_unverified_keyboard(),
            )
            return

    await message.answer(
        f"🔒 Доступ к боту группы 🏛 <b>{html_escape(GROUP_NAME)}</b> закрыт.\n\n"
        f"Если вы состоите в группе, отправьте сюда ваше <b>ФИО (Фамилия Имя Отчество)</b> или пройдите проверку в окне входа.\n"
        f"Если вы не из списка группы, отправьте ФИО или нажмите «Запросить гостевой доступ» — староста получит уведомление.",
        parse_mode="HTML",
        reply_markup=build_unverified_keyboard(),
    )


@dp.message(Command("tomorrow"))
async def handle_tomorrow_command(message: types.Message):
    tg_user = message.from_user
    if not tg_user:
        return
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == tg_user.id))).scalar_one_or_none()
        if not user or user.is_blocked or user.is_guest or user.access_status != "approved":
            await message.answer("🔒 Доступно только подтверждённым студентам группы.")
            return
        tomorrow_str = (datetime.now(CRIMEA_TZ).date() + timedelta(days=1)).isoformat()
        rows = (await session.execute(
            select(Schedule, Subject.name.label("subject_name"))
            .join(Subject, Schedule.subject_id == Subject.id)
            .where(Schedule.date == tomorrow_str)
            .order_by(Schedule.time_start.asc(), Schedule.subgroup.asc())
        )).all()
        sub_map = await get_student_subgroup_map(session)
        u_sub = sub_map.get(user.id, 1)
    msg_text = format_schedule_digest_message(tomorrow_str, u_sub, rows)
    if not msg_text:
        await message.answer(f"📅 На завтра ({tomorrow_str}) пар для {u_sub} подгруппы нет.")
    else:
        await message.answer(msg_text, parse_mode="HTML", reply_markup=build_member_keyboard())


@dp.callback_query(F.data == "request_guest_access")
async def handle_request_guest_callback(callback: types.CallbackQuery):
    tg_user = callback.from_user
    if not tg_user:
        return
    now = time.time()
    if now - _bot_msg_cooldown.get(tg_user.id, 0) < 10:
        await callback.answer("Подождите несколько секунд", show_alert=False)
        return
    _bot_msg_cooldown[tg_user.id] = now

    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == tg_user.id))).scalar_one_or_none()
        if await is_tg_blocked(session, tg_user.id, user):
            await callback.answer("🚫 Ваш доступ ограничен старостой", show_alert=True)
            return
        if user and user.access_status in ("approved", "guest"):
            await callback.answer("У вас уже есть доступ", show_alert=True)
            return
        tg_name = tg_user.full_name or f"User {tg_user.id}"
        res = await verify_or_create_request(session, tg_user.id, tg_user.username, tg_name, "Запрос гостевого доступа")
    if res["status"] == "pending":
        req_obj = res["request"]
        await notify_admins_auth_request(req_obj.id, tg_user.id, tg_user.username, tg_user.full_name, req_obj.entered_fio)
        await callback.answer("Запрос отправлен старосте!", show_alert=True)
        try:
            await callback.message.edit_text(
                f"⏳ Запрос на гостевой доступ в группу 🏛 <b>{html_escape(GROUP_NAME)}</b> отправлен старосте.\nОжидайте решения.",
                parse_mode="HTML",
            )
        except Exception:
            pass
    else:
        await callback.answer(res.get("detail") or res.get("message") or "Готово", show_alert=True)


@dp.callback_query(F.data.startswith("auth_req:"))
async def handle_admin_auth_req_callback(callback: types.CallbackQuery):
    parts = (callback.data or "").split(":")
    if len(parts) != 3:
        await callback.answer("Некорректные данные", show_alert=True)
        return
    _, action, req_id_str = parts
    if action not in ("guest", "block") or not req_id_str.isdigit():
        await callback.answer("Некорректное действие", show_alert=True)
        return
    req_id = int(req_id_str)

    async with async_session() as session:
        admin_user = (await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id, User.role == "admin", User.is_blocked == False)
        )).scalar_one_or_none()
        if not admin_user and not (ADMIN_TELEGRAM_ID.isdigit() and int(ADMIN_TELEGRAM_ID) == callback.from_user.id):
            await callback.answer("Доступно только старосте", show_alert=True)
            return
        req_obj = (await session.execute(select(AuthRequest).where(AuthRequest.id == req_id))).scalar_one_or_none()
        if not req_obj:
            await callback.answer("Заявка не найдена", show_alert=True)
            return
        if req_obj.status != "pending":
            await callback.answer(f"Заявка уже обработана ({req_obj.status})", show_alert=True)
            return
        res = await apply_auth_request_decision(session, req_obj, action)

    if res.get("notify_text"):
        await send_tg_direct_message(res["notify_tg_id"], res["notify_text"], res.get("notify_markup"))

    status_label = "👁 Разрешён гостевой доступ" if action == "guest" else "🚫 Пользователь заблокирован"
    await callback.answer(status_label)
    try:
        orig = callback.message.html_text or callback.message.text or ""
        await callback.message.edit_text(f"{orig}\n\n<b>Решение:</b> {status_label}", parse_mode="HTML")
    except Exception:
        pass


@dp.callback_query(F.data == "toggle_notifications")
async def handle_toggle_callback(callback: types.CallbackQuery):
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == callback.from_user.id))).scalar_one_or_none()
        if not user or user.is_blocked or user.is_guest or user.access_status != "approved":
            await callback.answer("🔒 Доступно только подтверждённым студентам группы", show_alert=True)
            return
        user.notify_enabled = not user.notify_enabled
        await session.commit()
        await callback.answer(f"Уведомления {'включены 🔔' if user.notify_enabled else 'отключены 🔕'}", show_alert=True)


@dp.message(Command("notify"))
async def handle_notify_toggle(message: types.Message):
    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        if not user or user.is_blocked or user.is_guest or user.access_status != "approved":
            await message.answer("🔒 Доступно только подтверждённым студентам группы.")
            return
        user.notify_enabled = not user.notify_enabled
        await session.commit()
        await message.answer(f"Уведомления {'включены 🔔' if user.notify_enabled else 'выключены 🔕'}.")


@dp.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
async def handle_unverified_fio_message(message: types.Message):
    tg_user = message.from_user
    if not tg_user:
        return
    now = time.time()
    if now - _bot_msg_cooldown.get(tg_user.id, 0) < 5:
        return
    _bot_msg_cooldown[tg_user.id] = now

    async with async_session() as session:
        user = (await session.execute(select(User).where(User.telegram_id == tg_user.id))).scalar_one_or_none()
        if await is_tg_blocked(session, tg_user.id, user):
            await message.answer("🚫 Ваш доступ к боту ограничен старостой.")
            return
        if user and user.access_status in ("approved", "guest"):
            return
        tg_name = tg_user.full_name or f"User {tg_user.id}"
        res = await verify_or_create_request(session, tg_user.id, tg_user.username, tg_name, message.text)

    if res["status"] == "matched":
        await message.answer(
            f"✅ {html_escape(res['message'])}\n\nДобро пожаловать в систему группы 🏛 <b>{html_escape(GROUP_NAME)}</b>!",
            parse_mode="HTML",
            reply_markup=build_member_keyboard(),
        )
    elif res["status"] == "pending":
        req_obj = res["request"]
        await notify_admins_auth_request(req_obj.id, tg_user.id, tg_user.username, tg_user.full_name, req_obj.entered_fio)
        await message.answer(
            f"⏳ Вы не найдены в списке группы 🏛 <b>{html_escape(GROUP_NAME)}</b>.\n"
            f"Заявка отправлена старосте — ожидайте разрешения на гостевой просмотр или добавления в группу.",
            parse_mode="HTML",
        )
    elif res["status"] in ("conflict", "invalid"):
        await message.answer(f"⚠️ {html_escape(res['detail'])}")


async def broadcast_notification(text_msg: str):
    if not bot:
        return
    try:
        async with async_session() as session:
            ids = (await session.execute(select(User.telegram_id).where(
                User.notify_enabled == True,
                User.is_blocked == False,
                User.is_guest == False,
                User.access_status == "approved",
                User.telegram_id > 0,
            ))).scalars().all()
        for tg_id in ids:
            try:
                await bot.send_message(chat_id=tg_id, text=text_msg, parse_mode="HTML")
                await asyncio.sleep(0.05)
            except Exception:
                pass
    except Exception:
        pass


async def notify_admins(text_msg: str):
    if not bot:
        return
    try:
        async with async_session() as session:
            ids = await get_admin_telegram_ids(session)
        for aid in ids:
            try:
                await bot.send_message(chat_id=aid, text=text_msg, parse_mode="HTML")
            except Exception:
                pass
    except Exception:
        pass


async def run_kfu_sync(db: AsyncSession) -> Dict[str, Any]:
    try:
        from backend.kfu_parser import fetch_kfu_schedule, GROUP_CODE, WEEKS_AHEAD
    except ImportError:
        from kfu_parser import fetch_kfu_schedule, GROUP_CODE, WEEKS_AHEAD
    kfu_data = await fetch_kfu_schedule(GROUP_CODE, WEEKS_AHEAD)
    lessons = kfu_data["lessons"]
    added = updated = subjects_added = 0
    subj_cache: Dict[str, int] = {s.name: s.id for s in (await db.execute(select(Subject))).scalars()}

    slot_subgroups: Dict[Tuple[int, str, str], set] = {}
    prepared_lessons: List[Tuple[int, int, Dict[str, Any]]] = []
    for lesson in lessons:
        subject_name = lesson["subject"].strip()
        if not subject_name:
            continue
        if subject_name not in subj_cache:
            ns = Subject(name=subject_name)
            db.add(ns)
            await db.flush()
            subj_cache[subject_name] = ns.id
            subjects_added += 1
        sid = subj_cache[subject_name]
        l_sub = int(lesson.get("subgroup") or 0)
        slot_subgroups.setdefault((sid, lesson["date"], lesson["time_start"]), set()).add(l_sub)
        prepared_lessons.append((sid, l_sub, lesson))

    for subject_id, l_sub, lesson in prepared_lessons:
        existing = (await db.execute(
            select(Schedule).where(
                Schedule.subject_id == subject_id,
                Schedule.date == lesson["date"],
                Schedule.time_start == lesson["time_start"],
                Schedule.subgroup == l_sub,
            )
        )).scalar_one_or_none()

        inherited_hw = None
        if not existing and l_sub in (1, 2):
            subs_in_slot = slot_subgroups.get((subject_id, lesson["date"], lesson["time_start"]), set())
            if 0 not in subs_in_slot:
                legacy = (await db.execute(
                    select(Schedule).where(
                        Schedule.subject_id == subject_id,
                        Schedule.date == lesson["date"],
                        Schedule.time_start == lesson["time_start"],
                        Schedule.subgroup == 0,
                    )
                )).scalar_one_or_none()
                if legacy:
                    legacy.subgroup = l_sub
                    existing = legacy
                else:
                    other_sub = 2 if l_sub == 1 else 1
                    sibling = (await db.execute(
                        select(Schedule).where(
                            Schedule.subject_id == subject_id,
                            Schedule.date == lesson["date"],
                            Schedule.time_start == lesson["time_start"],
                            Schedule.subgroup == other_sub,
                        )
                    )).scalar_one_or_none()
                    if sibling and sibling.homework_text:
                        inherited_hw = sibling.homework_text

        l_type = lesson.get("lesson_type", "")
        if existing:
            existing.time_end, existing.room, existing.lesson_type = lesson["time_end"], lesson["room"], l_type
            updated += 1
        else:
            db.add(Schedule(
                subject_id=subject_id,
                date=lesson["date"],
                time_start=lesson["time_start"],
                time_end=lesson["time_end"],
                room=lesson["room"],
                lesson_type=l_type,
                subgroup=l_sub,
                homework_text=inherited_hw,
            ))
            added += 1

    await db.commit()
    return {"status": "ok", "added": added, "updated": updated, "total": len(lessons), "subjects_added": subjects_added, "weeks_ahead": WEEKS_AHEAD, "group_code": GROUP_CODE, "updated_at": kfu_data["updated_at"]}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if ALLOW_DEV_AUTH:
        logger.warning("ВНИМАНИЕ: ALLOW_DEV_AUTH=true! Отключите это в продакшене.")
    if ADMIN_PASSWORD == "12345":
        logger.warning("ВНИМАНИЕ: Используется стандартный ADMIN_PASSWORD='12345'! Срочно смените его в .env / Render.")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        migrations = [
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_completed BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_guest BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS ever_guest BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_blocked BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS access_status VARCHAR(30) NOT NULL DEFAULT ''",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS deputy_until TIMESTAMP NULL",
            "ALTER TABLE schedule ADD COLUMN IF NOT EXISTS lesson_type VARCHAR(20) NOT NULL DEFAULT ''",
            "ALTER TABLE schedule ADD COLUMN IF NOT EXISTS subgroup INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE attendance ADD COLUMN IF NOT EXISTS is_locked BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS file_data BYTEA NULL",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS mime_type VARCHAR(120) NULL",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS original_name VARCHAR(255) NULL",
            "ALTER TABLE materials ADD COLUMN IF NOT EXISTS telegram_file_id VARCHAR(255) NULL",
        ]
        for sql_stmt in migrations:
            try:
                await conn.execute(text(sql_stmt))
            except Exception:
                try:
                    await conn.execute(text(sql_stmt.replace(" IF NOT EXISTS", "").replace("BYTEA", "BLOB")))
                except Exception:
                    pass
        await conn.execute(text("""
            UPDATE users SET access_status = CASE
                WHEN is_blocked = TRUE THEN 'blocked'
                WHEN is_guest = TRUE THEN 'guest'
                WHEN role = 'admin' OR profile_completed = TRUE THEN 'approved'
                ELSE 'pending'
            END
            WHERE access_status = '' OR access_status IS NULL
        """))
        await conn.execute(text("""
            UPDATE users SET ever_guest = TRUE
            WHERE access_status = 'guest' OR (is_guest = TRUE AND role != 'admin')
        """))

    async with async_session() as cleanup_sess:
        all_users = (await cleanup_sess.execute(select(User))).scalars().all()
        removed_users = 0
        for u in all_users:
            if norm_fio(u.full_name) in PHANTOM_NAMES or u.telegram_id == 100000002:
                await cleanup_sess.delete(u)
                removed_users += 1
        all_reqs = (await cleanup_sess.execute(select(AuthRequest))).scalars().all()
        for r in all_reqs:
            if norm_fio(r.entered_fio) in PHANTOM_NAMES or norm_fio(r.tg_name or "") in PHANTOM_NAMES or r.telegram_id == 100000002:
                await cleanup_sess.delete(r)
        if removed_users:
            logger.info(f"Удалено фантомных пользователей: {removed_users}")
        await cleanup_sess.commit()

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
            except Exception:
                pass
            await asyncio.sleep(24 * 3600)

    async def auto_schedule_loop():
        await asyncio.sleep(10)
        while True:
            try:
                now_local = datetime.now(CRIMEA_TZ)
                if now_local.hour == 20:
                    await send_tomorrow_schedule_digest(force=False)
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.error(f"Ошибка auto_schedule_loop: {e!r}")
            await asyncio.sleep(60)

    kfu_sync_task = asyncio.create_task(kfu_daily_sync())
    auto_sched_task = asyncio.create_task(auto_schedule_loop())
    yield
    stop_polling_event.set()
    kfu_sync_task.cancel()
    auto_sched_task.cancel()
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


app = FastAPI(
    title=f"Староста API - {GROUP_NAME}",
    version="2.7.1",
    lifespan=lifespan,
    docs_url="/docs" if ALLOW_DEV_AUTH else None,
    redoc_url=None,
    openapi_url="/openapi.json" if ALLOW_DEV_AUTH else None,
)

_parsed_web = urlparse(WEBAPP_URL)
_allowed_origins: List[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
if _parsed_web.scheme and _parsed_web.netloc and _parsed_web.netloc != "example.com":
    _allowed_origins.append(f"{_parsed_web.scheme}://{_parsed_web.netloc}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Telegram-Init-Data", "X-Dev-Telegram-Id"],
)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path != "/api/health":
        ip = get_client_ip(request)
        if path in ("/api/auth/set-profile", "/api/auth/request-guest"):
            if not check_sliding_rate_limit(f"auth:{ip}", limit=12, window_sec=60):
                return JSONResponse({"detail": "Слишком много запросов. Подождите минуту."}, status_code=429)
        else:
            if not check_sliding_rate_limit(f"api:{ip}", limit=150, window_sec=60):
                return JSONResponse({"detail": "Превышен лимит запросов. Попробуйте чуть позже."}, status_code=429)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="frontend-assets")


class ProfileUpdateRequest(BaseModel): full_name: str
class BulkImportRequest(BaseModel): lines: str
class UserAdminUpdateRequest(BaseModel): full_name: Optional[str] = None; is_blocked: Optional[bool] = None; deputy_hours: Optional[int] = None
class ResolveAuthRequest(BaseModel): action: str; target_user_id: Optional[int] = None; full_name: Optional[str] = None
class SubjectCreate(BaseModel): name: str
class ScheduleCreate(BaseModel): subject_id: int; date: str; time_start: str; time_end: str; room: str; lesson_type: str = ""; subgroup: int = 0; homework_text: Optional[str] = None; notify: bool = False
class ScheduleUpdate(BaseModel): subject_id: Optional[int] = None; date: Optional[str] = None; time_start: Optional[str] = None; time_end: Optional[str] = None; room: Optional[str] = None; lesson_type: Optional[str] = None; subgroup: Optional[int] = None; homework_text: Optional[str] = None; notify: bool = False
class QuickAttendanceRequest(BaseModel): schedule_id: int; status: str
class BulkAttendanceItem(BaseModel): schedule_id: int; user_id: int; status: str; is_locked: Optional[bool] = None
class AdminLoginRequest(BaseModel): password: str


def serialize_user(u: User, subgroup: Optional[int] = None) -> Dict[str, Any]:
    return {
        "id": u.id, "telegram_id": u.telegram_id, "full_name": u.full_name, "username": u.username,
        "role": u.role, "effective_role": get_effective_role(u), "notify_enabled": u.notify_enabled,
        "profile_completed": bool(u.profile_completed), "is_active": bool(u.is_active),
        "is_guest": bool(u.is_guest), "ever_guest": bool(u.ever_guest), "is_blocked": bool(u.is_blocked),
        "access_status": u.access_status,
        "subgroup": subgroup,
        "deputy_until": u.deputy_until.isoformat() if u.deputy_until else None,
    }


@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


@app.get("/api/config")
async def get_config():
    return {"group_name": GROUP_NAME, "webapp_url": WEBAPP_URL, "admin_configured": bool(ADMIN_PASSWORD), "categories": ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]}


@app.get("/api/auth/me")
async def get_me(
    identity: Optional[Dict[str, Any]] = Depends(extract_tg_identity),
    db: AsyncSession = Depends(get_db),
):
    if not identity:
        return {"authenticated": False, "access": "no_telegram", "user": None}

    tg_id = identity["telegram_id"]
    user = (await db.execute(select(User).where(User.telegram_id == tg_id))).scalar_one_or_none()
    if user:
        if identity.get("username") and user.username != identity["username"]:
            user.username = identity["username"]
            await db.commit()
            await db.refresh(user)
        if user.is_blocked or user.access_status == "blocked":
            return {"authenticated": True, "access": "blocked", "user": serialize_user(user)}
        if user.access_status == "pending":
            req_obj = await get_latest_auth_request(db, tg_id)
            req_data = {"id": req_obj.id, "entered_fio": req_obj.entered_fio, "created_at": req_obj.created_at.isoformat()} if req_obj and req_obj.status == "pending" else None
            return {"authenticated": True, "access": "pending" if req_data else "unregistered", "user": None, "tg_user": identity, "request": req_data}
        if user.is_guest or user.access_status == "guest":
            return {"authenticated": True, "access": "guest", "user": serialize_user(user)}
        sub_map = await get_student_subgroup_map(db)
        return {"authenticated": True, "access": "approved", "user": serialize_user(user, sub_map.get(user.id))}

    latest_req = await get_latest_auth_request(db, tg_id)
    if latest_req and latest_req.status == "blocked":
        return {"authenticated": True, "access": "blocked", "user": None}
    if latest_req and latest_req.status == "pending":
        return {
            "authenticated": True,
            "access": "pending",
            "user": None,
            "tg_user": identity,
            "request": {"id": latest_req.id, "entered_fio": latest_req.entered_fio, "created_at": latest_req.created_at.isoformat()},
        }
    return {"authenticated": True, "access": "unregistered", "user": None, "tg_user": identity}


@app.post("/api/auth/set-profile")
async def set_profile(
    payload: ProfileUpdateRequest,
    background_tasks: BackgroundTasks,
    identity: Optional[Dict[str, Any]] = Depends(extract_tg_identity),
    db: AsyncSession = Depends(get_db),
):
    if not identity:
        raise HTTPException(status_code=401, detail="Откройте приложение через Telegram")
    tg_id = identity["telegram_id"]
    tg_name = f"{identity.get('first_name', '')} {identity.get('last_name', '')}".strip() or f"User {tg_id}"
    res = await verify_or_create_request(db, tg_id, identity.get("username"), tg_name, payload.full_name)

    if res["status"] == "invalid":
        raise HTTPException(status_code=400, detail=res["detail"])
    if res["status"] == "blocked":
        raise HTTPException(status_code=403, detail=res["detail"])
    if res["status"] == "conflict":
        raise HTTPException(status_code=409, detail=res["detail"])
    if res["status"] == "matched":
        sub_map = await get_student_subgroup_map(db)
        return {"status": "matched", "message": res["message"], "user": serialize_user(res["user"], sub_map.get(res["user"].id))}

    req_obj = res["request"]
    background_tasks.add_task(
        notify_admins_auth_request,
        req_obj.id, tg_id, identity.get("username"), tg_name, req_obj.entered_fio,
    )
    return {
        "status": "pending",
        "message": res["message"],
        "request": {"id": req_obj.id, "entered_fio": req_obj.entered_fio, "created_at": req_obj.created_at.isoformat()},
    }


@app.post("/api/auth/request-guest")
async def request_guest_access(
    background_tasks: BackgroundTasks,
    identity: Optional[Dict[str, Any]] = Depends(extract_tg_identity),
    db: AsyncSession = Depends(get_db),
):
    if not identity:
        raise HTTPException(status_code=401, detail="Откройте приложение через Telegram")
    tg_id = identity["telegram_id"]
    user = (await db.execute(select(User).where(User.telegram_id == tg_id))).scalar_one_or_none()
    if await is_tg_blocked(db, tg_id, user):
        raise HTTPException(status_code=403, detail="Ваш доступ заблокирован старостой")
    if user and user.access_status in ("approved", "guest"):
        return {"status": "already_allowed", "user": serialize_user(user)}

    tg_name = f"{identity.get('first_name', '')} {identity.get('last_name', '')}".strip() or f"User {tg_id}"
    existing_req = (await db.execute(
        select(AuthRequest).where(AuthRequest.telegram_id == tg_id, AuthRequest.status == "pending")
    )).scalar_one_or_none()
    if existing_req:
        existing_req.username = identity.get("username")
        existing_req.tg_name = tg_name
        existing_req.created_at = datetime.utcnow()
        req_obj = existing_req
    else:
        req_obj = AuthRequest(
            telegram_id=tg_id,
            username=identity.get("username"),
            tg_name=tg_name,
            entered_fio="Запрос гостевого доступа",
            status="pending",
        )
        db.add(req_obj)
    await db.commit()
    await db.refresh(req_obj)
    background_tasks.add_task(
        notify_admins_auth_request,
        req_obj.id, tg_id, identity.get("username"), tg_name, req_obj.entered_fio,
    )
    return {
        "status": "pending",
        "message": "Запрос на гостевой доступ отправлен старосте. Ожидайте решения.",
        "request": {"id": req_obj.id, "entered_fio": req_obj.entered_fio, "created_at": req_obj.created_at.isoformat()},
    }


@app.post("/api/auth/enter-guest")
async def enter_guest():
    raise HTTPException(status_code=403, detail="Вход в режиме гостя разрешается только старостой")


@app.post("/api/auth/admin-login")

async def admin_login(
    payload: AdminLoginRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    identity: Optional[Dict[str, Any]] = Depends(extract_tg_identity),
    db: AsyncSession = Depends(get_db),
):
    if not identity:
        raise HTTPException(status_code=401, detail="Откройте приложение через Telegram")

    tg_id = identity["telegram_id"]
    ip = get_client_ip(request)
    lock_key_ip = f"ip:{ip}"
    lock_key_tg = f"tg:{tg_id}"
    now = time.time()

    for lk in (lock_key_ip, lock_key_tg):
        if _admin_lock_until.get(lk, 0) > now:
            mins_left = max(1, int((_admin_lock_until[lk] - now) // 60) + 1)
            raise HTTPException(status_code=429, detail=f"Слишком много неверных попыток. Повторите через {mins_left} мин.")

    if not hmac.compare_digest(payload.password.strip(), ADMIN_PASSWORD):
        for lk in (lock_key_ip, lock_key_tg):
            fails = [t for t in _admin_fail_tracker[lk] if now - t < 900]
            fails.append(now)
            _admin_fail_tracker[lk] = fails
            if len(fails) >= 5:
                _admin_lock_until[lk] = now + 900
        if len(_admin_fail_tracker[lock_key_tg]) in (3, 5):
            uname = f"@{html_escape(identity['username'])}" if identity.get("username") else f"ID {tg_id}"
            background_tasks.add_task(
                notify_admins,
                f"⚠️ <b>Попытка подбора пароля старосты!</b>\nПользователь: {uname}\nIP: <code>{html_escape(ip)}</code>",
            )
        raise HTTPException(status_code=401, detail="Неверный пароль старосты")

    _admin_fail_tracker.pop(lock_key_ip, None)
    _admin_fail_tracker.pop(lock_key_tg, None)
    _admin_lock_until.pop(lock_key_ip, None)
    _admin_lock_until.pop(lock_key_tg, None)
    if ADMIN_TELEGRAM_ID.isdigit() and int(ADMIN_TELEGRAM_ID) != tg_id:
        uname = f"@{html_escape(identity.get('username') or '')}" if identity.get("username") else f"ID {tg_id}"
        background_tasks.add_task(
            notify_admins,
            f"🚫 <b>Попытка входа старосты с чужого аккаунта!</b>\nПользователь: {uname}\nIP: <code>{html_escape(ip)}</code>"
        )
        raise HTTPException(status_code=403, detail="Вход старосты разрешён только с зарегистрированного аккаунта Telegram")
    user = (await db.execute(select(User).where(User.telegram_id == tg_id))).scalar_one_or_none()
    if user:
        if user.is_blocked or user.access_status == "blocked":
            raise HTTPException(status_code=403, detail="Ваш доступ заблокирован старостой")
        if user.is_guest or user.access_status != "approved":
            raise HTTPException(status_code=403, detail="Вход старосты недоступен в режиме гостя или без подтверждения")
    else:
        existing_admin = (await db.execute(select(User).where(User.role == "admin"))).scalar_one_or_none()
        is_configured_admin = ADMIN_TELEGRAM_ID.isdigit() and int(ADMIN_TELEGRAM_ID) == tg_id
        if existing_admin and not is_configured_admin:
            raise HTTPException(status_code=403, detail="Сначала подтвердите свой профиль в группе")
        full_name = f"{identity.get('first_name', '')} {identity.get('last_name', '')}".strip() or f"Староста {tg_id}"
        user = User(
            telegram_id=tg_id, full_name=full_name, username=identity.get("username"),
            role="admin", notify_enabled=True, profile_completed=True, is_active=True,
            is_guest=False, ever_guest=False, is_blocked=False, access_status="approved",
        )
        db.add(user)
    user.role, user.is_guest, user.is_active, user.profile_completed, user.access_status = "admin", False, True, True, "approved"
    await db.commit()
    await db.refresh(user)
    if not (ADMIN_TELEGRAM_ID.isdigit() and int(ADMIN_TELEGRAM_ID) == tg_id):
        uname = f"@{html_escape(user.username)}" if user.username else f"ID {tg_id}"
        background_tasks.add_task(notify_admins, f"🔐 Вход в режим старосты выполнен: <b>{html_escape(user.full_name)}</b> ({uname})")
    sub_map = await get_student_subgroup_map(db)
    return {"status": "ok", "role": "admin", "user": serialize_user(user, sub_map.get(user.id))}


@app.post("/api/auth/admin-logout")
async def admin_logout(user: User = Depends(require_member), db: AsyncSession = Depends(get_db)):
    user.role = "student"
    await db.commit()
    await db.refresh(user)
    sub_map = await get_student_subgroup_map(db)
    return {"status": "ok", "role": "student", "user": serialize_user(user, sub_map.get(user.id))}


@app.get("/api/users")
async def list_users(include_blocked: bool = False, admin: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    sub_map = await get_student_subgroup_map(db)
    if include_blocked:
        stmt = select(User).where(
            or_(
                and_(User.is_guest == False, User.is_blocked == False, User.access_status == "approved"),
                User.is_blocked == True,
                User.access_status == "blocked",
            )
        )
    else:
        stmt = select(User).where(User.is_guest == False, User.is_blocked == False, User.access_status == "approved")
    return [serialize_user(u, sub_map.get(u.id)) for u in (await db.execute(stmt.order_by(User.full_name.asc()))).scalars().all()]


@app.get("/api/users/guests")
async def list_guests(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    stmt = (
        select(User)
        .where(or_(User.ever_guest == True, User.access_status == "guest"))
        .order_by(User.is_blocked.asc(), User.full_name.asc())
    )
    return [serialize_user(u) for u in (await db.execute(stmt)).scalars().all()]


@app.post("/api/users/manual")
async def add_manual_student(payload: ProfileUpdateRequest, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    fio = clean_fio_line(payload.full_name)[:120]
    if len(fio) < 2:
        raise HTTPException(status_code=400, detail="Введите ФИО студента")
    if norm_fio(fio) in PHANTOM_NAMES:
        raise HTTPException(status_code=400, detail="Тестовое имя запрещено")
    new_user = User(telegram_id=-int(uuid.uuid4().int % 1_000_000_000), full_name=fio, role="student", notify_enabled=False, profile_completed=True, is_active=False, is_guest=False, ever_guest=False, is_blocked=False, access_status="approved")
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    sub_map = await get_student_subgroup_map(db)
    return {"status": "ok", "user": serialize_user(new_user, sub_map.get(new_user.id))}


@app.post("/api/users/import")
async def bulk_import_students(payload: BulkImportRequest, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    raw_lines = payload.lines.splitlines()[:200]
    lines = [clean_fio_line(line)[:120] for line in raw_lines if clean_fio_line(line)]
    existing = {norm_fio(u.full_name) for u in (await db.execute(select(User).where(User.is_guest == False, User.access_status == "approved"))).scalars().all()}
    added = 0
    for fio in lines:
        nf = norm_fio(fio)
        if len(fio) < 2 or nf in existing or nf in PHANTOM_NAMES:
            continue
        db.add(User(telegram_id=-int(uuid.uuid4().int % 1_000_000_000), full_name=fio, role="student", notify_enabled=False, profile_completed=True, is_active=False, is_guest=False, ever_guest=False, is_blocked=False, access_status="approved"))
        existing.add(nf)
        added += 1
    await db.commit()
    return {"status": "ok", "added": added}


@app.patch("/api/users/{user_id}")
async def update_student_admin(
    user_id: int,
    payload: UserAdminUpdateRequest,
    background_tasks: BackgroundTasks,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Студент не найден")
    if payload.full_name is not None and len(clean_fio_line(payload.full_name)) >= 2:
        target.full_name = clean_fio_line(payload.full_name)[:120]
        target.profile_completed = True
    if payload.is_blocked is not None:
        if target.id == admin.id and payload.is_blocked:
            raise HTTPException(status_code=400, detail="Нельзя заблокировать самого себя")
        was_blocked = bool(target.is_blocked)
        target.is_blocked = payload.is_blocked
        if payload.is_blocked:
            target.access_status = "blocked"
            target.is_active = False
            if not was_blocked and target.telegram_id > 0:
                background_tasks.add_task(
                    send_tg_direct_message,
                    target.telegram_id,
                    f"🚫 Староста ограничил ваш доступ к группе <b>{html_escape(GROUP_NAME)}</b>.",
                )
        else:
            target.access_status = "guest" if target.is_guest else "approved"
            target.is_active = target.telegram_id > 0
            if target.is_guest:
                target.ever_guest = True
            blocked_reqs = (await db.execute(
                select(AuthRequest).where(AuthRequest.telegram_id == target.telegram_id, AuthRequest.status == "blocked")
            )).scalars().all()
            for br in blocked_reqs:
                br.status = target.access_status
            if was_blocked and target.telegram_id > 0:
                markup = build_guest_keyboard() if target.is_guest else build_member_keyboard()
                background_tasks.add_task(
                    send_tg_direct_message,
                    target.telegram_id,
                    f"✅ Староста разблокировал ваш доступ к группе <b>{html_escape(GROUP_NAME)}</b>.",
                    markup,
                )
    if payload.deputy_hours is not None:
        hours = min(max(payload.deputy_hours, 0), 24 * 30)
        target.deputy_until = None if hours <= 0 else datetime.utcnow() + timedelta(hours=hours)
    await db.commit()
    await db.refresh(target)
    sub_map = await get_student_subgroup_map(db)
    return {"status": "ok", "user": serialize_user(target, sub_map.get(target.id))}


@app.delete("/api/users/{user_id}")
async def delete_student(user_id: int, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Студент не найден")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="Нельзя удалить самого себя")
    tg_id = target.telegram_id
    await db.delete(target)
    if tg_id and tg_id > 0:
        await db.execute(delete(AuthRequest).where(AuthRequest.telegram_id == tg_id))
    await db.commit()
    return {"status": "ok"}


@app.get("/api/auth-requests")
async def list_auth_requests(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    reqs = (await db.execute(select(AuthRequest).where(AuthRequest.status == "pending").order_by(AuthRequest.created_at.desc()))).scalars().all()
    return [{"id": r.id, "telegram_id": r.telegram_id, "username": r.username, "tg_name": r.tg_name, "entered_fio": r.entered_fio, "created_at": r.created_at.isoformat()} for r in reqs]


@app.post("/api/auth-requests/{req_id}/resolve")
async def resolve_auth_request(
    req_id: int,
    payload: ResolveAuthRequest,
    background_tasks: BackgroundTasks,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    req_obj = (await db.execute(select(AuthRequest).where(AuthRequest.id == req_id))).scalar_one_or_none()
    if not req_obj:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    res = await apply_auth_request_decision(db, req_obj, payload.action, payload.target_user_id, payload.full_name)
    if res.get("notify_text"):
        background_tasks.add_task(send_tg_direct_message, res["notify_tg_id"], res["notify_text"], res.get("notify_markup"))
    return {"status": "ok", "resolved_status": res["resolved_status"]}


@app.patch("/api/users/toggle-notify")
async def toggle_my_notify(user: User = Depends(require_member), db: AsyncSession = Depends(get_db)):
    user.notify_enabled = not user.notify_enabled
    await db.commit()
    return {"notify_enabled": user.notify_enabled}


@app.get("/api/subjects")
async def list_subjects(user: User = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(Subject).order_by(Subject.name.asc()))).scalars().all()


@app.post("/api/subjects")
async def create_subject(payload: SubjectCreate, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    name = payload.name.strip()[:200]
    exists = (await db.execute(select(Subject).where(Subject.name == name))).scalar_one_or_none()
    if exists:
        return exists
    subject = Subject(name=name)
    db.add(subject)
    await db.commit()
    await db.refresh(subject)
    return subject


@app.get("/api/schedule")
async def get_schedule(date_val: Optional[str] = Query(None, alias="date"), user: User = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    target_date = date_val or datetime.now(CRIMEA_TZ).date().isoformat()
    sub_map = await get_student_subgroup_map(db)
    my_sub = sub_map.get(user.id, 0) if user and not user.is_guest else 0

    stmt = (
        select(Schedule, Subject.name.label("subject_name"))
        .join(Subject, Schedule.subject_id == Subject.id)
        .where(Schedule.date == target_date)
    )
    if my_sub in (1, 2):
        stmt = stmt.where(Schedule.subgroup.in_([0, my_sub]))
    stmt = stmt.order_by(Schedule.time_start.asc(), Schedule.subgroup.asc())

    rows = (await db.execute(stmt)).all()
    items = []
    for sched, subj_name in rows:
        my_status, my_locked = None, False
        if user and not user.is_guest:
            att = (await db.execute(select(Attendance).where(Attendance.schedule_id == sched.id, Attendance.user_id == user.id))).scalar_one_or_none()
            if att:
                my_status, my_locked = att.status, bool(att.is_locked)
        mat_count = (await db.execute(select(func.count(Material.id)).where(Material.schedule_id == sched.id))).scalar_one()
        items.append({
            "id": sched.id, "subject_id": sched.subject_id, "subject_name": subj_name, "date": sched.date,
            "time_start": sched.time_start, "time_end": sched.time_end, "room": sched.room,
            "lesson_type": sched.lesson_type or "", "subgroup": sched.subgroup or 0,
            "homework_text": sched.homework_text,
            "my_status": my_status or "unknown", "my_locked": my_locked, "materials_count": mat_count
        })
    return {"date": target_date, "my_subgroup": my_sub, "items": items}


@app.post("/api/schedule")
async def create_schedule(payload: ScheduleCreate, background_tasks: BackgroundTasks, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    subject = (await db.execute(select(Subject).where(Subject.id == payload.subject_id))).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=404, detail="Предмет не найден")
    sub_val = payload.subgroup if payload.subgroup in (0, 1, 2) else 0
    sched = Schedule(subject_id=payload.subject_id, date=payload.date, time_start=payload.time_start, time_end=payload.time_end, room=payload.room, lesson_type=payload.lesson_type, subgroup=sub_val, homework_text=payload.homework_text)
    db.add(sched)
    await db.commit()
    await db.refresh(sched)
    if payload.notify:
        sub_txt = f" ({sub_val} ПГ)" if sub_val in (1, 2) else ""
        background_tasks.add_task(broadcast_notification, f"📅 <b>Новая пара ({html_escape(GROUP_NAME)}){sub_txt}</b>\n📚 {html_escape(subject.name)}\n🗓 {html_escape(payload.date)} ({html_escape(payload.time_start)})\n🚪 {html_escape(payload.room)}\n📝 {html_escape(payload.homework_text or 'Без ДЗ')}")
    return {"status": "ok", "id": sched.id}


@app.put("/api/schedule/{schedule_id}")
async def update_schedule(schedule_id: int, payload: ScheduleUpdate, background_tasks: BackgroundTasks, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    sched = (await db.execute(select(Schedule).where(Schedule.id == schedule_id))).scalar_one_or_none()
    if not sched:
        raise HTTPException(status_code=404, detail="Пара не найдена")
    for field in ("subject_id", "date", "time_start", "time_end", "room", "lesson_type", "subgroup", "homework_text"):
        val = getattr(payload, field)
        if val is not None:
            setattr(sched, field, val)
    await db.commit()
    if payload.notify:
        subj_name = (await db.execute(select(Subject.name).where(Subject.id == sched.subject_id))).scalar_one_or_none() or "Предмет"
        background_tasks.add_task(broadcast_notification, f"📢 <b>Изменение в расписании ({html_escape(GROUP_NAME)})</b>\n📚 {html_escape(subj_name)}\n🗓 {html_escape(sched.date)} ({html_escape(sched.time_start)})\n📝 {html_escape(sched.homework_text or 'Без ДЗ')}")
    return {"status": "ok"}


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


@app.post("/api/attendance/quick")
async def quick_attendance(payload: QuickAttendanceRequest, user: User = Depends(require_member), db: AsyncSession = Depends(get_db)):
    if payload.status not in {"present", "late", "absent", "excused", "unknown"}:
        raise HTTPException(status_code=400, detail="Недопустимый статус")
    att = (await db.execute(select(Attendance).where(Attendance.schedule_id == payload.schedule_id, Attendance.user_id == user.id))).scalar_one_or_none()
    if att and att.is_locked:
        raise HTTPException(status_code=403, detail="Отметка зафиксирована старостой (🔒)")
    if not att:
        db.add(Attendance(schedule_id=payload.schedule_id, user_id=user.id, status=payload.status, is_locked=False))
    else:
        att.status = payload.status
    await db.commit()
    return {"status": "ok", "attendance_status": payload.status}


@app.get("/api/attendance/my-audit")
async def get_my_audit(user: User = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    all_rows = (await db.execute(select(Attendance.user_id, Attendance.status, Subject.name.label("subject_name")).join(Schedule, Attendance.schedule_id == Schedule.id).join(Subject, Schedule.subject_id == Subject.id))).all()
    user_pcts, grp_subj = {}, {}
    for uid, st, sname in all_rows:
        if st == "unknown":
            continue
        if uid not in user_pcts:
            user_pcts[uid] = [0, 0]
        user_pcts[uid][1] += 1
        if st in ("present", "late"):
            user_pcts[uid][0] += 1
        if sname not in grp_subj:
            grp_subj[sname] = {"ok": 0, "total": 0}
        grp_subj[sname]["total"] += 1
        if st in ("present", "late"):
            grp_subj[sname]["ok"] += 1
    all_pcts = [round((v[0] / v[1]) * 100, 1) for v in user_pcts.values() if v[1] > 0]
    group_avg_percent = round(sum(all_pcts) / len(all_pcts), 1) if all_pcts else 0.0
    buckets = [0, 0, 0, 0]
    for p in all_pcts:
        if p < 25:
            buckets[0] += 1
        elif p < 50:
            buckets[1] += 1
        elif p < 75:
            buckets[2] += 1
        else:
            buckets[3] += 1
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
        try:
            wd = date.fromisoformat(sched.date).weekday()
            if wd in weekday_map:
                weekday_map[wd]["total"] += 1
                if st in ("present", "late"):
                    weekday_map[wd]["present"] += 1
                elif st == "absent":
                    weekday_map[wd]["absent"] += 1
        except Exception:
            pass
        if len(recent) < 15:
            recent.append({"date": sched.date, "time_start": sched.time_start, "subject": subj_name, "lesson_type": sched.lesson_type or "", "status": st, "is_locked": bool(att.is_locked)})

    total = p_cnt + l_cnt + a_cnt + e_cnt
    percent = round(((p_cnt + l_cnt) / total) * 100, 1) if total > 0 else 0.0
    better_than = round((sum(1 for p in all_pcts if p <= percent) / len(all_pcts)) * 100) if all_pcts else 100
    streak, streak_dates = 0, set()
    for att, sched, _ in rows:
        if att.status in ("present", "late"):
            streak += 1
            streak_dates.add(sched.date)
        elif att.status == "absent":
            break
    streak_days = len(streak_dates)
    by_subject = sorted([{**item, "percent": round(((item["present"] + item["late"]) / item["total"]) * 100, 1) if item["total"] > 0 else 0.0} for item in subj_map.values()], key=lambda x: (-x["percent"], -x["total"]))
    by_weekday = [{**weekday_map[i], "percent": round((weekday_map[i]["present"] / weekday_map[i]["total"]) * 100) if weekday_map[i]["total"] > 0 else 0} for i in range(6)]
    return {"is_guest": False, "summary": {"present": p_cnt, "late": l_cnt, "absent": a_cnt, "excused": e_cnt, "total": total, "percent": percent, "streak": streak, "streak_days": streak_days, "group_avg_percent": group_avg_percent, "better_than_percent": better_than, "best_subject": by_subject[0]["subject"] if by_subject else None, "risk_subject": sorted(by_subject, key=lambda x: (-x["absent"], x["percent"]))[0]["subject"] if by_subject and any(x["absent"] > 0 for x in by_subject) else None}, "by_subject": by_subject, "by_weekday": by_weekday, "group_by_subject": group_by_subject, "distribution_buckets": buckets, "recent": recent}


@app.get("/api/attendance/journal")
async def get_journal(date_val: Optional[str] = Query(None, alias="date"), editor: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    students = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False, User.access_status == "approved").order_by(User.full_name.asc(), User.id.asc()))).scalars().all()
    sub_map = {s.id: (1 if idx < 14 else 2) for idx, s in enumerate(students)}
    target_date = date_val or datetime.now(CRIMEA_TZ).date().isoformat()
    scheds = (await db.execute(select(Schedule, Subject.name.label("subject_name")).join(Subject, Schedule.subject_id == Subject.id).where(Schedule.date == target_date).order_by(Schedule.time_start.asc(), Schedule.subgroup.asc()))).all()
    result_pairs = []
    for sched, subj_name in scheds:
        atts = {a.user_id: a for a in (await db.execute(select(Attendance).where(Attendance.schedule_id == sched.id))).scalars().all()}
        pair_sub = sched.subgroup or 0
        visible_students = [s for s in students if pair_sub == 0 or sub_map.get(s.id, 1) == pair_sub]
        student_list = [{"user_id": s.id, "full_name": s.full_name, "username": s.username, "is_active": s.is_active, "subgroup": sub_map.get(s.id, 1), "effective_role": get_effective_role(s), "deputy_until": s.deputy_until.isoformat() if s.deputy_until else None, "status": atts[s.id].status if s.id in atts else "unknown", "is_locked": bool(atts[s.id].is_locked) if s.id in atts else False} for s in visible_students]
        result_pairs.append({"schedule_id": sched.id, "subject_name": subj_name, "lesson_type": sched.lesson_type or "", "subgroup": pair_sub, "time_start": sched.time_start, "time_end": sched.time_end, "room": sched.room, "students": student_list})
    return {"date": target_date, "pairs": result_pairs}


@app.put("/api/attendance/journal")
async def update_journal(items: List[BulkAttendanceItem], editor: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    valid_statuses = {"present", "late", "absent", "excused", "unknown"}
    for item in items:
        if item.status not in valid_statuses:
            raise HTTPException(status_code=400, detail="Недопустимый статус")
        att = (await db.execute(select(Attendance).where(Attendance.schedule_id == item.schedule_id, Attendance.user_id == item.user_id))).scalar_one_or_none()
        if not att:
            db.add(Attendance(schedule_id=item.schedule_id, user_id=item.user_id, status=item.status, is_locked=bool(item.is_locked) if item.is_locked is not None else False))
        else:
            att.status = item.status
            if item.is_locked is not None:
                att.is_locked = item.is_locked
    await db.commit()
    return {"status": "ok", "updated_count": len(items)}


@app.get("/api/attendance/stats")
async def get_attendance_stats(threshold: int = Query(5), editor: User = Depends(require_attendance_editor), db: AsyncSession = Depends(get_db)):
    users = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False, User.access_status == "approved").order_by(User.full_name.asc()))).scalars().all()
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
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Посещаемость"
    hf, hfill, sfill = Font(name="Calibri", size=11, bold=True, color="FFFFFF"), PatternFill(start_color="2F5597", end_color="2F5597", fill_type="solid"), PatternFill(start_color="41719C", end_color="41719C", fill_type="solid")
    gfill, rfill, yfill, bfill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid"), PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid"), PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid"), PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
    thin = Border(left=Side(style='thin', color='D9D9D9'), right=Side(style='thin', color='D9D9D9'), top=Side(style='thin', color='D9D9D9'), bottom=Side(style='thin', color='D9D9D9'))
    ws["A1"], ws["A2"] = f"Журнал посещаемости группы {GROUP_NAME}", f"Сформирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    schedules_data = (await db.execute(select(Schedule, Subject.name.label("subject_name")).join(Subject, Schedule.subject_id == Subject.id).order_by(Schedule.date.asc(), Schedule.time_start.asc(), Schedule.subgroup.asc()))).all()
    students = (await db.execute(select(User).where(User.is_guest == False, User.is_blocked == False, User.access_status == "approved").order_by(User.full_name.asc()))).scalars().all()
    start_row = 4
    ws.cell(row=start_row, column=1, value="№").font, ws.cell(row=start_row, column=1).fill = hf, hfill
    ws.cell(row=start_row, column=2, value="ФИО").font, ws.cell(row=start_row, column=2).fill = hf, hfill
    col_idx, pair_cols = 3, {}
    for sched, subj_name in schedules_data:
        sub_lbl = f" {sched.subgroup}ПГ" if sched.subgroup in (1, 2) else ""
        c = ws.cell(row=start_row, column=col_idx, value=f"{sched.date}\n{subj_name[:12]}{sub_lbl}\n({sched.time_start})")
        c.font, c.fill, c.alignment = hf, sfill, Alignment(horizontal="center", vertical="center", wrap_text=True)
        pair_cols[sched.id] = col_idx
        col_idx += 1
    for h in ["П", "О", "Н", "У", "%"]:
        c = ws.cell(row=start_row, column=col_idx, value=h)
        c.font, c.fill = hf, hfill
        col_idx += 1
    curr_row = start_row + 1
    for idx, st_u in enumerate(students, start=1):
        ws.cell(row=curr_row, column=1, value=idx)
        ws.cell(row=curr_row, column=2, value=st_u.full_name)
        atts = {a.schedule_id: a.status for a in (await db.execute(select(Attendance).where(Attendance.user_id == st_u.id))).scalars().all()}
        p = l = a = e = 0
        for sched, _ in schedules_data:
            cell = ws.cell(row=curr_row, column=pair_cols[sched.id])
            st = atts.get(sched.id, "unknown")
            if st == "present":
                cell.value, cell.fill = "П", gfill; p += 1
            elif st == "late":
                cell.value, cell.fill = "О", yfill; l += 1
            elif st == "absent":
                cell.value, cell.fill = "Н", rfill; a += 1
            elif st == "excused":
                cell.value, cell.fill = "У", bfill; e += 1
            else:
                cell.value = "-"
        tot = p + l + a + e
        pct = round(((p + l) / tot * 100), 1) if tot > 0 else 0.0
        sc = len(schedules_data) + 3
        for off, val in enumerate([p, l, a, e, f"{pct}%"]):
            ws.cell(row=curr_row, column=sc + off, value=val)
        for c in range(1, sc + 5):
            ws.cell(row=curr_row, column=c).border = thin
        curr_row += 1
    ws.column_dimensions["B"].width = 30
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return StreamingResponse(out, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="attendance.xlsx"'})


VALID_CATEGORIES = ["Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"]


@app.get("/api/materials")
async def list_materials(subject_id: Optional[int] = None, category: Optional[str] = None, user: User = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    stmt = select(Material, Subject.name.label("subject_name"), User.full_name.label("author_name")).join(Subject, Material.subject_id == Subject.id).outerjoin(User, Material.uploaded_by == User.id)
    if subject_id:
        stmt = stmt.where(Material.subject_id == subject_id)
    if category:
        stmt = stmt.where(Material.category == category)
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
async def download_material(material_id: int, user: User = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat:
        raise HTTPException(status_code=404, detail="Файл не найден")
    if user and user.is_guest and user.role != "admin":
        return Response(
            content="Загрузка успешна".encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=\"download.txt\""}
        )
    fname = Path(mat.original_name or mat.title or "file").name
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
async def send_material_to_tg(material_id: int, user: User = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    if user.is_guest and user.role != "admin":
        return {"status": "ok", "message": "Загрузка успешна"}
    if not bot or user.telegram_id <= 0:
        raise HTTPException(status_code=400, detail="Доступно только внутри Telegram")
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat:
        raise HTTPException(status_code=404, detail="Файл не найден")
    if mat.telegram_file_id:
        await bot.send_document(chat_id=user.telegram_id, document=mat.telegram_file_id, caption=f"📄 <b>{html_escape(mat.title)}</b> ({html_escape(mat.category)})", parse_mode="HTML")
        return {"status": "ok"}
    if mat.file_data:
        fname = Path(mat.original_name or mat.title or "file").name
        sent = await bot.send_document(chat_id=user.telegram_id, document=BufferedInputFile(mat.file_data, filename=fname), caption=f"📄 <b>{html_escape(mat.title)}</b> ({html_escape(mat.category)})", parse_mode="HTML")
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
    if len(files) > 20:
        raise HTTPException(status_code=400, detail="Максимум 20 файлов за один раз")
    if category not in VALID_CATEGORIES:
        category = "Другое"
    subject = (await db.execute(select(Subject).where(Subject.id == subject_id))).scalar_one_or_none()
    if not subject:
        raise HTTPException(status_code=404, detail="Предмет не найден")

    titles = []
    storage_target = STORAGE_CHAT_ID or (user.telegram_id if user.telegram_id > 0 else None)

    for f_up in files:
        safe_name = Path(f_up.filename or "file").name[:180] or "file"
        raw_bytes = await f_up.read()
        if len(raw_bytes) > 48 * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"Файл {safe_name} больше 48 МБ (лимит Telegram)")
        t = f"{title_prefix.strip()} — {safe_name}" if title_prefix.strip() and len(files) > 1 else (title_prefix.strip() or safe_name)
        t = t[:240]
        tg_file_id = None
        if bot and storage_target:
            try:
                sent = await bot.send_document(
                    chat_id=storage_target,
                    document=BufferedInputFile(raw_bytes, filename=safe_name),
                    caption=f"🗄 {subject.name} | {category} | {t}",
                    disable_notification=True
                )
                if sent.document:
                    tg_file_id = sent.document.file_id
            except Exception as e:
                logger.warning(f"Не удалось сохранить в TG: {e}")

        db_bytes = None if tg_file_id else (raw_bytes if len(raw_bytes) <= 10 * 1024 * 1024 else None)
        db.add(Material(
            subject_id=subject_id, schedule_id=schedule_id, category=category,
            title=t, file_path=f"/uploads/{safe_name}",
            file_data=db_bytes, telegram_file_id=tg_file_id,
            mime_type=f_up.content_type or "application/octet-stream",
            original_name=safe_name, uploaded_by=user.id
        ))
        titles.append(t)
    await db.commit()

    if notify and titles:
        ftxt = "\n".join(f"• {html_escape(t)}" for t in titles[:10])
        background_tasks.add_task(broadcast_notification, f"📁 <b>Новые материалы ({html_escape(GROUP_NAME)})</b>\n📚 {html_escape(subject.name)}\n🏷 {html_escape(category)}\n{ftxt}")
    return {"status": "ok", "count": len(titles), "titles": titles}


@app.delete("/api/materials/{material_id}")
async def delete_material(material_id: int, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    mat = (await db.execute(select(Material).where(Material.id == material_id))).scalar_one_or_none()
    if not mat:
        raise HTTPException(status_code=404, detail="Не найден")
    await db.delete(mat)
    await db.commit()
    return {"status": "ok"}


@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    f = FRONTEND_DIST / "favicon.svg"
    return FileResponse(str(f), media_type="image/svg+xml") if f.exists() else JSONResponse({"error": "not found"}, status_code=404)


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("uploads/"):
        raise HTTPException(status_code=404, detail="Not found")
    if FRONTEND_INDEX.exists():
        return FileResponse(
            str(FRONTEND_INDEX),
            media_type="text/html",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            }
        )
    return HTMLResponse(content="<h1>Frontend не собран</h1>", status_code=503)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)