import requests, json, os, re
from datetime import datetime

def get(url):
    try:
        return requests.get(url, headers={'User-Agent':'Mozilla/5.0','Accept-Language':'ru-RU'}, timeout=30).text
    except Exception:
        return ''

def parse_dates(text):
    out=[]
    months={'янв':1,'фев':2,'мар':3,'апр':4,'мая':5,'июн':6,'июл':7,'авг':8,'сен':9,'окт':10,'ноя':11,'дек':12}
    for m in re.finditer(r'(\d{1,2})\s+(январ|феврал|март|апрел|мая|июн|июл|август|сентябр|октябр|ноябр|декабр)', text, re.I):
        d=int(m.group(1)); mon=m.group(2).lower()[:3]; mn=months.get(mon)
        if mn and 1<=d<=31:
            now=datetime.now(); y=now.year+(1 if mn<now.month else 0)
            try: out.append(datetime(y,mn,d).strftime('%Y-%m-%d'))
            except Exception: pass
    return sorted(set(out))

def collect():
    ev=[]
    for name,url,city in [('ict2go','https://ict2go.ru/events/','msk'),
                          ('all-events','https://all-events.ru/events/calendar/city-is-moskva/?bxajaxid=/','msk')]:
        html=get(url)
        for block in re.findall(r'<div[^>]*>([\s\S]*?)</div>', html):
            ds=parse_dates(block); tm=re.search(r'<h[34][^>]*>([\s\S]*?)</h[34]>', block)
            if ds and tm:
                title=re.sub(r'<[^>]+>','',tm.group(1)).strip()
                if len(title)>8:
                    ev.append({'title':title,'s':ds[0],'e':ds[-1],'city':city,'url':url,'src':name,'place':'','price':''})
    return ev

def push(events):
    acc=os.environ['CF_ACCOUNT_ID']; ns=os.environ['CF_NAMESPACE_ID']; tok=os.environ['CF_KV_TOKEN']
    url=f'https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}/values/events'
    r=requests.put(url, headers={'Authorization':f'Bearer {tok}','Content-Type':'application/json'}, data=json.dumps(events, ensure_ascii=False).encode('utf-8'))
    print('push', r.status_code, r.text[:200])

if __name__=='__main__':
    ev=collect(); print('collected', len(ev)); push(ev)
