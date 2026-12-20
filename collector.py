import html
import json
import os
import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin

import requests

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
HEADERS = {'User-Agent': UA, 'Accept-Language': 'ru-RU,ru;q=0.9'}

CITY_SLUGS = {
    'msk': {'timepad': 'moscow', 'gorodov': 'moskva', 'afisha': 'msk', 'allevents': 'moskva', 'kudago': 'msk'},
    'spb': {'timepad': 'saint-petersburg', 'gorodov': 'sankt-peterburg', 'afisha': 'spb', 'allevents': 'sankt-peterburg', 'kudago': 'spb'},
    'sam': {'timepad': 'samara', 'gorodov': 'samara', 'afisha': 'samara', 'allevents': 'samara', 'kudago': None},
    'ore': {'timepad': 'orenburg', 'gorodov': 'orenburg', 'afisha': 'orenburg', 'allevents': 'orenburg', 'kudago': None},
}

# === АФИШНЫЕ TG-КАНАЛЫ (мягкий фильтр) ===
TG_AFISHA_CHANNELS = [
    # Оренбург и регионы
    ('look_at_stars', 'ore'),
    ('RobinOren', 'ore'),
    ('foodcity56', 'ore'),
    ('afishaorb', 'ore'),
    ('setkaGO', 'ore'),
    ('go_orenburg', 'ore'),
    ('afisha56', 'ore'),
    ('afisha_samara', 'sam'),
    ('afishaspbtop', 'spb'),
    # Москва и площадки
    ('afishams', 'msk'),
    ('afisha', 'msk'),
    ('kudago', 'msk'),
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

# === НОВОСТНЫЕ TG-КАНАЛЫ (строгий фильтр событий) ===
TG_NEWS_CHANNELS = [
    ('orenburg', 'ore'),
    ('orenburg_media', 'ore'),
    ('orenburg_smi', 'ore'),
    ('press_sluzhba56', 'ore'),
]

TG_PAGES = 12

VK_CHANNELS = [
    # Оренбург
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
    # Москва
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
# ==================================================

NEWS_STOP = [
    'по итогам', 'определил', 'сообщает', 'стало известно', 'рейтинг',
    'итоги', 'подвели', 'назвали', 'выбрал', 'выбрала', 'выбрали',
    'затронет', 'запланированы рейсы', 'дтп', 'пожар', 'пропал человек',
    'погиб', 'задержали', 'полиция', 'прокуратура', 'суд вынес',
    'похолодан', 'потеплен', 'мороз', 'синоптик', 'прогноз погоды',
    'снегопад', 'гололед', 'гололёд', 'метель', 'штормовое', 'ветер до',
    'температура воздуха', 'осадки', 'гидромет', 'мчс предупреждает',
    'надвигается',
    'подарки', 'нашли подарки', 'реклама', 'erid', 'скидка', 'акция в',
    'промокод', 'розыгрыш', 'подписывайтесь', 'рассрочка', 'ипотека',
    'вакансии', 'требуется', 'курс валют',
]

UI_JUNK_TITLES = {
    'пушкинская карта', 'кешбэк до 15%', 'кэшбэк до 15%', 'оплата бонусами',
    'все мероприятия', 'места в городе', 'по размеру скидки', 'выгода',
    'войти', 'ии-ассистент', 'афиша', 'кино', 'концерты', 'выставки',
    'театры', 'подписка', 'ещё мероприятия', 'еще мероприятия',
}

EVENT_WORDS_STRICT = [
    'фестиваль', 'концерт', 'выставка', 'спектакль', 'мастер-класс',
    'премьера', 'диджей', 'dj', 'квиз', 'стендап', 'шоу', 'гастроли',
    'open air', 'ярмарка', 'дискотека', 'вечеринка', 'живой звук',
    'кинопоказ', 'квартирник', 'оркестр', 'балет', 'опера', 'комедия',
    'тренинг', 'лекция', 'митап', 'экскурси', 'турнир', 'форум',
    'конференц', 'покупка билетов', 'купить билет',
]

EVENT_WORDS_SOFT = EVENT_WORDS_STRICT + [
    'приглашаем', 'праздник', 'показ', 'музыкальн', 'концертн',
    'спектакл', 'ужин', 'хор', 'встреча', 'открытие', 'ёлка', 'елка',
    'вход свободный', 'регистраци', 'билет',
]

EVENT_EMOJI_STRICT = ['🎶', '🎵', '🎤', '🎭', '🎬', '🎨', '🎻', '🎸', '🎧']
EVENT_EMOJI_SOFT = EVENT_EMOJI_STRICT + ['🎉', '🍷', '🎊', '🥳', '🎈', '🎆', '🎇', '🥂', '🎲']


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
    return re.sub(r'\s+', ' ', s or '').strip()


def untag(h):
    h = re.sub(r'(?is)<(script|style).*?</\1>', ' ', h)
    h = re.sub(r'(?i)<br\s*/?>', '\n', h)
    return html.unescape(re.sub(r'(?s)<[^>]+>', '\n', h))


def lines(h):
    return [norm(x) for x in untag(h).split('\n') if norm(x)]


MON = {
    'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5,
    'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12,
}


def _mon(w):
    w = (w or '').lower()
    for k in ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек']:
        if w.startswith(k):
            return MON[k]
    return None


def _mk(mn, d):
    now = date.today()
    try:
        dt = date(now.year, mn, d)
    except ValueError:
        return None
    if dt < now - timedelta(days=30):
        try:
            dt = date(now.year + 1, mn, d)
        except ValueError:
            return None
    return dt


def collect_dates(text):
    cleaned = re.sub(r'\b\d{1,2}:\d{2}(?:\s*[–—\-]\s*\d{1,2}:\d{2})?\b', ' ', text)
    cleaned = re.sub(r'№\s*\d+', ' ', cleaned)

    out = set()
    for mm in re.finditer(r'(январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]\w*|июн\w*|июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)', cleaned, re.I):
        mn = _mon(mm.group(1))
        if not mn:
            continue
        window = cleaned[max(0, mm.start() - 140):mm.start()]
        for dm in re.finditer(r'(?:с\s*)?(\d{1,2})(?:\s*(?:[–—\-]|по)\s*(\d{1,2}))?', window, re.I):
            a = int(dm.group(1))
            b = dm.group(2)
            if not (1 <= a <= 31):
                continue
            if b:
                b_int = int(b)
                if 1 <= b_int <= 31 and b_int >= a:
                    for d in range(a, b_int + 1):
                        dt = _mk(mn, d)
                        if dt:
                            out.add(dt)
                    continue
            dt = _mk(mn, a)
            if dt:
                out.add(dt)
    for dm in re.finditer(r'\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\b', cleaned):
        d = int(dm.group(1))
        mn = int(dm.group(2))
        if 1 <= d <= 31 and 1 <= mn <= 12:
            dt = _mk(mn, d)
            if dt:
                out.add(dt)
    return sorted(out)


def _city(t):
    tl = (t or '').lower()
    if any(x in tl for x in ['москв', 'мытищ', 'красногорск', 'химк']):
        return 'msk'
    if any(x in tl for x in ['петербург', 'питер', 'спб']):
        return 'spb'
    if 'самар' in tl:
        return 'sam'
    if any(x in tl for x in ['оренбург', 'орск']):
        return 'ore'
    return None


def _bad_title(t):
    if not t or len(t) < 6:
        return True
    tl = t.lower().strip()
    if tl in UI_JUNK_TITLES:
        return True
    if any(p in tl for p in ['кешбэк', 'кэшбэк', 'бонусами', 'размеру скидки', 'пушкинская карта']):
        return True
    if t.startswith('#') or t.startswith('@') or t.startswith('http'):
        return True
    if re.match(r'^\d{2}\.\d{2}\.\d{2,4}', t):
        return True
    if re.fullmatch(r'[\W\d]+', t):
        return True
    if tl in ('реклама', 'подробнее', 'еще мероприятия', 'читать далее'):
        return True
    return False


def _extract_place(ls):
    for w in ls:
        wl = w.lower()
        if any(k in wl for k in ['адрес:', 'место:', 'ул.', 'пр.', 'пр-т', 'трц ', 'тц ', 'музей', 'театр', 'клуб ', 'бар ', 'ресторан', 'кафе ']):
            return re.sub(r'^[📍\s]+', '', w)[:60]
    return ''


def _extract_price(text):
    tl = text.lower()
    if 'вход свободный' in tl or 'бесплатно' in tl:
        return 'Бесплатно'
    m = re.search(r'(?:от\s*)?\d[\d\s]{1,6}\s*(?:₽|руб\.?|р\.)', tl)
    if m:
        return norm(m.group(0))[:30]
    return ''


def extract_event_from_text(raw_text, city, url, src, strict=False):
    low = raw_text.lower()
    if any(s in low for s in NEWS_STOP):
        return None
    words = EVENT_WORDS_STRICT if strict else EVENT_WORDS_SOFT
    emojis = EVENT_EMOJI_STRICT if strict else EVENT_EMOJI_SOFT
    if not (any(w in low for w in words) or any(e in raw_text for e in emojis)):
        return None
    dts = collect_dates(raw_text)
    if not dts or len(dts) > 14:
        return None
    if (dts[-1] - dts[0]).days > 21:
        return None
    ls = lines(raw_text)
    title = ''
    for w in ls:
        if not _bad_title(w) and not collect_dates(w):
            title = w[:140]
            break
    if _bad_title(title):
        return None
    return {
        'title': title,
        's': dts[0].isoformat(),
        'e': dts[-1].isoformat(),
        'city': city,
        'url': url,
        'src': src,
        'place': _extract_place(ls),
        'price': _extract_price(raw_text),
    }


def _href_for(raw, title, base):
    tl = title.lower()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw):
        txt = norm(untag(m.group(2)))
        if txt and len(txt) > 5 and (txt.lower()[:30] in tl or tl[:30] in txt.lower()):
            h = html.unescape(m.group(1))
            if h.startswith('http') or h.startswith('/'):
                return urljoin(base, h)
    return base


def _title_after(L, idx):
    for w in L[idx:idx + 6]:
        if _bad_title(w) or re.fullmatch(r'[\W\d]+', w):
            continue
        if 'Россия' in w and len(w) < 25:
            continue
        if _city(w) and len(w) < 25:
            continue
        return w.replace(' Хит', '')[:140]
    return ''


def _scrape_links_page(base_url, city, src, href_pattern=r'/(?:event|events|afisha|concert|show|exhibition|theatre)/[^"\'#?]+'):
    raw = get(base_url)
    if not raw:
        return []
    ev = []
    seen = set()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', raw):
        href = urljoin(base_url, html.unescape(m.group(1)))
        if not re.search(href_pattern, href, re.I):
            continue
        txt = norm(untag(m.group(2)))
        if _bad_title(txt) or len(txt) < 10:
            continue
        dts = collect_dates(txt)
        if not dts:
            continue
        k = (href, dts[0].isoformat())
        if k in seen:
            continue
        seen.add(k)
        ev.append({
            'title': txt[:140],
            's': dts[0].isoformat(),
            'e': dts[-1].isoformat(),
            'city': city,
            'url': href,
            'src': src,
            'place': '',
            'price': '',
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
        dts = collect_dates(x)
        if not dts:
            continue
        city = _city(x)
        k = i + 1
        if not city:
            for j in range(i + 1, min(i + 6, len(L))):
                if _city(L[j]):
                    city = _city(L[j])
                    k = j + 1
                    break
        if not city:
            continue
        title = _title_after(L, k)
        if not title:
            continue
        ev.append({
            'title': title, 's': dts[0].isoformat(), 'e': dts[-1].isoformat(),
            'city': city, 'url': _href_for(raw, title, base), 'src': 'ict2go', 'place': '', 'price': '',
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
        dts = collect_dates(x)
        if not dts:
            continue
        ctx = ' '.join(L[i + 1:i + 4])
        cc = _city(ctx) or _city(x) or city
        title = L[i - 1] if i else ''
        if _bad_title(title):
            title = _title_after(L, i + 1)
        if _bad_title(title):
            continue
        ev.append({
            'title': title, 's': dts[0].isoformat(), 'e': dts[-1].isoformat(),
            'city': cc, 'url': _href_for(raw, title, base) or 'https://all-events.ru/events/',
            'src': 'all-events', 'place': '', 'price': '',
        })
    return ev


def src_gorodzovet(city, slug):
    return _scrape_links_page(f'https://gorodzovet.ru/{slug}/weekend/', city, 'gorodzovet', r'/event/[^"\'#?]+')


def src_afisha_ru(city, slug):
    base = f'https://www.afisha.ru/{slug}/events/na-vyhodnye/'
    raw = get(base)
    if not raw or 'ничего не найдено' in raw.lower():
        return []
    return _scrape_links_page(
        base, city, 'afisha.ru',
        r'/' + re.escape(slug) + r'/(?:concert|theatre|cinema|exhibition|event|events|show)/[^"\'#?]+'
    )


def src_timepad(city, slug):
    return _scrape_links_page(f'https://afisha.timepad.ru/{slug}/events', city, 'timepad', r'/event/\d+')


def src_afisha_gorodov(city, slug):
    return _scrape_links_page(f'https://afisha-gorodov.ru/{slug}/', city, 'afisha-gorodov', r'/event/[^"\'#?]+')


def src_kudago(city, location_slug):
    since = int(time.time()) - 86400
    url = (
        f'https://kudago.com/public-api/v1.4/events/'
        f'?location={location_slug}&actual_since={since}&page_size=100&fields=title,site_url,dates,place,price'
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
        title = norm(item.get('title'))
        if _bad_title(title):
            continue
        valid = []
        for d in item.get('dates') or []:
            start_ts = d.get('start')
            if start_ts and start_ts > 0:
                dt = date.fromtimestamp(start_ts)
                if dt >= today - timedelta(days=1):
                    valid.append(dt)
        if not valid:
            continue
        out.append({
            'title': title[:140], 's': min(valid).isoformat(), 'e': max(valid).isoformat(),
            'city': city, 'url': item.get('site_url') or 'https://kudago.com',
            'src': 'kudago',
            'place': norm((item.get('place') or {}).get('title'))[:60],
            'price': norm(item.get('price'))[:30],
        })
    return out


def _post_text(b):
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)<div class="tgme_widget_message_footer', b)
    if m:
        return m.group(1)
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>', b)
    return m.group(1) if m else ''


def _pid(b):
    m = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="[^"]*/(\d+)"', b)
    return int(m.group(1)) if m else 0


def src_tg_channel(username, city, strict=False):
    all_blocks = []
    seen = set()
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
            r = requests.get(
                url,
                headers={
                    'User-Agent': UA,
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Accept-Language': 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7',
                },
                timeout=25,
                allow_redirects=True,
            )
            txt = r.text or ''
            low = txt.lower()
            if r.status_code >= 400 or not txt:
                continue
            if 'captcha' in low or ('вход в вконтакте' in low and 'wall_item' not in low):
                print(f'  VK {slug}: blocked/auth ({r.status_code}, final={r.url})')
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
    tasks = [
        ('ict2go', src_ict2go),
        ('expocentr msk', lambda: _scrape_links_page('https://www.expocentr.ru/ru/events/', 'msk', 'expocentr')),
        ('vdnh msk', lambda: _scrape_links_page('https://expo.vdnh.ru/events', 'msk', 'vdnh')),
        ('bilet.mos.ru', lambda: _scrape_links_page('https://bilet.mos.ru', 'msk', 'bilet.mos.ru')),
        ('kudamoscow', lambda: _scrape_links_page('https://kudamoscow.ru', 'msk', 'kudamoscow')),
        ('ticketland', lambda: _scrape_links_page('https://www.ticketland.ru/afisha', 'msk', 'ticketland')),
        ('mosmolodezh', lambda: _scrape_links_page('https://mosmolodezh.ru/events', 'msk', 'mosmolodezh')),
        ('gorbilet msk', lambda: _scrape_links_page('https://gorbilet.ru/msk/', 'msk', 'gorbilet')),
        ('russia.ru', lambda: _scrape_links_page('https://russia.ru/events', 'msk', 'russia.ru')),
    ]

    for city, slugs in CITY_SLUGS.items():
        tasks.append((f'all-events {city}', lambda c=city, s=slugs['allevents']: src_allevents(c, s)))
        tasks.append((f'gorodzovet {city}', lambda c=city, s=slugs['gorodov']: src_gorodzovet(c, s)))
        tasks.append((f'afisha.ru {city}', lambda c=city, s=slugs['afisha']: src_afisha_ru(c, s)))
        tasks.append((f'timepad {city}', lambda c=city, s=slugs['timepad']: src_timepad(c, s)))
        tasks.append((f'afisha-gorodov {city}', lambda c=city, s=slugs['gorodov']: src_afisha_gorodov(c, s)))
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

    def key_of(e):
        t = re.sub(r'\s+', ' ', (e.get('title') or '').lower()).strip()[:60]
        return (e.get('city') or '', e.get('s') or '', t)

    for e in manual:
        seen.add(key_of(e))
    for e in scraped:
        t_norm = re.sub(r'\s+', ' ', (e.get('title') or '').lower()).strip()[:60]
        if t_norm in blocked or t_norm in UI_JUNK_TITLES:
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
