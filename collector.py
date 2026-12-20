import html
import json
import os
import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse

import requests

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
HEADERS = {'User-Agent': UA, 'Accept-Language': 'ru-RU,ru;q=0.9'}

CITY_SLUGS = {
    'msk': {
        'timepad': 'moscow',
        'gorodov': 'moskva',
        'afisha': 'msk',
        'allevents': 'moskva',
        'kudago': 'msk',
    },
    'spb': {
        'timepad': 'saint-petersburg',
        'gorodov': 'sankt-peterburg',
        'afisha': 'spb',
        'allevents': 'sankt-peterburg',
        'kudago': 'spb',
    },
    'sam': {
        'timepad': 'samara',
        'gorodov': 'samara',
        'afisha': 'samara',
        'allevents': 'samara',
        'kudago': None,
    },
    'ore': {
        'timepad': 'orenburg',
        'gorodov': 'orenburg',
        'afisha': 'orenburg',
        'allevents': 'orenburg',
        'kudago': None,
    },
}

TG_AFISHA_CHANNELS = [
    ('look_at_stars', 'ore'),
    ('RobinOren', 'ore'),
    ('foodcity56', 'ore'),
    ('setkaGO', 'ore'),
    ('afishaorb', 'ore'),
    ('go_orenburg', 'ore'),
    ('afisha56', 'ore'),
    ('afisha_samara', 'sam'),
    ('afishaspbtop', 'spb'),
    ('afishams', 'msk'),
    ('afisha', 'msk'),
    ('kudago', 'msk'),
    ('shodim_msk', 'msk'),
    ('moscow_dla_was', 'msk'),
    ('msk_af', 'msk'),
    ('dgmoskva', 'msk'),
    ('moskvasdetmi', 'msk'),
    ('ritmMoscow', 'msk'),
    ('moscowculturelife', 'msk'),
    ('msk_deti', 'msk'),
    ('moscow_snob', 'msk'),
    ('mcktime', 'msk'),
    ('uptown_moscow', 'msk'),
    ('moscowach', 'msk'),
    ('smp_racing', 'msk'),
    ('smp_rskg', 'msk'),
    ('moscowraceway_official', 'msk'),
    ('depomos', 'msk'),
    ('trivokzaladepo', 'msk'),
    ('detstvo_msk', 'msk'),
    ('moscowfests', 'msk'),
    ('parkyauza_news', 'msk'),
    ('russpassmag', 'msk'),
    ('TimepadRU', 'msk'),
    ('gowithRussia', 'msk'),
]

TG_NEWS_CHANNELS = [
    ('orenburg', 'ore'),
    ('orenburg_media', 'ore'),
    ('orenburg_smi', 'ore'),
    ('press_sluzhba56', 'ore'),
]
TG_PAGES = 10

VK_CHANNELS = [
    ('foodcity_orenburg', 'ore'),
    ('zima_v_orenburge', 'ore'),
    ('molodoren', 'ore'),
    ('goragrebeni', 'ore'),
    ('cool__weekend', 'ore'),
    ('m_art_museum', 'ore'),
    ('kudaoren56', 'ore'),
    ('oren_afisha', 'ore'),
    ('afishaorb', 'ore'),
    ('kudashoditsdetmiorenburg', 'ore'),
    ('orengo1', 'ore'),
    ('neskuchno56', 'ore'),
    ('afisha_oren', 'ore'),
    ('afisha_orenburg', 'ore'),
    ('neurobussines_6', 'ore'),
    ('nashivgorodeoren', 'ore'),
    ('afishamsk1', 'msk'),
    ('besplatmoscow', 'msk'),
    ('wherefree', 'msk'),
    ('afishabestmsk', 'msk'),
    ('kidsmsk', 'msk'),
    ('club199764571', 'msk'),
    ('freemosevents', 'msk'),
    ('mosholidays', 'msk'),
    ('msk_u_events', 'msk'),
    ('afisha777', 'msk'),
    ('busnesgame', 'msk'),
    ('all_event_vk_msk', 'msk'),
    ('mskweek', 'msk'),
    ('vhodmsc', 'msk'),
    ('treningi_moscow', 'msk'),
    ('sukhodolskiypro', 'msk'),
    ('club25096480', 'msk'),
    ('biznesdni', 'msk'),
    ('businessclub56', 'msk'),
    ('silnoe_okruzhenie', 'msk'),
    ('expocentrmsk', 'msk'),
    ('mos.afisha', 'msk'),
]

WEB_SOURCES = [
    ('expocentr', 'https://www.expocentr.ru/ru/events/', 'msk'),
    ('vdnh', 'https://expo.vdnh.ru/events', 'msk'),
    ('bilet.mos.ru', 'https://bilet.mos.ru', 'msk'),
    ('kudamoscow', 'https://kudamoscow.ru', 'msk'),
    ('ticketland', 'https://www.ticketland.ru/afisha', 'msk'),
    ('mosmolodezh', 'https://mosmolodezh.ru/events', 'msk'),
    ('gorbilet', 'https://gorbilet.ru/msk/', 'msk'),
    ('russia.ru', 'https://russia.ru/events', 'msk'),
]

NEWS_STOP = [
    'по итогам', 'определил', 'сообщает', 'стало известно', 'рейтинг',
    'итоги', 'подвели', 'назвали', 'выбрал', 'выбрала', 'выбрали',
    'затронет', 'запланированы рейсы', 'дтп', 'пожар', 'пропал человек',
    'погиб', 'задержали', 'полиция', 'прокуратура', 'суд вынес',
    'похолодан', 'потеплен', 'мороз', 'синоптик', 'прогноз погоды',
    'снегопад', 'гололед', 'гололёд', 'метель', 'штормовое', 'ветер до',
    'температура воздуха', 'осадки', 'гидромет', 'мчс предупреждает',
    'надвигается', 'подарки', 'нашли подарки', 'реклама', 'erid',
    'промокод', 'розыгрыш', 'подписывайтесь', 'рассрочка', 'ипотека',
    'вакансии', 'требуется', 'курс валют',
    'штраф', 'налогов', 'инспектор', 'свидетельск', 'фнс',
    'заплатить', 'взыскан', 'неявк', 'госпошлин', 'тариф', 'закон вступит',
]

UI_JUNK_TITLES = {
    'пушкинская карта', 'кешбэк до 15%', 'кэшбэк до 15%', 'оплата бонусами',
    'все мероприятия', 'места в городе', 'по размеру скидки', 'выгода',
    'войти', 'ии-ассистент', 'афиша', 'кино', 'концерты', 'выставки',
    'театры', 'мюзиклы', 'спектакли', 'шоу', 'детям', 'стендап',
    'экскурсии', 'фестивали', 'подписка', 'ещё мероприятия', 'еще мероприятия',
    'купить билет', 'подробнее', 'афиша событий', 'календарь событий',
}

EVENT_WORDS_STRICT = [
    'фестиваль', 'концерт', 'выставка', 'спектакль', 'мастер-класс',
    'премьера', 'диджей', 'dj', 'квиз', 'стендап', 'шоу', 'гастроли',
    'open air', 'ярмарка', 'дискотека', 'вечеринка', 'живой звук',
    'кинопоказ', 'квартирник', 'оркестр', 'балет', 'опера', 'комедия',
    'тренинг', 'лекция', 'митап', 'экскурси', 'турнир', 'форум',
    'конференц', 'купить билет',
]

EVENT_WORDS_SOFT = EVENT_WORDS_STRICT + [
    'приглашаем', 'праздник', 'показ', 'музыкальн', 'концертн',
    'спектакл', 'ужин', 'хор', 'встреча', 'открытие', 'ёлка', 'елка',
    'вход свободный', 'регистраци', 'билет',
]

EVENT_EMOJI_STRICT = ['🎶', '🎵', '🎤', '🎭', '🎬', '🎨', '🎻', '🎸', '🎧']
EVENT_EMOJI_SOFT = EVENT_EMOJI_STRICT + ['🎉', '🍷', '🎊', '🥳', '🎈', '🎆', '🎇', '🥂', '🎲']

MONTHS_RE = (
    r'(?:январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]\w*|июн\w*|'
    r'июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)'
)
MON = {
    'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5,
    'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12,
}

JUNK_PATH_RE = re.compile(
    r'(?i)/(?:login|auth|signin|signup|privacy|policy|terms|about|contacts|faq|search|cart|basket|promo|bonus|map)\b'
)


def get(url, timeout=25):
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout)
        if r.status_code >= 400:
            print(f'HTTP {r.status_code} {url}')
            return ''
        return r.text
    except Exception as e:
        print('GET error', url, str(e)[:80])
        return ''


def norm(s):
    s = re.sub(r'[\u00a0\u2009\u202f\u200b]', ' ', s or '')
    return re.sub(r'\s+', ' ', s).strip()


def untag(h):
    h = re.sub(r'(?is)<(script|style|noscript|svg).*?</\1>', ' ', h)
    h = re.sub(r'(?i)<br\s*/?>', '\n', h)
    return html.unescape(re.sub(r'(?s)<[^>]+>', '\n', h))


def lines(h):
    return [norm(x) for x in untag(h).split('\n') if norm(x)]


def _mon(w):
    w = (w or '').lower()
    for k in ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек']:
        if w.startswith(k):
            return MON[k]
    return None


def _mk(mn, d, year_hint=None):
    now = date.today()
    yr = year_hint or now.year
    try:
        dt = date(yr, mn, d)
    except ValueError:
        return None
    if not year_hint and dt < now - timedelta(days=30):
        try:
            dt = date(yr + 1, mn, d)
        except ValueError:
            return None
    return dt


def extract_date_span(text):
    cleaned = re.sub(r'\b\d{1,2}:\d{2}(?:\s*[–—\-]\s*\d{1,2}:\d{2})?\b', ' ', text)
    cleaned = re.sub(r'№\s*\d+', ' ', cleaned)

    span_re = re.compile(
        rf'(?i)\b(?:с\s*)?(\d{{1,2}})\s+({MONTHS_RE})(?:\s+(\d{{4}}))?\s*'
        rf'(?:[–—-]|по)\s*(\d{{1,2}})\s+({MONTHS_RE})(?:\s+(\d{{4}}))?'
    )
    for m in span_re.finditer(cleaned):
        d1, m1, y1 = int(m.group(1)), _mon(m.group(2)), int(m.group(3)) if m.group(3) else None
        d2, m2, y2 = int(m.group(4)), _mon(m.group(5)), int(m.group(6)) if m.group(6) else None
        if not (m1 and m2):
            continue
        start = _mk(m1, d1, y1)
        end = _mk(m2, d2, y2 or (start.year + 1 if start and m2 < m1 else (start.year if start else None)))
        if start and end and end >= start and (end - start).days <= 180:
            return start, end

    same_mon_re = re.compile(
        rf'(?i)\b(?:с\s*)?(\d{{1,2}})\s*(?:[–—-]|по)\s*(\d{{1,2}})\s+({MONTHS_RE})(?:\s+(\d{{4}}))?'
    )
    for m in same_mon_re.finditer(cleaned):
        d1, d2 = int(m.group(1)), int(m.group(2))
        mn = _mon(m.group(3))
        yr = int(m.group(4)) if m.group(4) else None
        if mn and d2 >= d1:
            start = _mk(mn, d1, yr)
            end = _mk(mn, d2, yr or (start.year if start else None))
            if start and end and (end - start).days <= 60:
                return start, end

    singles = []
    for mm in re.finditer(MONTHS_RE, cleaned, re.I):
        mn = _mon(mm.group(0))
        if not mn:
            continue
        window = cleaned[max(0, mm.start() - 35):mm.start()]
        dm = re.search(r'(?:с\s*|в\s*|до\s*)?(\d{1,2})\s*$', window, re.I)
        if dm:
            day_num = int(dm.group(1))
            if 1 <= day_num <= 31:
                ym = re.search(r'^\s*(\d{4})', cleaned[mm.end():mm.end() + 8])
                dt = _mk(mn, day_num, int(ym.group(1)) if ym else None)
                if dt:
                    singles.append(dt)

    for dm in re.finditer(r'\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\b', cleaned):
        d, mn = int(dm.group(1)), int(dm.group(2))
        yr = int(dm.group(3)) if dm.group(3) else None
        if yr and yr < 100:
            yr += 2000
        if 1 <= d <= 31 and 1 <= mn <= 12:
            dt = _mk(mn, d, yr)
            if dt:
                singles.append(dt)

    if not singles:
        return None
    today = date.today()
    future = sorted(d for d in singles if d >= today - timedelta(days=1))
    chosen = future[0] if future else sorted(singles)[-1]
    return chosen, chosen


def collect_dates(text):
    span = extract_date_span(text)
    if not span:
        return []
    return [span[0]] if span[0] == span[1] else [span[0], span[1]]


def _extract_place(text):
    m = re.search(
        r'(?:·|\n)\s*(?:Театр|Музей|Выставочный комплекс|ДК|Клуб|Центр|Площадка|Дворец)[^·\n]{3,55}',
        text,
    )
    if m:
        return norm(m.group(0).lstrip('·').strip())[:60]
    for w in lines(text):
        wl = w.lower()
        markers = [
            'адрес:', 'место:', 'ул.', 'пр.', 'пр-т', 'трц ', 'тц ',
            'музей', 'театр', 'клуб ', 'бар ', 'ресторан', 'кафе ',
        ]
        if any(k in wl for k in markers):
            return re.sub(r'^[📍\s]+', '', w)[:60]
    return ''


def _extract_price(text):
    tl = text.lower()
    if 'бесплатно' in tl and 'регистрац' in tl:
        return 'Бесплатно (регистрация)'
    if 'вход свободный' in tl or 'свободный вход' in tl or 'бесплатно' in tl:
        return 'Бесплатно'
    m = re.search(r'(?:от\s*)?\d[\d\s]{1,6}\s*(?:₽|руб\.?|р\.)', tl)
    if m:
        return norm(m.group(0))[:30]
    return ''


def _dedupe_adjacent_phrase(t):
    parts = t.split()
    if len(parts) >= 4:
        half = len(parts) // 2
        if parts[:half] == parts[half:half * 2]:
            return ' '.join(parts[:half])
    return t


def clean_event_title(raw_title, place='', src=''):
    t = norm(raw_title)
    if not t:
        return ''
    t = re.sub(r'(?i)(?:от\s*)?\d[\d\s]{0,5}\s*(?:₽|руб\.?|р\.)', ' ', t)
    t = re.sub(
        rf'(?i)^\d[\d\s]{{1,6}}\s+(?:(?:до|от|с)\s+)?\d{{1,2}}\s+{MONTHS_RE}'
        rf'(?:\s+\d{{4}})?(?:\s+(?:и|[–—\-])\s+\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?)?',
        ' ',
        t,
    )
    t = re.sub(r'(?i)верн[её]м\s+\d+\s*%', ' ', t)
    t = re.sub(r'(?i)\s*со\s+скидкой\s+\d+\s*%', ' ', t)
    t = re.sub(r'(?i)\s*\((?:пн|вт|ср|чт|пт|сб|вс)\)', ' ', t)
    t = re.sub(r'(?i)\s+в\s+\d{1,2}:\d{2}\b', ' ', t)
    t = re.sub(r'(?i)\b\d{1,2}\+', ' ', t)
    t = re.sub(r'(?i)^(?:москва|санкт-петербург|оренбург|самара)\s+(?=[А-ЯЁA-Z«])', '', t)
    cat_re = (
        r'(?i)^(?:спектакли|выставки|мюзиклы|концерты|кино|шоу|'
        r'детям|стендап|экскурсии|фестивали)\s*[·•|—-]\s*'
    )
    t = re.sub(cat_re, '', t)
    range_re = (
        rf'(?i)\b\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?\s*[–—-]\s*'
        rf'\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?'
    )
    t = re.sub(range_re, ' ', t)

    if src == 'gorbilet':
        quotes = re.findall(r'«([^»]{4,90})»', t)
        if quotes:
            t = '«' + quotes[-1] + '»'

    if '·' in t:
        parts = [norm(x) for x in t.split('·') if norm(x)]
        if parts:
            t = parts[0]
    if place and t.endswith(place):
        t = t[:-len(place)].strip(' ·—-')
    t = re.sub(r'\s*\([^)]*$', '', t)
    t = re.sub(r'^[\s·•|—-]+|[\s·•|—-]+$', '', t)
    t = _dedupe_adjacent_phrase(norm(t))
    return t[:140]


def _bad_title(t):
    if not t or len(t) < 5:
        return True
    tl = t.lower().strip()
    if tl in UI_JUNK_TITLES:
        return True
    bad_parts = ['кешбэк', 'кэшбэк', 'бонусами', 'размеру скидки', 'пушкинская карта', 'cookie']
    if any(p in tl for p in bad_parts):
        return True
    if t.startswith('#') or t.startswith('@') or t.startswith('http'):
        return True
    date_only = (
        rf'(?i)^(?:с\s+|до\s+)?\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?'
        rf'(?:\s+(?:и|[–—\-]|по)\s+\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?)?$'
    )
    if re.fullmatch(date_only, tl):
        return True
    if re.match(r'^\d{2}\.\d{2}\.\d{2,4}', t):
        return True
    if not re.search(r'[а-яёa-z]{3,}', tl):
        return True
    return bool(re.fullmatch(r'[\W\d]+', t))


def extract_event_from_text(raw_text, city, url, src, strict=False):
    low = raw_text.lower()
    if any(s in low for s in NEWS_STOP):
        return None
    words = EVENT_WORDS_STRICT if strict else EVENT_WORDS_SOFT
    emojis = EVENT_EMOJI_STRICT if strict else EVENT_EMOJI_SOFT
    has_word = any(re.search(rf'\b{re.escape(w)}', low) for w in words)
    has_emoji = any(e in raw_text for e in emojis)
    if not (has_word or has_emoji):
        return None
    span = extract_date_span(raw_text)
    if not span:
        return None
    start_dt, end_dt = span
    if end_dt < date.today() - timedelta(days=1):
        return None
    ls = lines(raw_text)
    place = _extract_place(raw_text)
    title = ''
    for w in ls:
        cand = clean_event_title(w, place, src=src)
        if not _bad_title(cand) and not extract_date_span(cand):
            title = cand
            break
    if _bad_title(title):
        return None
    return {
        'title': title,
        's': start_dt.isoformat(),
        'e': end_dt.isoformat(),
        'city': city,
        'url': url,
        'src': src,
        'place': place,
        'price': _extract_price(raw_text),
    }


def _scrape_links_page(base_url, city, src):
    raw = get(base_url)
    if not raw or 'ничего не найдено' in raw.lower():
        return []
    ev, seen = [], set()
    base_host = urlparse(base_url).netloc.lower()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', raw):
        href = urljoin(base_url, html.unescape(m.group(1)))
        parsed = urlparse(href)
        if parsed.scheme not in ('http', 'https') or href.rstrip('/') == base_url.rstrip('/'):
            continue
        if JUNK_PATH_RE.search(parsed.path):
            continue
        raw_txt = norm(untag(m.group(2)))
        if len(raw_txt) < 6:
            continue
        place = _extract_place(raw_txt)
        price = _extract_price(raw_txt)
        txt = clean_event_title(raw_txt, place, src=src)
        if _bad_title(txt):
            continue
        span = extract_date_span(raw_txt)
        if not span:
            continue
        start_dt, end_dt = span
        if end_dt < date.today() - timedelta(days=1):
            continue
        if src == 'bilet.mos.ru' and parsed.netloc.lower() == base_host and parsed.path in ('', '/'):
            continue
        k = (href, start_dt.isoformat())
        if k in seen:
            continue
        seen.add(k)
        ev.append({
            'title': txt,
            's': start_dt.isoformat(),
            'e': end_dt.isoformat(),
            'city': city,
            'url': href,
            'src': src,
            'place': place,
            'price': price,
        })
    return ev


def src_ict2go():
    base = 'https://ict2go.ru/events/'
    raw = get(base)
    if not raw:
        return []
    L = lines(raw)
    ev = []
    for i, x in enumerate(L):
        if not re.findall(r'\d{2}\.\d{2}\.\d{2,4}', x) or len(x) > 60:
            continue
        span = extract_date_span(x)
        if not span:
            continue
        start_dt, end_dt = span
        if end_dt < date.today() - timedelta(days=1):
            continue
        title = clean_event_title(L[i + 1], src='ict2go') if i + 1 < len(L) else ''
        if _bad_title(title):
            continue
        ev.append({
            'title': title,
            's': start_dt.isoformat(),
            'e': end_dt.isoformat(),
            'city': 'msk',
            'url': base,
            'src': 'ict2go',
            'place': '',
            'price': '',
        })
    return ev


def src_allevents(city, slug):
    base = f'https://all-events.ru/events/calendar/city-is-{slug}/?bxajaxid=/'
    raw = get(base)
    if not raw:
        return []
    L = lines(raw)
    ev = []
    for i, x in enumerate(L):
        if not re.findall(r'\d{2}\.\d{2}\.\d{2,4}', x) or len(x) > 60:
            continue
        span = extract_date_span(x)
        if not span:
            continue
        start_dt, end_dt = span
        if end_dt < date.today() - timedelta(days=1):
            continue
        title = clean_event_title(L[i - 1], src='all-events') if i else ''
        if _bad_title(title):
            continue
        ev.append({
            'title': title,
            's': start_dt.isoformat(),
            'e': end_dt.isoformat(),
            'city': city,
            'url': 'https://all-events.ru/events/',
            'src': 'all-events',
            'place': '',
            'price': '',
        })
    return ev


def src_kudago(city, location_slug):
    since = int(time.time()) - 86400
    url = (
        f'https://kudago.com/public-api/v1.4/events/'
        f'?location={location_slug}&actual_since={since}'
        f'&page_size=100&fields=title,site_url,dates,place,price'
    )
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            return []
        data = r.json().get('results', [])
    except Exception:
        return []
    today = date.today()
    out = []
    for item in data:
        title = clean_event_title(item.get('title'), src='kudago')
        if _bad_title(title):
            continue
        valid = []
        for d in (item.get('dates') or []):
            ts = d.get('start')
            if ts and date.fromtimestamp(ts) >= today - timedelta(days=1):
                valid.append(date.fromtimestamp(ts))
        if not valid:
            continue
        place_title = norm((item.get('place') or {}).get('title'))[:60]
        price_val = norm(item.get('price'))[:30]
        out.append({
            'title': title,
            's': min(valid).isoformat(),
            'e': max(valid).isoformat(),
            'city': city,
            'url': item.get('site_url') or 'https://kudago.com',
            'src': 'kudago',
            'place': place_title,
            'price': price_val,
        })
    return out


def _post_text(b):
    m = re.search(
        r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)<div class="tgme_widget_message_footer',
        b,
    )
    if m:
        return m.group(1)
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>', b)
    if m:
        return m.group(1)
    return ''


def _pid(b):
    m = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="[^"]*/(\d+)"', b)
    return int(m.group(1)) if m else 0


def src_tg_channel(username, city, strict=False):
    all_blocks, seen = [], set()
    url = 'https://t.me/s/' + username
    for _ in range(TG_PAGES):
        raw = get(url)
        if not raw or 'tgme_widget_message' not in raw:
            break
        blocks = re.split(r'(?i)<div class="tgme_widget_message_wrap', raw)[1:]
        if not blocks:
            break
        ids = []
        for b in blocks:
            pid = _pid(b)
            if pid and pid not in seen:
                seen.add(pid)
                all_blocks.append(b)
                ids.append(pid)
        if not ids:
            break
        url = f'https://t.me/s/{username}?before={min(ids)}'
    ev = []
    for b in all_blocks:
        text = _post_text(b)
        if not text:
            continue
        ml = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="([^"]+)"', b)
        post = html.unescape(ml.group(1)) if ml else 'https://t.me/' + username
        item = extract_event_from_text(text, city, post, 'TG:' + username, strict=strict)
        if item:
            ev.append(item)
    return ev


def _fetch_vk_html(slug):
    for url in (f'https://m.vk.com/{slug}', f'https://vk.com/{slug}'):
        try:
            r = requests.get(url, headers=HEADERS, timeout=25, allow_redirects=True)
            txt = r.text or ''
            low = txt.lower()
            if r.status_code >= 400 or not txt:
                continue
            if 'captcha' in low or ('вход в вконтакте' in low and 'wall_item' not in low):
                print(f'  VK {slug}: blocked/auth ({r.status_code})')
                continue
            return txt, str(r.url)
        except Exception as e:
            print(f'  VK {slug}: err {str(e)[:60]}')
    return '', f'https://vk.com/{slug}'


def src_vk_channel(slug, city):
    raw, final_url = _fetch_vk_html(slug)
    if not raw:
        return []
    blocks = re.split(r'(?i)<div[^>]+class="[^"]*(?:wall_item|wi_body|pi_text)[^"]*"', raw)[1:]
    if not blocks:
        blocks = re.findall(r'(?is)<div[^>]*class="[^"]*post[^"]*"[^>]*>[\s\S]{80,4000}?</div>', raw)
    ev = []
    for b in blocks[:50]:
        text = untag(b)
        if len(text) < 25:
            continue
        item = extract_event_from_text(text, city, final_url, 'VK:' + slug, strict=True)
        if item:
            ev.append(item)
    return ev


def collect():
    ev = []
    tasks = [('ict2go', src_ict2go)]
    for name, url, city in WEB_SOURCES:
        tasks.append((name, lambda u=url, c=city, s=name: _scrape_links_page(u, c, s)))
    for city, slugs in CITY_SLUGS.items():
        tasks.append((f'all-events {city}', lambda c=city, s=slugs['allevents']: src_allevents(c, s)))
        tasks.append((
            f'gorodzovet {city}',
            lambda c=city, s=slugs['gorodov']: _scrape_links_page(
                f'https://gorodzovet.ru/{s}/weekend/', c, 'gorodzovet'
            ),
        ))
        tasks.append((
            f'afisha.ru {city}',
            lambda c=city, s=slugs['afisha']: _scrape_links_page(
                f'https://www.afisha.ru/{s}/events/na-vyhodnye/', c, 'afisha.ru'
            ),
        ))
        tasks.append((
            f'timepad {city}',
            lambda c=city, s=slugs['timepad']: _scrape_links_page(
                f'https://afisha.timepad.ru/{s}/events', c, 'timepad'
            ),
        ))
        tasks.append((
            f'afisha-gorodov {city}',
            lambda c=city, s=slugs['gorodov']: _scrape_links_page(
                f'https://afisha-gorodov.ru/{s}/', c, 'afisha-gorodov'
            ),
        ))
        if slugs['kudago']:
            tasks.append((f'kudago {city}', lambda c=city, s=slugs['kudago']: src_kudago(c, s)))

    for name, fn in tasks:
        before = len(ev)
        ev += fn()
        print(name, '->', len(ev) - before)
    for username, city in TG_AFISHA_CHANNELS:
        before = len(ev)
        ev += src_tg_channel(username, city, strict=False)
        print('TG-AFISHA', username, '->', len(ev) - before)
    for username, city in TG_NEWS_CHANNELS:
        before = len(ev)
        ev += src_tg_channel(username, city, strict=True)
        print('TG-NEWS', username, '->', len(ev) - before)
    for slug, city in VK_CHANNELS:
        before = len(ev)
        ev += src_vk_channel(slug, city)
        print('VK', slug, '->', len(ev) - before)

    by_city = {}
    for e in ev:
        by_city[e['city']] = by_city.get(e['city'], 0) + 1
    print('BY_CITY:', by_city)
    return ev


def fetch_kv_json(acc, ns, tok, key):
    url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/{key}'
    try:
        r = requests.get(url, headers={'Authorization': f'Bearer {tok}'}, timeout=30)
        if r.status_code == 200:
            data = r.json()
            return data if isinstance(data, list) else []
    except Exception as e:
        print(f'GET KV {key} error:', str(e)[:120])
    return []


def merge_events(existing, scraped, blacklist):
    blocked = {re.sub(r'\s+', ' ', str(x).lower()).strip()[:60] for x in blacklist if x}
    manual = [e for e in existing if e.get('src') == 'вручную']
    merged = list(manual)
    seen = set()
    for e in manual:
        t_man = re.sub(r'\s+', ' ', (e.get('title') or '').lower()).strip()[:60]
        seen.add((e.get('city') or '', e.get('s') or '', t_man))
    for e in scraped:
        t_norm = re.sub(r'\s+', ' ', (e.get('title') or '').lower()).strip()[:60]
        if t_norm in blocked or _bad_title(t_norm):
            continue
        k = (e.get('city') or '', e.get('s') or '', t_norm)
        if k not in seen:
            seen.add(k)
            merged.append(e)
    return merged


def push(events):
    acc = os.environ.get('CF_ACCOUNT_ID', '').strip()
    ns = os.environ.get('CF_NAMESPACE_ID', '').strip()
    tok = os.environ.get('CF_KV_TOKEN', '').strip()
    if not acc or not ns or not tok:
        print('ERROR: missing secrets')
        return
    if not events:
        print('SKIP PUSH: scraped events is empty')
        return
    existing = fetch_kv_json(acc, ns, tok, 'events')
    blacklist = fetch_kv_json(acc, ns, tok, 'blacklist')
    final_events = merge_events(existing, events, blacklist)
    url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/events'
    r = requests.put(
        url,
        headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
        data=json.dumps(final_events, ensure_ascii=False).encode('utf-8'),
        timeout=30,
    )
    print('push', r.status_code, 'total=', len(final_events), r.text[:250])


if __name__ == '__main__':
    ev = collect()
    print('collected', len(ev))
    if os.environ.get('DRY_RUN') != '1':
        push(ev)
