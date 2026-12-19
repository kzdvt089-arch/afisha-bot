import requests, json, os, re, html
from datetime import datetime, date, timedelta

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
HEADERS = {'User-Agent': UA, 'Accept-Language': 'ru-RU,ru;q=0.9'}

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

def parse_ru(x):
    p = x.split('.')
    if len(p) != 3: return None
    y = int(p[2]); y = y + 2000 if y < 100 else y
    try: return date(y, int(p[1]), int(p[0]))
    except: return None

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
    if re.fullmatch(r'[\d\.\s\-–—:,]+', t): return True
    if t.lower() in ('реклама', 'подробнее', 'еще мероприятия'): return True
    return False

def _title_after(L, idx):
    for w in L[idx:idx+6]:
        if _bad_title(w): continue
        if re.fullmatch(r'[\W\d]+', w): continue
        if 'Россия' in w and len(w) < 25: continue
        if _city(w) and len(w) < 25: continue
        return w.replace(' Хит', '')
    return ''

def _href_for(raw, title, base):
    tl = title.lower()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', raw):
        txt = norm(untag(m.group(2)))
        if txt and len(txt) > 5 and (txt.lower()[:30] in tl or tl[:30] in txt.lower()):
            h = html.unescape(m.group(1))
            if h.startswith('http') or h.startswith('/'):
                from urllib.parse import urljoin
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
        sd, ed = parse_ru(ds[0]), parse_ru(ds[-1])
        if not sd: continue
        city = _city(x); k = i + 1
        if not city:
            for j in range(i+1, min(i+6, len(L))):
                if _city(L[j]): city = _city(L[j]); k = j + 1; break
        if not city: continue
        title = _title_after(L, k)
        if not title: continue
        url = _href_for(raw, title, base)
        ev.append({'title': title, 's': sd.isoformat(), 'e': ed.isoformat(),
                   'city': city, 'url': url, 'src': 'ict2go', 'place': '', 'price': ''})
    return ev

def src_allevents(city, slug):
    base = 'https://all-events.ru/events/calendar/city-is-%s/?bxajaxid=/' % slug
    raw = get(base)
    if not raw: return []
    L = lines(raw); ev = []
    for i, x in enumerate(L):
        ds = re.findall(r'\d{2}\.\d{2}\.\d{2,4}', x)
        if not ds or len(x) > 60: continue
        sd, ed = parse_ru(ds[0]), parse_ru(ds[-1])
        if not sd: continue
        ctx = ' '.join(L[i+1:i+4])
        cc = _city(ctx) or _city(x) or city
        title = L[i-1] if i else ''
        if _bad_title(title): title = _title_after(L, i+1)
        if _bad_title(title): continue
        url = _href_for(raw, title, base) or 'https://all-events.ru/events/'
        ev.append({'title': title, 's': sd.isoformat(), 'e': ed.isoformat(),
                   'city': cc, 'url': url, 'src': 'all-events', 'place': '', 'price': ''})
    return ev

def collect():
    print('fetching ict2go...')
    ev = src_ict2go()
    print('  got', len(ev))
    print('fetching all-events moscow...')
    ev += src_allevents('msk', 'moskva')
    print('  got', len(ev) - len([e for e in ev if e['src'] == 'ict2go']))
    print('fetching all-events samara...')
    before = len(ev)
    ev += src_allevents('sam', 'samara')
    print('  got', len(ev) - before)
    print('fetching all-events orenburg...')
    before = len(ev)
    ev += src_allevents('ore', 'orenburg')
    print('  got', len(ev) - before)
    return ev

def push(events):
    acc = os.environ.get('CF_ACCOUNT_ID', '')
    ns = os.environ.get('CF_NAMESPACE_ID', '')
    tok = os.environ.get('CF_KV_TOKEN', '')
    if not acc or not ns or not tok:
        print('ERROR: missing secrets. CF_ACCOUNT_ID, CF_NAMESPACE_ID, CF_KV_TOKEN must be set')
        return
    url = f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/events'
    try:
        r = requests.put(url,
            headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'},
            data=json.dumps(events, ensure_ascii=False).encode('utf-8'),
            timeout=30)
        print('push', r.status_code, r.text[:300])
    except Exception as e:
        print('push ERROR:', str(e)[:200])

if __name__ == '__main__':
    ev = collect()
    print('collected', len(ev))
    push(ev)
