#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ТАЙМСЛОТ — итоговый коллектор (облачный, без локальных демонов).
Запуск в GitHub Actions / по расписанию:
  1) Читает sources_v2.json (или sources.json).
  2) Подтягивает актуальные события из API (Timepad) и открытых TG-превью (t.me/s/...).
  3) Подмешивает свежие manual_events из Cloudflare KV AFISHA (туда падают авто-пересылки).
  4) Нормализует URL (убирает utm/fbclid/gclid/якоря, блокирует приватные IP / SSRF).
  5) Отсекает прошедшие события, чистит HTML, убирает дубли.
  6) Записывает events и collector_meta в KV AFISHA.

Переменные окружения (Secrets):
  CF_ACCOUNT_ID    — Account ID Cloudflare
  CF_KV_NAMESPACE  — Namespace ID для AFISHA
  CF_API_TOKEN     — API Token с правами Workers KV Storage:Edit
  TIMEPAD_TOKEN    — (необязательно) токен Timepad API, если нужен расширенный лимит
"""

import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "")
CF_KV_NAMESPACE = os.environ.get("CF_KV_NAMESPACE", "")
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "")
TIMEPAD_TOKEN = os.environ.get("TIMEPAD_TOKEN", "")

USER_AGENT = "Mozilla/5.0 (compatible; TimeslotBot/1.0)"
TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "yclid", "ref"}
BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"}

MONTHS = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}
DATE_DOT_RE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{2})(?:\.(\d{4}|\d{2}))?(?!\d)")
DATE_WORD_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s+(января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+(\d{4}))?",
    re.IGNORECASE,
)
TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)")
URL_RE = re.compile(r"https?://[^\s<>)\]]+", re.IGNORECASE)


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(str(text))
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"</?[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def is_private_host(host: str) -> bool:
    h = host.strip("[]").lower()
    if h in BLOCKED_HOSTS or h.endswith(".local") or h.endswith(".internal"):
        return True
    parts = h.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        if a == 10 or a == 127 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168) or (a == 169 and b == 254):
            return True
    if h.startswith(("fc", "fd", "fe80:")):
        return True
    return False


def normalize_url(raw_url: str) -> str:
    if not raw_url:
        return ""
    try:
        p = urllib.parse.urlparse(raw_url.strip())
    except Exception:
        return ""
    if p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname:
        return ""
    if is_private_host(p.hostname):
        return ""
    clean_q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if k.lower() not in TRACKING_PARAMS]
    path = re.sub(r"/+$", "", p.path) or ""
    return urllib.parse.urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", urllib.parse.urlencode(clean_q), ""))


def http_get(url: str, headers: dict | None = None, timeout: int = 15) -> str:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def kv_get_json(key: str):
    if not (CF_ACCOUNT_ID and CF_KV_NAMESPACE and CF_API_TOKEN):
        return []
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/{key}"
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {CF_API_TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []


def kv_put_json(key: str, payload) -> None:
    raw = json.dumps(payload, ensure_ascii=False)
    if not (CF_ACCOUNT_ID and CF_KV_NAMESPACE and CF_API_TOKEN):
        print(f"[DRY RUN] {key}: {len(raw)} bytes")
        return
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/{key}"
    )
    req = urllib.request.Request(
        url,
        data=raw.encode("utf-8"),
        method="PUT",
        headers={
            "Authorization": f"Bearer {CF_API_TOKEN}",
            "Content-Type": "application/json; charset=utf-8",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status >= 300:
            raise RuntimeError(f"KV PUT {key} failed: {resp.status}")


def map_timepad_cat(categories: list) -> str:
    joined = " ".join(str(c.get("name", "")).lower() for c in (categories or []))
    if any(k in joined for k in ("бизнес", "ит", "it", "стартап", "маркетинг")):
        return "business"
    if any(k in joined for k in ("концерт", "музык", "шоу", "вечерин")):
        return "music"
    if any(k in joined for k in ("выставк", "искусств", "театр", "кино", "экскурс")):
        return "culture"
    if any(k in joined for k in ("лекци", "наук", "образован", "мастер-класс", "курс")):
        return "edu"
    if any(k in joined for k in ("спорт", "бег", "йог", "турнир")):
        return "sport"
    if any(k in joined for k in ("дет", "семь")):
        return "kids"
    return "business"


def fetch_timepad_city(city_code: str, timepad_city: str, limit: int = 30) -> list[dict]:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    params = urllib.parse.urlencode({
        "cities": timepad_city,
        "starts_at_min": f"{today}T00:00:00+03:00",
        "limit": limit,
        "sort": "+starts_at",
        "fields": "location,categories",
    })
    url = f"https://api.timepad.ru/v1/events.json?{params}"
    headers = {"Authorization": f"Bearer {TIMEPAD_TOKEN}"} if TIMEPAD_TOKEN else {}
    raw = http_get(url, headers=headers, timeout=20)
    data = json.loads(raw)
    out = []
    for ev in data.get("values", []):
        title = clean_text(ev.get("name", ""))[:140]
        starts = str(ev.get("starts_at", ""))
        if not title or len(starts) < 10:
            continue
        s = starts[:10]
        t_start = starts[11:16] if len(starts) >= 16 else ""
        loc = ev.get("location") or {}
        place = clean_text(loc.get("address") or loc.get("city") or "")[:120]
        out.append({
            "title": title,
            "s": s,
            "e": s,
            "t_start": t_start,
            "t_end": "",
            "city": city_code,
            "area": "",
            "place": place,
            "url": normalize_url(ev.get("url", "")),
            "src": "api:timepad",
            "price": "",
            "price_type": "unknown",
            "reg": True,
            "cat": map_timepad_cat(ev.get("categories")),
        })
    return out


def fetch_tg_web(url: str, city_code: str, src_id: str) -> list[dict]:
    raw_html = http_get(url, timeout=15)
    today_dt = datetime.now(timezone.utc)
    today_iso = today_dt.strftime("%Y-%m-%d")
    blocks = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', raw_html, flags=re.S)
    out = []
    for blk in blocks[-25:]:
        text = clean_text(re.sub(r"<br\s*/?>", "\n", blk, flags=re.I))
        if len(text) < 10:
            continue
        date_iso = ""
        m_dot = DATE_DOT_RE.search(text)
        if m_dot:
            d, mo, y = int(m_dot.group(1)), int(m_dot.group(2)), m_dot.group(3)
            year = int(y) + (2000 if y and len(y) == 2 else 0) if y else today_dt.year
            try:
                dt = datetime(year, mo, d)
                if not y and dt.date() < (today_dt.date() - timedelta(days=3)):
                    dt = datetime(year + 1, mo, d)
                date_iso = dt.strftime("%Y-%m-%d")
            except ValueError:
                pass
        else:
            m_word = DATE_WORD_RE.search(text)
            if m_word:
                d, mo_word, y = int(m_word.group(1)), m_word.group(2).lower(), m_word.group(3)
                mo = next((num for pref, num in MONTHS.items() if mo_word.startswith(pref)), None)
                if mo:
                    year = int(y) if y else today_dt.year
                    try:
                        dt = datetime(year, mo, d)
                        if not y and dt.date() < (today_dt.date() - timedelta(days=3)):
                            dt = datetime(year + 1, mo, d)
                        date_iso = dt.strftime("%Y-%m-%d")
                    except ValueError:
                        pass
        if not date_iso or date_iso < today_iso:
            continue

        t_match = TIME_RE.search(text)
        t_start = f"{int(t_match.group(1)):02d}:{t_match.group(2)}" if t_match else ""
        urls = URL_RE.findall(blk)
        ev_url = normalize_url(urls[0].rstrip(".,;:)\"")) if urls else normalize_url(url)
        title = clean_text(URL_RE.sub("", text))[:140]
        if len(title) < 4:
            continue
        out.append({
            "title": title,
            "s": date_iso,
            "e": date_iso,
            "t_start": t_start,
            "t_end": "",
            "city": city_code,
            "area": "",
            "place": "",
            "url": ev_url,
            "src": f"tg_web:{src_id}",
            "price": "",
            "price_type": "unknown",
            "reg": False,
            "cat": "business" if "business" in src_id or "it_" in src_id else "culture",
        })
    return out


def main() -> int:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cfg_path = Path("sources_v2.json") if Path("sources_v2.json").exists() else Path("sources.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {"cities": {}}

    manual_events = kv_get_json("manual_events")
    if not isinstance(manual_events, list):
        manual_events = []
    fresh_manual = [e for e in manual_events if (e.get("e") or e.get("s") or "") >= today]

    collected: list[dict] = []
    ok_count = 0
    failed_count = 0

    # 1. Timepad API по городам
    tp_map = {
        "msk": "Москва",
        "spb": "Санкт-Петербург",
        "sam": "Самара",
        "ore": "Оренбург",
    }
    for code, cname in tp_map.items():
        try:
            evs = fetch_timepad_city(code, cname, limit=25)
            collected.extend(evs)
            ok_count += 1
        except Exception as e:
            failed_count += 1
            print(f"[WARN] timepad {code}: {e}", file=sys.stderr)

    # 2. Публичные TG-превью (t.me/s/...) из sources_v2.json
    for city_code, city_data in cfg.get("cities", {}).items():
        if city_code == "federal":
            continue
        for src in city_data.get("sources", []):
            if not src.get("enabled") or src.get("type") != "tg_web":
                continue
            try:
                evs = fetch_tg_web(src["url"], city_code, src["id"])
                collected.extend(evs)
                ok_count += 1
            except Exception as e:
                failed_count += 1
                print(f"[WARN] tg_web {src['id']}: {e}", file=sys.stderr)

    # 3. Склейка и дедупликация
    seen = set()
    deduped = []
    for e in (fresh_manual + collected):
        title = clean_text(e.get("title", ""))[:140]
        s = str(e.get("s", "")).strip()
        if not title or not s or (e.get("e") or s) < today:
            continue
        key = f"{re.sub(r'[^a-zа-яё0-9]+', ' ', title.lower()).strip()[:60]}|{s}|{e.get('t_start', '')}"
        if key in seen:
            continue
        seen.add(key)
        item = dict(e)
        item["title"] = title
        item["place"] = clean_text(e.get("place", ""))[:120]
        item["area"] = clean_text(e.get("area", ""))[:60]
        item["url"] = normalize_url(e.get("url", ""))
        deduped.append(item)

    deduped.sort(key=lambda x: f"{x.get('s', '')} {x.get('t_start', '99:99')}")

    meta = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_events": len(deduped),
        "manual_count": len(fresh_manual),
        "ok_count": ok_count,
        "failed_count": failed_count,
    }

    kv_put_json("events", deduped)
    kv_put_json("collector_meta", meta)
    print(f"Готово. Актуальных событий: {len(deduped)} (ok={ok_count}, fail={failed_count})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
