#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ТАЙМСЛОТ — релизный коллектор (GitHub Actions / cron).
Пишет в KV AFISHA:
  - events
  - collector_meta
  - collector_runs
"""

import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CF_ACCOUNT_ID = os.environ.get("CF_ACCOUNT_ID", "").strip()
CF_KV_NAMESPACE = os.environ.get("CF_KV_NAMESPACE", "").strip()
CF_API_TOKEN = os.environ.get("CF_API_TOKEN", "").strip()
TIMEPAD_TOKEN = os.environ.get("TIMEPAD_TOKEN", "").strip()

MSK = ZoneInfo("Europe/Moscow")
USER_AGENT = "Mozilla/5.0 (compatible; TimeslotBot/1.1)"
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "yclid", "ref",
}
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


def today_msk() -> datetime:
    return datetime.now(MSK)


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(str(text))
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"</?[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def is_private_host(host: str) -> bool:
    h = (host or "").strip("[]").lower()
    if not h or h in BLOCKED_HOSTS or h.endswith((".local", ".internal")):
        return True
    parts = h.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        if (
            a in (10, 127)
            or (a == 172 and 16 <= b <= 31)
            or (a == 192 and b == 168)
            or (a == 169 and b == 254)
        ):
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
    clean_q = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    ]
    path = re.sub(r"/+$", "", p.path) or ""
    return urllib.parse.urlunparse((
        p.scheme.lower(),
        p.netloc.lower(),
        path,
        "",
        urllib.parse.urlencode(clean_q),
        "",
    ))


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme not in ("http", "https") or is_private_host(parsed.hostname or ""):
            raise urllib.error.URLError(f"Blocked redirect to {target}")
        return super().redirect_request(req, fp, code, msg, headers, target)


OPENER = urllib.request.build_opener(SafeRedirectHandler)


def http_get(url: str, headers: dict | None = None, timeout: int = 15, retries: int = 2) -> str:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with OPENER.open(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.6 * (attempt + 1))
    raise last_err  # type: ignore[misc]


def kv_enabled() -> bool:
    return bool(CF_ACCOUNT_ID and CF_KV_NAMESPACE and CF_API_TOKEN)


def kv_get_json(key: str, default):
    if not kv_enabled():
        return default
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/{urllib.parse.quote(key)}"
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {CF_API_TOKEN}"})
    try:
        with OPENER.open(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return default
        raise RuntimeError(f"KV GET {key} failed: HTTP {e.code}") from e


def kv_put_json(key: str, payload) -> None:
    raw = json.dumps(payload, ensure_ascii=False)
    if not kv_enabled():
        print(f"[DRY RUN] {key}: {len(raw)} bytes")
        return
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/{urllib.parse.quote(key)}"
    )
    last_err = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url,
                data=raw.encode("utf-8"),
                method="PUT",
                headers={
                    "Authorization": f"Bearer {CF_API_TOKEN}",
                    "Content-Type": "application/json; charset=utf-8",
                },
            )
            with OPENER.open(req, timeout=30) as resp:
                if resp.status >= 300:
                    raise RuntimeError(f"KV PUT {key} failed: {resp.status}")
                return
        except Exception as e:
            last_err = e
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
    raise last_err  # type: ignore[misc]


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
    today_iso = today_msk().strftime("%Y-%m-%d")
    params = urllib.parse.urlencode({
        "cities": timepad_city,
        "starts_at_min": f"{today_iso}T00:00:00+03:00",
        "limit": limit,
        "sort": "+starts_at",
        "fields": "location,categories",
    })
    url = f"https://api.timepad.ru/v1/events.json?{params}"
    headers = {"Authorization": f"Bearer {TIMEPAD_TOKEN}"} if TIMEPAD_TOKEN else {}
    data = json.loads(http_get(url, headers=headers, timeout=20))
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
    now_msk = today_msk()
    today_iso = now_msk.strftime("%Y-%m-%d")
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
            year = int(y) + (2000 if y and len(y) == 2 else 0) if y else now_msk.year
            try:
                dt = datetime(year, mo, d)
                if not y and dt.date() < (now_msk.date() - timedelta(days=3)):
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
                    year = int(y) if y else now_msk.year
                    try:
                        dt = datetime(year, mo, d)
                        if not y and dt.date() < (now_msk.date() - timedelta(days=3)):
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
            "cat": "business" if ("business" in src_id or "it_" in src_id) else "culture",
        })
    return out


def main() -> int:
    started_at = datetime.now(timezone.utc).isoformat()
    today_iso = today_msk().strftime("%Y-%m-%d")
    cfg_path = Path("sources_v2.json") if Path("sources_v2.json").exists() else Path("sources.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {"cities": {}}

    prev_meta = kv_get_json("collector_meta", {})
    if not isinstance(prev_meta, dict):
        prev_meta = {}
    prev_events = kv_get_json("events", [])
    if not isinstance(prev_events, list):
        prev_events = []

    collected: list[dict] = []
    ok_count = 0
    empty_count = 0
    failed_count = 0
    quarantined: list[str] = []

    tp_map = {
        "msk": "Москва",
        "spb": "Санкт-Петербург",
        "sam": "Самара",
        "ore": "Оренбург",
    }
    for code, cname in tp_map.items():
        src_name = f"api:timepad:{code}"
        try:
            evs = fetch_timepad_city(code, cname, limit=25)
            collected.extend(evs)
            if evs:
                ok_count += 1
            else:
                empty_count += 1
        except Exception as e:
            failed_count += 1
            quarantined.append(src_name)
            print(f"[WARN] {src_name}: {e}", file=sys.stderr)

    for city_code, city_data in (cfg.get("cities") or {}).items():
        if city_code == "federal":
            continue
        for src in city_data.get("sources", []):
            if not src.get("enabled") or src.get("type") != "tg_web":
                continue
            src_id = str(src.get("id", "unknown"))
            try:
                evs = fetch_tg_web(src["url"], city_code, src_id)
                collected.extend(evs)
                if evs:
                    ok_count += 1
                else:
                    empty_count += 1
            except Exception as e:
                failed_count += 1
                quarantined.append(f"tg_web:{src_id}")
                print(f"[WARN] tg_web {src_id}: {e}", file=sys.stderr)

    seen = set()
    deduped = []
    for e in collected:
        title = clean_text(e.get("title", ""))[:140]
        s = str(e.get("s", "")).strip()
        if not title or not s or (e.get("e") or s) < today_iso:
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

    # Guard: не затираем живой каталог пустым результатом при массовом сбое источников
    guard_blocked = False
    guard_reasons: list[str] = []
    prev_fresh = [e for e in prev_events if (e.get("e") or e.get("s") or "") >= today_iso]
    if prev_fresh and len(deduped) == 0 and failed_count > 0:
        guard_blocked = True
        guard_reasons.append("0 событий при наличии ошибок источников")
        deduped = prev_fresh

    finished_at = datetime.now(timezone.utc).isoformat()
    meta = {
        "updated_at": prev_meta.get("updated_at") if guard_blocked else finished_at,
        "attempted_at": finished_at,
        "total_events": len(deduped),
        "ok_count": ok_count,
        "empty_count": empty_count,
        "failed_count": failed_count,
        "quarantined": quarantined,
        "guard_blocked": guard_blocked,
        "guard_reasons": guard_reasons,
    }

    runs = kv_get_json("collector_runs", [])
    if not isinstance(runs, list):
        runs = []
    runs.insert(0, {
        "started_at": started_at,
        "finished_at": finished_at,
        "total_events": len(deduped),
        "ok_count": ok_count,
        "empty_count": empty_count,
        "failed_count": failed_count,
        "guard_blocked": guard_blocked,
    })
    runs = runs[:30]

    if not guard_blocked:
        kv_put_json("events", deduped)
    kv_put_json("collector_meta", meta)
    kv_put_json("collector_runs", runs)

    print(
        f"Готово. Событий: {len(deduped)} "
        f"(ok={ok_count}, empty={empty_count}, fail={failed_count}, guard={guard_blocked})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
