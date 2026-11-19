"""
kfu_parser.py — Парсер расписания КФУ для группы С-б-о-261.

API КФУ: https://cfuv.ru/wp-json/cfu/v1/sched/
- GET index       → { bells, weeks:{ch:[...понедельники], nch:[...]}, now:{parity, mon, ...}, groups:{...} }
- GET group?code= → { код, занятия:[{день, пара, чётность, предмет, вид, преподаватели, аудитория, корпус}] }
"""

import ssl
import json
import logging
import asyncio
from datetime import date, timedelta
from typing import List, Dict, Any, Tuple
from urllib.parse import quote
import urllib.request
import urllib.error

logger = logging.getLogger("kfu_parser")

KFU_BASE = "https://cfuv.ru/wp-json/cfu/v1/sched/"
GROUP_CODE = "С-б-о-261"
WEEKS_AHEAD = 8  # Сколько недель вперёд загружать расписание

# SSL контекст — TLS 1.2 (cfuv.ru не работает с TLS 1.3)
_ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE
_ssl_ctx.maximum_version = ssl.TLSVersion.TLSv1_2

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0",
    "Accept": "application/json",
    "Accept-Language": "ru-RU,ru;q=0.9",
}


def _fetch_sync(url: str) -> Any:
    """Синхронный HTTP GET, возвращает распарсенный JSON или выбрасывает исключение."""
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, context=_ssl_ctx, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} for {url}: {body[:200]}")
    except Exception as e:
        raise RuntimeError(f"Fetch error {url}: {e}")


async def fetch_json(url: str) -> Any:
    """Асинхронная обёртка над _fetch_sync (выполняет в thread pool)."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _fetch_sync, url)


def monday_of(d: date) -> date:
    """Возвращает понедельник недели, содержащей дату d."""
    return d - timedelta(days=d.weekday())


def is_even_week(mon: date, ch_mondays: List[str]) -> bool:
    """Проверяет, является ли неделя (понедельник = mon) чётной."""
    return mon.isoformat() in ch_mondays


def build_dates_for_lesson(
    lesson: Dict[str, Any],
    bells_map: Dict[int, Tuple[str, str]],
    ch_mondays: List[str],
    start_date: date,
    end_date: date,
) -> List[Dict[str, Any]]:
    """Раскладывает одно занятие (шаблон из расписания) в конкретные даты."""
    results = []

    day_num = lesson.get("день", 0)
    pair_num = lesson.get("пара", 0)
    parity = lesson.get("чётность", "обе")
    subject = lesson.get("предмет", "")
    lesson_type = lesson.get("вид", "")
    teachers = lesson.get("преподаватели", [])
    teacher_str = ", ".join(teachers) if teachers else ""
    room = lesson.get("аудитория", "")
    building = lesson.get("корпус", "")
    full_room = f"{room}, {building}".strip(", ") if building else room

    if pair_num not in bells_map:
        logger.warning(f"Нет времени для пары {pair_num}, пропускаем")
        return []

    time_start, time_end = bells_map[pair_num]

    if parity == "дата":
        date_str = lesson.get("дата", "")
        if date_str:
            try:
                lesson_date = date.fromisoformat(date_str)
                if start_date <= lesson_date <= end_date:
                    results.append({
                        "date": lesson_date.isoformat(),
                        "time_start": time_start,
                        "time_end": time_end,
                        "subject": subject,
                        "lesson_type": lesson_type,
                        "teacher": teacher_str,
                        "room": full_room,
                        "parity": parity,
                    })
            except ValueError:
                logger.warning(f"Неверный формат даты: {date_str}")
        return results

    current_monday = monday_of(start_date)
    while current_monday <= end_date:
        lesson_date = current_monday + timedelta(days=day_num - 1)

        if start_date <= lesson_date <= end_date:
            week_is_even = is_even_week(current_monday, ch_mondays)

            include = False
            if parity == "обе":
                include = True
            elif parity == "чёт" and week_is_even:
                include = True
            elif parity == "нечёт" and not week_is_even:
                include = True

            if include:
                results.append({
                    "date": lesson_date.isoformat(),
                    "time_start": time_start,
                    "time_end": time_end,
                    "subject": subject,
                    "lesson_type": lesson_type,
                    "teacher": teacher_str,
                    "room": full_room,
                    "parity": parity,
                })

        current_monday += timedelta(weeks=1)

    return results


async def fetch_kfu_schedule(
    group_code: str = GROUP_CODE,
    weeks_ahead: int = WEEKS_AHEAD,
) -> Dict[str, Any]:
    """Скачивает и разворачивает расписание группы на weeks_ahead недель вперёд."""
    logger.info("Загружаем index КФУ...")
    idx = await fetch_json(KFU_BASE + "index")

    bells_map: Dict[int, Tuple[str, str]] = {}
    for bell in idx.get("bells", []):
        p = bell.get("пара")
        if p is not None:
            bells_map[int(p)] = (bell["начало"], bell["конец"])

    weeks_data = idx.get("weeks", {})
    ch_mondays: List[str] = weeks_data.get("ch", [])

    logger.info(f"Загружаем расписание группы {group_code}...")
    group_url = KFU_BASE + "group?code=" + quote(group_code)
    group_data = await fetch_json(group_url)

    if not isinstance(group_data, dict) or "занятия" not in group_data:
        raise RuntimeError(f"Неожиданный формат ответа: {str(group_data)[:200]}")

    lessons_template = group_data.get("занятия", [])
    logger.info(f"Шаблон занятий: {len(lessons_template)} записей")

    today = date.today()
    start_date = monday_of(today)
    end_date = start_date + timedelta(weeks=weeks_ahead) - timedelta(days=1)

    all_lessons = []
    for lesson in lessons_template:
        expanded = build_dates_for_lesson(lesson, bells_map, ch_mondays, start_date, end_date)
        all_lessons.extend(expanded)

    # Объединяем подгруппы (одинаковые дата + время + предмет) в одну карточку с обеими аудиториями
    merged: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for item in all_lessons:
        key = (item["date"], item["time_start"], item["subject"].strip())
        if key not in merged:
            merged[key] = item
        else:
            if item["room"] and item["room"] not in merged[key]["room"]:
                merged[key]["room"] = f"{merged[key]['room']} | {item['room']}"
            if item["teacher"] and item["teacher"] not in merged[key]["teacher"]:
                merged[key]["teacher"] = f"{merged[key]['teacher']} / {item['teacher']}"
    all_lessons = list(merged.values())

    all_lessons.sort(key=lambda x: (x["date"], x["time_start"]))

    logger.info(f"Итого конкретных занятий: {len(all_lessons)}")

    return {
        "lessons": all_lessons,
        "total": len(all_lessons),
        "group_code": group_code,
        "updated_at": today.isoformat(),
    }