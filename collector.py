import html
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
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
    ('afishaorb', 'ore'),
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

# Жёсткий стоп-лист только для новостных каналов
NEWS_STOP_STRICT = [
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

# Мягкий стоп-лист для профильных афиш
AFISHA_STOP_SOFT = [
    'дтп', 'пожар', 'пропал человек', 'погиб', 'задержали', 'полиция',
    'прокуратура', 'суд вынес', 'прогноз погоды', 'вакансии', 'требуется',
    'курс валют', 'ипотека', 'рассрочка',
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

# Классификатор категорий — расширен под новогодний и семейный контент
CAT_RULES = [
    ('kids', [
        'детск', 'детям', 'ёлка', 'елка', 'малыш', 'kids', 'семейн',
        'театр кукол', 'анимац', 'новогоднее представление', 'дед мороз',
        'снегурочк', 'снеговик', 'океанариум', 'аквариум', 'зоопарк',
        'планетари', 'цирк', 'клоун', 'праздник для детей',
    ]),
    ('business', [
        'форум', 'конференц', 'нетворкинг', 'бизнес', 'митап', 'питч',
        'стартап', 'предпринимат', 'делов', 'акселерат', 'бизнес-завтрак',
    ]),
    ('edu', [
        'лекци', 'вебинар', 'семинар', 'тренинг', 'мастер-класс', 'воркшоп',
        'интенсив', 'открытый урок', 'курс', 'интеллектуальн', 'квиз',
        'викторин', 'эрудит',
    ]),
    ('music', [
        'концерт', 'оркестр', 'филармон', 'джаз', 'симфон', 'хор', 'акустик',
        'квартирник', 'диджей', 'dj ', 'рок-', 'опера', 'балет', 'мюзикл',
    ]),
    ('theatre', [
        'спектакл', 'театр', 'балет', 'опера', 'мюзикл', 'премьера',
        'камерная сцена', 'постановк', 'драматург',
    ]),
    ('art', [
        'выставк', 'музей', 'экспозиц', 'галере', 'инсталляц', 'вернисаж',
        'арт-', 'картин',
    ]),
    ('fest', [
        'фестивал', 'ярмарк', 'маркет', 'праздник', 'день города', 'фест',
        'новый год', 'новогодн', 'рождеств', 'зимн', 'снег', 'подарк',
        'гирлянд', 'каток', 'звездопад', 'салют', 'фейерверк', 'городок',
        'резиденци',
    ]),
    ('sport', [
        'матч', 'турнир', 'забег', 'гонк', 'хоккей', 'футбол', 'каток',
        'йога', 'тренировк', 'спидвей', 'лыж', 'сноуборд', 'соревнован',
        'фигурн', 'коньк',
    ]),
    ('party', [
        'вечеринк', 'дискотек', 'квиз', 'стендап', 'шоу', 'караоке',
        'вечер ', 'клуб', 'stand-up', 'импровиз',
    ]),
    ('tour', ['экскурс', 'прогулк', 'гид ', 'тур по', 'путешеств', 'маршрут']),
    ('cinema', ['кинопоказ', 'кино', 'фильм', 'мультфильм', 'кинофест']),
]

MONTHS_RE = (
    r'(?:январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]\w*|июн\w*|'
    r'июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)'
)

MON = {
    'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5,
    'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12,
}

JUNK_PATH_RE = re.compile(
    r'(?i)/(?:login|auth|signin|signup|privacy|policy|terms|about|contacts|faq|search|cart|basket|promo|bonus|map)'
)

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def get(url, timeout=25):
    try:
        r = SESSION.get(url, timeout=timeout)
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


def _mk(mn, d, year_hint=None, ref_date=None):
    base = ref_date or date.today()
    yr = year_hint or base.year
    try:
        dt = date(yr, mn, d)
    except ValueError:
        return None
    if not year_hint and ref_date is None and dt < base - timedelta(days=180):
        try:
            dt = date(yr + 1, mn, d)
        except ValueError:
            return None
    return dt


def extract_time(text):
    m = re.search(r'\b(\d{1,2}:\d{2})(?:\s*[–—-]\s*(\d{1,2}:\d{2}))?\b', text or '')
    if not m:
        return '', ''
    return m.group(1), (m.group(2) or '')


def extract_date_span(text, ref_date=None):
    cleaned = re.sub(r'\b\d{1,2}:\d{2}(?:\s*[–—-]\s*\d{1,2}:\d{2})?\b', ' ', text or '')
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
        start = _mk(m1, d1, y1, ref_date=ref_date)
        end_year = y2 or (start.year + 1 if start and m2 < m1 else (start.year if start else None))
        end = _mk(m2, d2, end_year, ref_date=ref_date)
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
            start = _mk(mn, d1, yr, ref_date=ref_date)
            end = _mk(mn, d2, yr or (start.year if start else None), ref_date=ref_date)
            if start and end and (end - start).days <= 60:
                return start, end

    candidates = []
    for mm in re.finditer(MONTHS_RE, cleaned, re.I):
        mn = _mon(mm.group(0))
        if not mn:
            continue
        window = cleaned[max(0, mm.start() - 45):mm.start()]
        dm = re.search(r'(?:с\s*|в\s*|до\s*)?(\d{1,2})\s*$', window, re.I)
        if not dm:
            continue
        day_num = int(dm.group(1))
        if not (1 <= day_num <= 31):
            continue
        ym = re.search(r'^\s*(\d{4})', cleaned[mm.end():mm.end() + 8])
        dt = _mk(mn, day_num, int(ym.group(1)) if ym else None, ref_date=ref_date)
        if not dt:
            continue
        wlow = window.lower()
        score = 0
        if any(k in wlow for k in ('состоится', 'пройдет', 'пройдёт', 'начало', 'концерт', 'фестиваль', 'выставка', 'спектакль')):
            score += 3
        if any(k in wlow for k in ('регистрац', 'заявк', 'билеты до', 'скидка до', 'акция до')):
            score -= 4
        if re.search(r'\bдо\s*\d{1,2}\s*$', wlow):
            score -= 2
        candidates.append((score, dt))

    for dm in re.finditer(r'\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\b', cleaned):
        d, mn = int(dm.group(1)), int(dm.group(2))
        yr = int(dm.group(3)) if dm.group(3) else None
        if yr and yr < 100:
            yr += 2000
        if 1 <= d <= 31 and 1 <= mn <= 12:
            dt = _mk(mn, d, yr, ref_date=ref_date)
            if not dt:
                continue
            window = cleaned[max(0, dm.start() - 40):dm.start()].lower()
            score = 0
            if any(k in window for k in ('регистрац', 'заявк', 'до ')):
                score -= 3
            candidates.append((score, dt))

    if not candidates:
        return None

    today = date.today()
    max_score = max(c[0] for c in candidates)
    best_dts = [c[1] for c in candidates if c[0] == max_score]
    future = sorted(d for d in best_dts if d >= today - timedelta(days=1))
    chosen = future[0] if future else sorted(best_dts)[-1]
    return chosen, chosen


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
    tl = (text or '').lower()
    m = re.search(r'(?:от\s*)?(\d[\d\s]{1,6})\s*(?:₽|руб.?|р.)', tl)
    has_free = ('бесплатно' in tl or 'вход свободный' in tl or 'свободный вход' in tl)
    has_reg = ('регистрац' in tl)
    if m:
        price_str = norm(m.group(0))[:30]
        if has_free:
            return {'price': price_str + ' (есть бесплатные категории)', 'price_type': 'mixed', 'reg': has_reg}
        return {'price': price_str, 'price_type': 'paid', 'reg': has_reg}
    if has_free:
        if has_reg:
            return {'price': 'Бесплатно (по регистрации)', 'price_type': 'free', 'reg': True}
        return {'price': 'Бесплатно', 'price_type': 'free', 'reg': False}
    return {'price': '', 'price_type': 'unknown', 'reg': has_reg}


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

    # Убираем ведущие маркеры списков и разделители
    t = re.sub(r'^[\s+•·|–—\-#\d\.\)]+', '', t).strip()

    t = re.sub(r'(?i)(?:от\s*)?\d[\d\s]{0,5}\s*(?:₽|руб.?|р.)', ' ', t)
    t = re.sub(
        rf'(?i)^\d[\d\s]{{1,6}}\s+(?:(?:до|от|с)\s+)?\d{{1,2}}\s+{MONTHS_RE}'
        rf'(?:\s+\d{{4}})?(?:\s+(?:и|[–—-])\s+\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?)?',
        ' ',
        t,
    )
    t = re.sub(r'(?i)верн[её]м\s+\d+\s*%', ' ', t)
    t = re.sub(r'(?i)\s+со\s+скидкой\s+\d+\s*%', ' ', t)
    # Только отдельные слова дней недели (не внутри слов)
    t = re.sub(r'(?i)\s+(?:пн|вт|ср|чт|пт|сб|вс)\b', ' ', t)
    t = re.sub(r'(?i)\s+в\s+\d{1,2}:\d{2}\b', ' ', t)
    # Исправлено: было \d{1,2}+ (possessive, падает на Python < 3.11)
    t = re.sub(r'\b\d{1,2}\b', ' ', t)
    t = re.sub(r'(?i)\bбилеты\b.*$', ' ', t)
    t = re.sub(r'(?i)^(?:москва|санкт-петербург|оренбург|самара)\s+(?=[А-ЯЁA-Z«])', '', t)
    cat_re = (
        r'(?i)^(?:спектакли|выставки|мюзиклы|концерты|кино|шоу|'
        r'детям|стендап|экскурсии|фестивали)\s[·•|—-]\s*'
    )
    t = re.sub(cat_re, '', t)
    range_re = (
        rf'(?i)\b\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?\s*[–—-]\s*'
        rf'\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?'
    )
    t = re.sub(range_re, ' ', t)

    # Убираем хвостовые месяцы, которые приклеились к названию
    t = re.sub(r'\s+(?:декабря|января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября)\s*$', '', t)
    t = re.sub(r'\s+–\s*(?:декабря|января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября)\s*$', '', t)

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
        rf'(?:\s+(?:и|[–—-]|по)\s+\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?)?$'
    )
    if re.fullmatch(date_only, tl):
        return True
    if re.match(r'^\d{2}\.\d{2}\.\d{2,4}', t):
        return True
    if not re.search(r'[а-яёa-z]{3,}', tl):
        return True
    return bool(re.fullmatch(r'[\W\d]+', t))


def classify(title, place='', src=''):
    """Присваивает категорию событию."""
    blob = f'{title} {place} {src}'.lower()
    for cat, keys in CAT_RULES:
        if any(k in blob for k in keys):
            return cat
    return 'other'


def alert(text, reason, hours=6):
    """Сообщение админу с антиспамом. Молча выходит, если нет токена."""
    token = os.environ.get('BOT_TOKEN', '').strip()
    admin = os.environ.get('ADMIN_ID', '').strip()
    if not token or not admin:
        return
    # Простой антиспам через файл в /tmp (не требует KV)
    stamp_path = f'/tmp/alert_{reason}'
    try:
        if os.path.exists(stamp_path):
            age = time.time() - os.path.getmtime(stamp_path)
            if age < hours * 3600:
                return
    except Exception:
        pass
    try:
        requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': admin, 'text': text, 'parse_mode': 'HTML', 'disable_web_page_preview': True},
            timeout=15,
        )
        with open(stamp_path, 'w') as f:
            f.write('1')
    except Exception as e:
        print('ALERT send error:', str(e)[:120])


def extract_event_from_text(raw_text, city, url, src, strict=False, ref_date=None):
    plain = norm(untag(raw_text))
    low = plain.lower()
    stop_list = NEWS_STOP_STRICT if strict else AFISHA_STOP_SOFT
    if any(s in low for s in stop_list):
        return None
    words = EVENT_WORDS_STRICT if strict else EVENT_WORDS_SOFT
    emojis = EVENT_EMOJI_STRICT if strict else EVENT_EMOJI_SOFT
    has_word = any(re.search(rf'\b{re.escape(w)}', low) for w in words)
    has_emoji = any(e in plain for e in emojis)
    if not (has_word or has_emoji):
        return None
    span = extract_date_span(plain, ref_date=ref_date)
    if not span:
        return None
    start_dt, end_dt = span
    if end_dt < date.today() - timedelta(days=1):
        return None
    t_start, t_end = extract_time(plain)
    place = _extract_place(raw_text)
    price_info = _extract_price(plain)

    ls = lines(raw_text)
    title = ''
    for w in ls:
        cand = clean_event_title(w, place, src=src)
        if not _bad_title(cand) and not extract_date_span(cand, ref_date=ref_date):
            title = cand
            break
    if not title:
        stripped = re.sub(rf'(?i)\b\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?', ' ', plain)
        stripped = re.sub(r'\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b', ' ', stripped)
        cand = clean_event_title(stripped, place, src=src)
        if not _bad_title(cand):
            title = cand
    if _bad_title(title):
        return None

    return {
        'title': title,
        's': start_dt.isoformat(),
        'e': end_dt.isoformat(),
        't_start': t_start,
        't_end': t_end,
        'city': city,
        'url': url,
        'src': src,
        'place': place,
        'price': price_info['price'],
        'price_type': price_info['price_type'],
        'reg': price_info['reg'],
        'cat': classify(title, place, src),
    }


def _scrape_links_page(base_url, city, src):
    raw = get(base_url)
    if not raw or 'ничего не найдено' in raw.lower():
        return None
    ev, seen = [], set()
    base_host = urlparse(base_url).netloc.lower()
    # Исправлена регулярка: убраны пробелы внутри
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
        price_info = _extract_price(raw_txt)
        t_start, t_end = extract_time(raw_txt)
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
        k = (href, start_dt.isoformat(), t_start)
        if k in seen:
            continue
        seen.add(k)
        ev.append({
            'title': txt,
            's': start_dt.isoformat(),
            'e': end_dt.isoformat(),
            't_start': t_start,
            't_end': t_end,
            'city': city,
            'url': href,
            'src': src,
            'place': place,
            'price': price_info['price'],
            'price_type': price_info['price_type'],
            'reg': price_info['reg'],
            'cat': classify(txt, place, src),
        })
    return ev


def src_ict2go():
    base = 'https://ict2go.ru/events/'
    raw = get(base)
    if not raw:
        return None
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
            't_start': '',
            't_end': '',
            'city': 'msk',
            'url': base,
            'src': 'ict2go',
            'place': '',
            'price': '',
            'price_type': 'unknown',
            'reg': False,
            'cat': classify(title, '', 'ict2go'),
        })
    return ev


def src_allevents(city, slug):
    base = f'https://all-events.ru/events/calendar/city-is-{slug}/?bxajaxid=/'
    raw = get(base)
    if not raw:
        return None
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
            't_start': '',
            't_end': '',
            'city': city,
            'url': 'https://all-events.ru/events/',
            'src': 'all-events',
            'place': '',
            'price': '',
            'price_type': 'unknown',
            'reg': False,
            'cat': classify(title, '', 'all-events'),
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
        r = SESSION.get(url, timeout=20)
        if r.status_code != 200:
            return None
        data = r.json().get('results', [])
    except Exception:
        return None
    today = date.today()
    out = []
    for item in data:
        title = clean_event_title(item.get('title'), src='kudago')
        if _bad_title(title):
            continue
        place_title = norm((item.get('place') or {}).get('title'))[:60]
        raw_price = norm(item.get('price'))
        price_info = _extract_price(raw_price)
        seen_sessions = set()
        for d in (item.get('dates') or []):
            ts_s = d.get('start')
            ts_e = d.get('end') or ts_s
            if not ts_s:
                continue
            dt_s = date.fromtimestamp(ts_s)
            dt_e = date.fromtimestamp(ts_e) if ts_e >= ts_s else dt_s
            if dt_e < today - timedelta(days=1):
                continue
            t_start = datetime.fromtimestamp(ts_s).strftime('%H:%M')
            if t_start == '00:00':
                t_start = ''
            sk = (dt_s.isoformat(), dt_e.isoformat(), t_start)
            if sk in seen_sessions:
                continue
            seen_sessions.add(sk)
            out.append({
                'title': title,
                's': dt_s.isoformat(),
                'e': dt_e.isoformat(),
                't_start': t_start,
                't_end': '',
                'city': city,
                'url': item.get('site_url') or 'https://kudago.com',
                'src': 'kudago',
                'place': place_title,
                'price': price_info['price'] or raw_price[:30],
                'price_type': price_info['price_type'],
                'reg': price_info['reg'],
                'cat': classify(title, place_title, 'kudago'),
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


def _post_date(b):
    m = re.search(r'(?is)<time[^>]+datetime="(\d{4}-\d{2}-\d{2})', b)
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def _pid(b):
    m = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="[^"]*/(\d+)"', b)
    return int(m.group(1)) if m else 0


def src_tg_channel(username, city, strict=False):
    all_blocks, seen = [], set()
    url = 'https://t.me/s/' + username
    got_any_page = False
    for _ in range(TG_PAGES):
        raw = get(url)
        if not raw:
            break
        got_any_page = True
        if 'tgme_widget_message' not in raw:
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
    if not got_any_page:
        return None
    ev = []
    for b in all_blocks:
        text = _post_text(b)
        if not text:
            continue
        post_dt = _post_date(b)
        ml = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="([^"]+)"', b)
        post = html.unescape(ml.group(1)) if ml else 'https://t.me/' + username
        item = extract_event_from_text(text, city, post, 'TG:' + username, strict=strict, ref_date=post_dt)
        if item:
            ev.append(item)
    return ev


def _fetch_vk_html(slug):
    for url in (f'https://m.vk.com/{slug}', f'https://vk.com/{slug}'):
        try:
            r = SESSION.get(url, timeout=25, allow_redirects=True)
            txt = r.text or ''
            low = txt.lower()
            if r.status_code >= 400 or not txt:
                continue
            if 'captcha' in low or ('вход в вконтакте' in low and 'wall_item' not in low):
                # VK блокирует без авторизации — это ожидаемо, не шумим в лог
                continue
            return txt, str(r.url)
        except Exception as e:
            print(f'  VK {slug}: err {str(e)[:60]}')
    return '', f'https://vk.com/{slug}'


def src_vk_channel(slug, city):
    raw, final_url = _fetch_vk_html(slug)
    if not raw:
        return None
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
    failed_sources = set()
    ok_sources = set()
    tasks = [('ict2go', src_ict2go)]
    for name, url, city in WEB_SOURCES:
        tasks.append((name, lambda u=url, c=city, s=name: _scrape_links_page(u, c, s)))
    for city, slugs in CITY_SLUGS.items():
        tasks.append((f'all-events-{city}', lambda c=city, s=slugs['allevents']: src_allevents(c, s)))
        tasks.append(('gorodzovet', lambda c=city, s=slugs['gorodov']: _scrape_links_page(f'https://gorodzovet.ru/{s}/weekend/', c, 'gorodzovet')))
        tasks.append(('afisha.ru', lambda c=city, s=slugs['afisha']: _scrape_links_page(f'https://www.afisha.ru/{s}/events/na-vyhodnye/', c, 'afisha.ru')))
        tasks.append(('timepad', lambda c=city, s=slugs['timepad']: _scrape_links_page(f'https://afisha.timepad.ru/{s}/events', c, 'timepad')))
        tasks.append(('afisha-gorodov', lambda c=city, s=slugs['gorodov']: _scrape_links_page(f'https://afisha-gorodov.ru/{s}/', c, 'afisha-gorodov')))
        if slugs['kudago']:
            tasks.append(('kudago', lambda c=city, s=slugs['kudago']: src_kudago(c, s)))
    for src_name, fn in tasks:
        res = fn()
        if res is None:
            failed_sources.add(src_name)
            print(src_name, '-> FAILED (keeping previous)')
        else:
            ok_sources.add(src_name)
            ev += res
            print(src_name, '->', len(res))
    for username, city in TG_AFISHA_CHANNELS:
        src_name = 'TG:' + username
        res = src_tg_channel(username, city, strict=False)
        if res is None:
            failed_sources.add(src_name)
            print('TG-AFISHA', username, '-> FAILED')
        else:
            ok_sources.add(src_name)
            ev += res
            print('TG-AFISHA', username, '->', len(res))
    for username, city in TG_NEWS_CHANNELS:
        src_name = 'TG:' + username
        res = src_tg_channel(username, city, strict=True)
        if res is None:
            failed_sources.add(src_name)
            print('TG-NEWS', username, '-> FAILED')
        else:
            ok_sources.add(src_name)
            ev += res
            print('TG-NEWS', username, '->', len(res))
    for slug, city in VK_CHANNELS:
        src_name = 'VK:' + slug
        res = src_vk_channel(slug, city)
        if res is None:
            failed_sources.add(src_name)
            print('VK', slug, '-> FAILED')
        else:
            ok_sources.add(src_name)
            ev += res
            print('VK', slug, '->', len(res))
    by_city = {}
    by_cat = {}
    for e in ev:
        by_city[e['city']] = by_city.get(e['city'], 0) + 1
        by_cat[e.get('cat', 'other')] = by_cat.get(e.get('cat', 'other'), 0) + 1
    print('BY_CITY:', by_city)
    print('BY_CAT:', by_cat)
    print('FAILED:', len(failed_sources))
    return ev, ok_sources, failed_sources


def fetch_kv_json(acc, ns, tok, key):
    url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/{key}'
    try:
        r = SESSION.get(url, headers={'Authorization': f'Bearer {tok}'}, timeout=30)
        if r.status_code == 404:
            return []
        if r.status_code != 200:
            print(f'GET KV {key} HTTP {r.status_code}')
            return None
        data = r.json()
        return data if isinstance(data, list) else []
    except Exception as e:
        print(f'GET KV {key} error:', str(e)[:120])
        return None


def _norm_key(e):
    title = re.sub(r'[^\wа-яёa-z0-9]+', ' ', (e.get('title') or '').lower()).strip()[:60]
    place = re.sub(r'[^\wа-яёa-z0-9]+', ' ', (e.get('place') or '').lower()).strip()[:30]
    return (e.get('city') or '', e.get('s') or '', e.get('t_start') or '', title, place)


def merge_events(existing, scraped, blacklist, failed_sources):
    today_str = (date.today() - timedelta(days=1)).isoformat()
    blocked = {re.sub(r'\s+', ' ', str(x).lower()).strip()[:60] for x in blacklist if x}
    kept = []
    for e in existing:
        if e.get('src') == 'вручную':
            kept.append(e)
        elif e.get('src') in failed_sources and (e.get('e') or e.get('s') or '') >= today_str:
            kept.append(e)
    by_key = {}
    for e in kept + scraped:
        t_norm = re.sub(r'\s+', ' ', (e.get('title') or '').lower()).strip()[:60]
        if e.get('src') != 'вручную' and (t_norm in blocked or _bad_title(t_norm)):
            continue
        k = _norm_key(e)
        prev = by_key.get(k)
        if not prev:
            by_key[k] = e
        else:
            prev_score = (10 if prev.get('src') == 'вручную' else 0) + bool(prev.get('price')) + bool(prev.get('place')) + bool(prev.get('t_start'))
            new_score = (10 if e.get('src') == 'вручную' else 0) + bool(e.get('price')) + bool(e.get('place')) + bool(e.get('t_start'))
            if new_score > prev_score:
                by_key[k] = e
    result = list(by_key.values())
    result.sort(key=lambda x: (x.get('s') or '', x.get('t_start') or '99:99', x.get('title') or ''))
    return result


def push(events, failed_sources):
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
    if existing is None:
        print('ABORT PUSH: failed to read existing events from KV')
        return
    blacklist = fetch_kv_json(acc, ns, tok, 'blacklist')
    if blacklist is None:
        blacklist = []
    final_events = merge_events(existing, events, blacklist, failed_sources)
    url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/events'
    r = SESSION.put(
        url,
        headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
        data=json.dumps(final_events, ensure_ascii=False).encode('utf-8'),
        timeout=30,
    )
    print('push', r.status_code, 'total=', len(final_events), 'kept_failed=', len(failed_sources), r.text[:250])
    meta_url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/collector_meta'
    meta_payload = {
        'failed_count': len(failed_sources),
        'total_events': len(final_events),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }
    try:
        rm = SESSION.put(
            meta_url,
            headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
            data=json.dumps(meta_payload, ensure_ascii=False).encode('utf-8'),
            timeout=15,
        )
        print('push collector_meta', rm.status_code)
    except Exception as e:
        print('push collector_meta error:', str(e)[:120])

    # Алерт админу, если много источников упало
    total = len(failed_sources) + len([s for s in events if s.get('src')])
    if failed_sources and len(failed_sources) > 5:
        alert(
            f'<b>Часть источников не отвечает</b>\n{len(failed_sources)} из примерно {total}.\n'
            f'Каталог обновлён, выдача может быть неполной.\n\n'
            f'Упавшие: {", ".join(sorted(failed_sources)[:10])}',
            'partial_fail',
            hours=6,
        )


if __name__ == '__main__':
    ev, ok_src, fail_src = collect()
    print('collected', len(ev), 'ok_sources=', len(ok_src), 'failed_sources=', len(fail_src))
    if os.environ.get('DRY_RUN') != '1':
        push(ev, fail_src)
