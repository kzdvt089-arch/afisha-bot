import requests, json, os, re, html
from datetime import datetime, date, timedelta
from urllib.parse import urljoin

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
HEADERS = {'User-Agent': UA, 'Accept-Language': 'ru-RU,ru;q=0.9'}

# === СЮДА ВПИШИ СВОИ КАНАЛЫ-АФИШИ: (юзернейм_без_собаки, город) ===
# город: msk / spb / sam / ore / online
TG_CHANNELS = [
    ('go_orenburg', 'ore'),
    # ('kuda_poyti_spb', 'spb'),
    # ('afisha_samara', 'sam'),
]
# ===================================================================

NEWS_STOP = ['по итогам', 'определил', 'сообщает', 'стало известно', 'рейтинг',
             'итоги', 'подвели', 'назвали', 'выбрал', 'выбрала', 'выбрали',
             'открыл', 'открыла', 'запустил', 'запустила', 'завершил', 'завершила']

def get(url):
    try:
        return requests.get(url, headers=HEADERS, timeout=30).text
    except Exception as e:
        print('GET error', url, str(e)[:60])
        return ''

def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip()

def untag(h):
    h = re.sub(r'(?is)<(script|style).*?</\1>', ' ', h)
    h = re.sub(r'(?i)<br\s*/?>', '\n', h)
    return html.unescape(re.sub(r'(?s)<[^>]+>', '\n', h))

def lines(h):
    return [norm(x) for x in untag(h).split('\n') if norm(x)]

MON = {'янв':1,'фев':2,'мар':3,'апр':4,'мая':5,'май':5,'июн':6,'июл':7,
       'авг':8,'сен':9,'окт':10,'ноя':11,'дек':12}
def _mon(w):
    w = (w or '').lower()
    for k in ['янв','фев','мар','апр','мая','июн','июл','авг','сен','окт','ноя','дек']:
        if w.startswith(k): return MON[k]
    return None

def _mk(mn, d):
    now = date.today()
    try: dt = date(now.year, mn, d)
    except: return None
    if dt < now - timedelta(days=30):
        try: dt = date(now.year + 1, mn, d)
        except: return None
    return dt

def collect_dates(text):
    out = set()
    # месяц словами: числа/диапазоны стоят ПЕРЕД словом месяца
    for mm in re.finditer(r'(январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]\w*|июн\w*|июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)', text, re.I):
        mn = _mon(mm.group(1))
        if not mn: continue
        window = text[max(0, mm.start() - 90):mm.start()]
        for dm in re.finditer(r'(\d{1,2})(?:\s*(?:[–—\-]|по)\s*(\d{1,2}))?', window):
            a = int(dm.group(1)); b = dm.group(2)
            if not (1 <= a <= 31): continue
            if b:
                b = int(b)
                if 1 <= b <= 31 and b >= a:
                    for d in range(a, b + 1):
                        dt = _mk(mn, d)
                        if dt: out.add(dt)
                else:
                    dt = _mk(mn, a)
                    if dt: out.add(dt)
            else:
                dt = _mk(mn, a)
                if dt: out.add(dt)
    # числовые дд.мм(.гггг)
    for dm in re.finditer(r'(\d{1,2})\s*[.–\-]\s*(\d{1,2})(?:\s*[.–\-]\s*(\d{2,4}))?', text):
        d = int(dm.group(1)); mn = int(dm.group(2))
        if not (1 <= d <= 31 and 1 <= mn <= 12): continue
        dt = _mk(mn, d)
        if dt: out.add(dt)
    return sorted(out)

def _city(t):
    tl = (t or '').lower()
    if 'москв' in tl or 'мытищ' in tl or 'красногорск' in tl or 'химк' in tl: return 'msk'
    if 'петербург' in tl or 'питер' in tl or 'спб' in tl: return 'spb'
    if 'самар' in tl: return 'sam'
    if 'оренбург' in tl or 'орск' in tl: return 'ore'
    return None

def _bad_title(t):
    if not t or len(t) < 8: return True
    if re.match(r'^\d{2}\.\d{2}\.\d{2,4}', t): return True
    if re.fullmatch(r'[\W\d]+', t): return True
    if t.lower() in ('реклама', 'подробнее', 'еще мероприятия'): return True
    return False

def _title_after(L, idx):
    for w in L[idx:idx + 6]:
        if _bad_title(w): continue
        if re.fullmatch(r'[\W\d]+', w): continue
        if 'Россия' in w and len(w) < 25: continue
        if _city(w) and len(w) < 25: continue
        return w.replace(' Хит', '')[:140]
    return ''

def _href_for(raw, title, base):
    tl = title.lower()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw):
        txt = norm(untag(m.group(2)))
        if txt and len(txt) > 5 and (txt.lower()[:30] in tl or tl[:30] in txt.lower()):
            h = html.unescape(m.group(1))
            if h.startswith('http') or h.startswith('/'):
                return urljoin(base, h)
    return base

def src_ict2go():
    base = 'https://ict2go.ru/events/'
    raw = get(base)
    if not raw: return []
    L = lines(raw); ev = []
    for i, x in enumerate(L):
        ds = re.findall(r'\d{2}\.\d{2}\.\d{2,4}', x)
        if not ds or len(x) > 60: continue
        dts = collect_dates(x)
        if not dts: continue
        city = _city(x); k = i + 1
        if not city:
            for j in range(i + 1, min(i + 6, len(L))):
                if _city(L[j]): city = _city(L[j]); k = j + 1; break
        if not city: continue
        title = _title_after(L, k)
        if not title: continue
        ev.append({'title': title, 's': dts[0].isoformat(), 'e': dts[-1].isoformat(),
                   'city': city, 'url': _href_for(raw, title, base), 'src': 'ict2go', 'place': '', 'price': ''})
    return ev

def src_allevents(city, slug):
    base = 'https://all-events.ru/events/calendar/city-is-%s/?bxajaxid=/' % slug
    raw = get(base)
    if not raw: return []
    L = lines(raw); ev = []
    for i, x in enumerate(L):
        ds = re.findall(r'\d{2}\.\d{2}\.\d{2,4}', x)
        if not ds or len(x) > 60: continue
        dts = collect_dates(x)
        if not dts: continue
        ctx = ' '.join(L[i + 1:i + 4])
        cc = _city(ctx) or _city(x) or city
        title = L[i - 1] if i else ''
        if _bad_title(title): title = _title_after(L, i + 1)
        if _bad_title(title): continue
        ev.append({'title': title, 's': dts[0].isoformat(), 'e': dts[-1].isoformat(),
                   'city': cc, 'url': _href_for(raw, title, base) or 'https://all-events.ru/events/',
                   'src': 'all-events', 'place': '', 'price': ''})
    return ev

def _post_text(b):
    """Весь текст поста: от блока text до footer (или до конца блока)."""
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)<div class="tgme_widget_message_footer', b)
    if m: return m.group(1)
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>', b)
    return m.group(1) if m else ''

def src_tg_channel(username, city):
    raw = get('https://t.me/s/' + username)
    if not raw or 'tgme_widget_message' not in raw:
        print('TG', username, 'EMPTY html')
        return []
    blocks = re.split(r'(?i)<div class="tgme_widget_message_wrap', raw)[1:]
    print('TG', username, 'posts_in_feed=', len(blocks))
    ev = []
    for b in blocks:
        text = _post_text(b)
        if not text: continue
        dts = collect_dates(text)
        if not dts or len(dts) > 40: continue
        low = text.lower()
        if any(s in low for s in NEWS_STOP):
            continue
        L = lines(text)
        title = ''
        for w in L:
            if not _bad_title(w) and not collect_dates(w):
                title = w[:140]; break
        if _bad_title(title): continue
        ml = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="([^"]+)"', b)
        post = html.unescape(ml.group(1)) if ml else 'https://t.me/' + username
        print('  +', dts[0].isoformat(), '..', dts[-1].isoformat(), '|', title[:50])
        ev.append({'title': title, 's': dts[0].isoformat(), 'e': dts[-1].isoformat(),
                   'city': city, 'url': post, 'src': 'TG:' + username, 'place': '', 'price': ''})
    return ev

def collect():
    ev = []
    for name, fn in [('ict2go', src_ict2go),
                     ('all-events moscow', lambda: src_allevents('msk', 'moskva')),
                     ('all-events samara', lambda: src_allevents('sam', 'samara')),
                     ('all-events orenburg', lambda: src_allevents('ore', 'orenburg'))]:
        before = len(ev); ev += fn(); print(name, '->', len(ev) - before)
    for username, city in TG_CHANNELS:
        before = len(ev); ev += src_tg_channel(username, city); print('TG', username, 'TOTAL ->', len(ev) - before)
    return ev

def push(events):
    acc = os.environ.get('CF_ACCOUNT_ID', '').strip()
    ns = os.environ.get('CF_NAMESPACE_ID', '').strip()
    tok = os.environ.get('CF_KV_TOKEN', '').strip()
    print('DIAG account len=', len(acc), 'ns len=', len(ns), 'token len=', len(tok))
    if not acc or not ns or not tok:
        print('ERROR: missing secrets'); return
    url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/events'
    try:
        r = requests.put(url, headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
                         data=json.dumps(events, ensure_ascii=False).encode('utf-8'), timeout=30)
        print('push', r.status_code, r.text[:300])
    except Exception as e:
        print('push ERROR:', str(e)[:200])

if __name__ == '__main__':
    ev = collect()
    print('collected', len(ev))
    push(ev)
