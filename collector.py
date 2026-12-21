# -*- coding: utf-8 -*-
"""
collector-v2.py — сбор событий: Москва, СПб, Самара, Оренбург (+области) и Онлайн.

Что делает:
  - обходит кассы, афиши, площадки, Telegram, VK;
  - приводит всё к одной карточке: дата, время, место, вход, ссылка, категория;
  - областные площадки относит к городу-родителю (Тольятти/Сызрань -> sam, Орск/Кувандык -> ore);
  - онлайн-события относит в город online;
  * перед записью делает копию каталога в events_backup;
  * если сбор провалился массово — не перезаписывает каталог и сообщает админу;
  * источник, не ответивший 5 прогонов подряд, отключается до суточной пробы;
  * пишет метрики в stats для админ-панели бота.

ENV: CF_ACCOUNT_ID, CF_NAMESPACE_ID, CF_KV_TOKEN, BOT_TOKEN?, ADMIN_ID?,
     DRY_RUN=1, FORCE_ALL=1, FORCE_PUSH=1, MAX_WORKERS=8, HTTP_TIMEOUT=20,
     TG_PAGES=10, HORIZON_DAYS=190, GUARD_MIN_RATIO=0.6, GUARD_MAX_FAIL=0.5,
     QUARANTINE_AFTER=5, DEDUP_BY_PLACE=0
"""

import html
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import requests

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
HEADERS = {'User-Agent': UA, 'Accept-Language': 'ru-RU,ru;q=0.9'}

DRY_RUN = os.environ.get('DRY_RUN') == '1'
FORCE_ALL = os.environ.get('FORCE_ALL') == '1'
FORCE_PUSH = os.environ.get('FORCE_PUSH') == '1'
MAX_WORKERS = int(os.environ.get('MAX_WORKERS', '8'))
HTTP_TIMEOUT = int(os.environ.get('HTTP_TIMEOUT', '20'))
TG_PAGES = int(os.environ.get('TG_PAGES', '10'))
HORIZON_DAYS = int(os.environ.get('HORIZON_DAYS', '190'))
GUARD_MIN_RATIO = float(os.environ.get('GUARD_MIN_RATIO', '0.6'))
GUARD_MAX_FAIL = float(os.environ.get('GUARD_MAX_FAIL', '0.5'))
QUARANTINE_AFTER = int(os.environ.get('QUARANTINE_AFTER', '5'))
DEDUP_BY_PLACE = os.environ.get('DEDUP_BY_PLACE', '0') == '1'

KV = {
    'acc': os.environ.get('CF_ACCOUNT_ID', '').strip(),
    'ns': os.environ.get('CF_NAMESPACE_ID', '').strip(),
    'tok': os.environ.get('CF_KV_TOKEN', '').strip(),
}

CITY_SLUGS = {
    'msk': {'timepad': 'moscow', 'gorodov': 'moskva', 'afisha': 'msk', 'allevents': 'moskva'},
    'spb': {'timepad': 'saint-petersburg', 'gorodov': 'sankt-peterburg', 'afisha': 'spb', 'allevents': 'sankt-peterburg'},
    'sam': {'timepad': 'samara', 'gorodov': 'samara', 'afisha': 'samara', 'allevents': 'samara'},
    'ore': {'timepad': 'orenburg', 'gorodov': 'orenburg', 'afisha': 'orenburg', 'allevents': 'orenburg'},
}

TG_AFISHA_CHANNELS = [
    ('look_at_stars', 'ore'), ('RobinOren', 'ore'), ('foodcity56', 'ore'),
    ('afishaorb', 'ore'), ('afisha56', 'ore'),
    ('afisha_samara', 'sam'), ('FrancAffiche', 'sam'),
    ('afishaspbtop', 'spb'), ('spbafisha', 'spb'), ('gopeterburg', 'spb'),
    ('afishams', 'msk'), ('afisha', 'msk'), ('shodim_msk', 'msk'),
    ('moscow_dla_was', 'msk'), ('msk_af', 'msk'), ('dgmoskva', 'msk'),
    ('moskvasdetmi', 'msk'), ('ritmMoscow', 'msk'), ('moscowculturelife', 'msk'),
    ('msk_deti', 'msk'), ('moscow_snob', 'msk'), ('mcktime', 'msk'),
    ('uptown_moscow', 'msk'), ('moscowach', 'msk'),
    ('smp_racing', 'msk'), ('smp_rskg', 'msk'), ('moscowraceway_official', 'msk'),
    ('depomos', 'msk'), ('trivokzaladepo', 'msk'), ('detstvo_msk', 'msk'),
    ('moscowfests', 'msk'), ('parkyauza_news', 'msk'), ('russpassmag', 'msk'),
    ('TimepadRU', 'msk'), ('gowithRussia', 'msk'),
    ('moscow_culture', 'msk'), ('mosmuseum', 'msk'), ('dvevmoskve', 'msk'),
    ('kudashechnaya', 'msk'), ('mskafisha', 'msk'), ('freemoscowevent', 'msk'),
    ('freeartnewsletter', 'msk'), ('moscowes', 'msk'), ('hlebozavod9', 'msk'),
    ('boilingpoints', 'msk'),
]

TG_NEWS_CHANNELS = [
    ('orenburg', 'ore'), ('orenburg_media', 'ore'), ('orenburg_smi', 'ore'),
    ('press_sluzhba56', 'ore'), ('orenburg_tg', 'ore'), ('glavnoe56', 'ore'),
    ('solntsev_official', 'ore'),
    ('adm_samara', 'sam'), ('SamarOblast', 'sam'), ('fedorishchev_official', 'sam'),
    ('kult_spb', 'spb'), ('a_beglov', 'spb'),
    ('tpp_rf', 'msk'), ('hseinc', 'msk'),
]

VK_CHANNELS = [
    ('foodcity_orenburg', 'ore'), ('zima_v_orenburge', 'ore'), ('molodoren', 'ore'),
    ('goragrebeni', 'ore'), ('cool__weekend', 'ore'), ('m_art_museum', 'ore'),
    ('kudaoren56', 'ore'), ('oren_afisha', 'ore'), ('afishaorb', 'ore'),
    ('kudashoditsdetmiorenburg', 'ore'), ('orengo1', 'ore'), ('neskuchno56', 'ore'),
    ('afisha_oren', 'ore'), ('afisha_orenburg', 'ore'), ('neurobussines_6', 'ore'),
    ('nashivgorodeoren', 'ore'), ('orenburg.kassir', 'ore'), ('orenfilarmonia56', 'ore'),
    ('orenlib', 'ore'), ('omizo', 'ore'), ('gorkassa_ru', 'ore'),
    ('mybiz63', 'sam'), ('sounb63', 'sam'), ('alabinmuseum', 'sam'),
    ('parkisamara', 'sam'), ('lada.arena', 'sam'), ('utk.ssau', 'sam'),
    ('grufest', 'sam'), ('kamernaya', 'sam'), ('francaffiche', 'sam'),
    ('afishamsk1', 'msk'), ('besplatmoscow', 'msk'), ('wherefree', 'msk'),
    ('afishabestmsk', 'msk'), ('kidsmsk', 'msk'), ('club199764571', 'msk'),
    ('freemosevents', 'msk'), ('mosholidays', 'msk'), ('msk_u_events', 'msk'),
    ('afisha777', 'msk'), ('busnesgame', 'msk'), ('all_event_vk_msk', 'msk'),
    ('mskweek', 'msk'), ('vhodmsc', 'msk'), ('treningi_moscow', 'msk'),
    ('sukhodolskiypro', 'msk'), ('club25096480', 'msk'), ('biznesdni', 'msk'),
    ('businessclub56', 'msk'), ('silnoe_okruzhenie', 'msk'), ('expocentrmsk', 'msk'),
    ('mos.afisha', 'msk'), ('biletmosru', 'msk'),
    ('kkultspb', 'spb'), ('expoforum_spb', 'spb'),
]

# (имя, url, город, тир). P1 — каждый прогон, P2 — раз в 6 ч, P3 — раз в сутки.
WEB_SOURCES = [
    ('ticketland', 'https://www.ticketland.ru/afisha', 'msk', 'P1'),
    ('kassir-msk', 'https://msk.kassir.ru/', 'msk', 'P1'),
    ('bilet.mos.ru', 'https://bilet.mos.ru', 'msk', 'P1'),
    ('gorbilet', 'https://gorbilet.ru/msk/', 'msk', 'P1'),
    ('afisha7', 'https://afisha7.ru/', 'msk', 'P1'),
    ('vkevent', 'https://vkevent.ru/current', 'msk', 'P1'),
    ('kassir-spb', 'https://spb.kassir.ru/', 'spb', 'P1'),
    ('ticketland-spb', 'https://spb.ticketland.ru/', 'spb', 'P1'),
    ('bileter', 'https://www.bileter.ru/', 'spb', 'P1'),
    ('ticketburg', 'https://ticketburg.com/afisha', 'spb', 'P1'),
    ('gorbilet-spb', 'https://gorbilet.ru/spb/', 'spb', 'P1'),
    ('kassir-sam', 'https://smr.kassir.ru/', 'sam', 'P1'),
    ('ticketland-sam', 'https://smr.ticketland.ru/', 'sam', 'P1'),
    ('afishagoroda-sam', 'https://smr.afishagoroda.ru/', 'sam', 'P1'),
    ('kassir-tlt', 'https://tlt.kassir.ru/', 'sam', 'P1'),
    ('afishagoroda-tlt', 'https://tlt.afishagoroda.ru/', 'sam', 'P1'),
    ('bilettlt', 'https://bilettlt.ru/', 'sam', 'P1'),
    ('63-afisha', 'https://63.ru/afisha/', 'sam', 'P1'),
    ('kassir-ore', 'https://orenburg.kassir.ru/', 'ore', 'P1'),
    ('ticketland-ore', 'https://orenburg.ticketland.ru/', 'ore', 'P1'),
    ('okkassa', 'https://orb.okkassa.ru/', 'ore', 'P1'),
    ('kassy-ore', 'https://orenburg.kassy.ru/', 'ore', 'P1'),
    ('afishagoroda-ore', 'https://oren.afishagoroda.ru/', 'ore', 'P1'),
    ('quicktickets', 'https://quicktickets.ru/', 'ore', 'P1'),
    ('56-afisha', 'https://56.ru/', 'ore', 'P1'),

    ('expocentr', 'https://www.expocentr.ru/ru/events/', 'msk', 'P2'),
    ('vdnh', 'https://expo.vdnh.ru/events', 'msk', 'P2'),
    ('vdnh-main', 'https://vdnh.ru/', 'msk', 'P2'),
    ('katok-vdnh', 'https://katok.vdnh.ru/', 'msk', 'P2'),
    ('park-gorkogo', 'https://parkgorkogo.ru/', 'msk', 'P2'),
    ('ges-2', 'https://ges-2.org/', 'msk', 'P2'),
    ('zaryadye-hall', 'https://zaryadyehall.ru/events', 'msk', 'P2'),
    ('zaryadye-park', 'https://zaryadyepark.ru/', 'msk', 'P2'),
    ('mmdm', 'https://mmdm.ru/afisha', 'msk', 'P2'),
    ('moskino', 'https://moskino.ru/events', 'msk', 'P2'),
    ('planetarium-msk', 'https://planetarium-moscow.ru/schedule', 'msk', 'P2'),
    ('mosconcert', 'https://mosconcert.ru/', 'msk', 'P2'),
    ('bolshoi', 'https://bolshoi.ru/', 'msk', 'P2'),
    ('lenkom', 'https://lenkom.ru/', 'msk', 'P2'),
    ('theatre-of-nations', 'https://theatreofnations.ru/events', 'msk', 'P2'),
    ('mxat', 'https://mxat.ru/', 'msk', 'P2'),
    ('crocus-expo', 'https://www.crocus-expo.ru/exhibition/plan.php', 'msk', 'P2'),
    ('russia.ru', 'https://russia.ru/events', 'msk', 'P2'),
    ('mosmolodezh', 'https://mosmolodezh.ru/events', 'msk', 'P2'),
    ('zima-mos', 'https://zima.mos.ru/', 'msk', 'P2'),
    ('leto-mos', 'https://leto.mos.ru/', 'msk', 'P2'),
    ('cdp', 'https://cdp.moscow/events', 'msk', 'P2'),
    ('technograd', 'https://event.technograd.moscow/', 'msk', 'P2'),
    ('technopolis-msk', 'https://technomoscow.ru/', 'msk', 'P2'),
    ('zotov', 'https://centrezotov.ru/', 'msk', 'P2'),
    ('flacon', 'https://design-zavod.ru/afisha', 'msk', 'P2'),
    ('artplay', 'https://artplay.ru/events', 'msk', 'P2'),
    ('winzavod', 'https://winzavod.ru/', 'msk', 'P2'),
    ('supermetall', 'https://supermetall.com/', 'msk', 'P2'),
    ('mts-live', 'https://mts-live.ru/', 'msk', 'P2'),
    ('mbm', 'https://mbm.mos.ru/', 'msk', 'P2'),
    ('mariinsky', 'https://mariinsky.ru/', 'spb', 'P2'),
    ('mikhailovsky', 'https://mikhailovsky.ru/afisha/performances/', 'spb', 'P2'),
    ('alexandrinsky', 'https://alexandrinsky.ru/afisha-i-bilety/repertuar/', 'spb', 'P2'),
    ('bdt', 'https://bdt.spb.ru/afisha/', 'spb', 'P2'),
    ('bkz', 'https://bkz.ru/', 'spb', 'P2'),
    ('a2', 'https://a2.fm/', 'spb', 'P2'),
    ('aurora', 'https://aurora.fm/', 'spb', 'P2'),
    ('capella', 'https://capella-spb.ru/', 'spb', 'P2'),
    ('filspb-kids', 'https://filspb.ru/', 'spb', 'P2'),
    ('philharmonia-spb', 'https://philharmonia.spb.ru/', 'spb', 'P2'),
    ('hermitage', 'https://www.hermitagemuseum.org/', 'spb', 'P2'),
    ('rusmuseum', 'https://rusmuseum.ru/', 'spb', 'P2'),
    ('erarta', 'https://erarta.com/', 'spb', 'P2'),
    ('sevcable', 'https://sevcableport.ru/', 'spb', 'P2'),
    ('newholland', 'https://newhollandsp.ru/', 'spb', 'P2'),
    ('expoforum', 'https://www.expoforum.ru/calendar/', 'spb', 'P2'),
    ('igora-drive', 'https://drive-igora.ru/', 'spb', 'P2'),
    ('samopera', 'https://opera-samara.ru/', 'sam', 'P2'),
    ('samdrama', 'https://dramtheatre.ru/', 'sam', 'P2'),
    ('samart', 'https://samart.ru/poster', 'sam', 'P2'),
    ('samarskaya-ploshchad', 'https://theater-samara.ru/', 'sam', 'P2'),
    ('kamernaya-scena', 'https://ksc-samara.ru/', 'sam', 'P2'),
    ('teatr-gorod', 'https://teatrsamara.ru/', 'sam', 'P2'),
    ('masterskaya', 'https://smdtm.ru/', 'sam', 'P2'),
    ('sam-puppet', 'https://samarapuppet.ru/', 'sam', 'P2'),
    ('lukomor', 'https://lukmor.ru/', 'sam', 'P2'),
    ('dk-metallurg-sam', 'https://dkmsamara.ru/', 'sam', 'P2'),
    ('samara-arena', 'https://arena63.ru/', 'sam', 'P2'),
    ('alabin', 'https://www.alabin.ru/', 'sam', 'P2'),
    ('samaramodern', 'https://samaramodern.ru/', 'sam', 'P2'),
    ('samaracosmos', 'https://samaracosmos.ru/', 'sam', 'P2'),
    ('parki-samara', 'https://parki-samara.ru/', 'sam', 'P2'),
    ('expo-volga', 'https://expo-volga.ru/', 'sam', 'P2'),
    ('grusha', 'https://grushinfestival.ru/', 'sam', 'P2'),
    ('dk-tlt', 'https://dk-tlt.ru/', 'sam', 'P2'),
    ('teatr-koleso', 'https://teatr-koleso.ru/', 'sam', 'P2'),
    ('tlt-puppet', 'https://tlteatrkukol.ru/', 'sam', 'P2'),
    ('lada-arena', 'https://tlt-arena.ru/', 'sam', 'P2'),
    ('orendrama', 'https://orendrama.ru/', 'ore', 'P2'),
    ('orenmuzcom', 'https://orenmuzcom.ru/afisha', 'ore', 'P2'),
    ('oren-puppet', 'https://teatr-kukol.ru/afisha', 'ore', 'P2'),
    ('faizi', 'https://faizi.ru/', 'ore', 'P2'),
    ('gazovik', 'https://gazovik-ozon.ru/afisha', 'ore', 'P2'),
    ('dk-rossiya', 'https://orenburg.kassir.ru/doma-kultury/dk-rossiya', 'ore', 'P2'),
    ('dk-ekspress', 'https://orenburg.kassir.ru/doma-kultury/dvorets-kulturyi-ekspress', 'ore', 'P2'),
    ('orenlib', 'https://orenlib.ru/afisha', 'ore', 'P2'),
    ('omizo', 'https://omizo.ru/', 'ore', 'P2'),
    ('ogikm', 'https://ogikm.ru/', 'ore', 'P2'),
    ('grebeni', 'https://grebeni.ru/', 'ore', 'P2'),
    ('kuvandyk365', 'https://kuva365.orb.ru/', 'ore', 'P2'),

    ('libsmr', 'https://libsmr.ru/', 'sam', 'P3'),
    ('sodb', 'https://sodb.ru/', 'sam', 'P3'),
    ('samaraobs', 'https://samaraobs.ru/info/posters/', 'sam', 'P3'),
    ('samadm', 'https://samadm.ru/', 'sam', 'P3'),
    ('mybiz63', 'https://mybiz63.ru/', 'sam', 'P3'),
    ('tpp-samara', 'https://samara.tpprf.ru/', 'sam', 'P3'),
    ('orenlib-portal', 'https://portal.orenlib.ru/', 'ore', 'P3'),
    ('orenburg-gov', 'https://orenburg-gov.ru/', 'ore', 'P3'),
    ('mybiz56', 'https://xn--56-9kcqjffxnf3b.xn--p1ai/', 'ore', 'P3'),
    ('omdn', 'https://xn--d1apeb.xn--p1ai/', 'ore', 'P3'),
    ('56orb', 'https://56orb.ru/tags/kultura', 'ore', 'P3'),
    ('aif-oren', 'https://oren.aif.ru/', 'ore', 'P3'),
    ('ural56', 'https://ural56.ru/', 'ore', 'P3'),
    ('tpp-rf', 'https://tpprf.ru/', 'msk', 'P3'),
    ('tpp-spb', 'https://lo.tpprf.ru/ru/announcements/', 'spb', 'P3'),
    ('mosopora', 'https://mosopora.ru/events', 'msk', 'P3'),
    ('opora', 'https://opora.ru/news/events/', 'msk', 'P3'),
    ('deloros', 'https://deloros.ru/', 'msk', 'P3'),
    ('rspp', 'https://rspp.ru/', 'msk', 'P3'),
    ('atlanty', 'https://atlanty.ru/', 'msk', 'P3'),
    ('club500', 'https://www.club500.com/', 'msk', 'P3'),
    ('rutalks', 'https://ru-talks.ru/events/', 'msk', 'P3'),
    ('interforums', 'https://interforums.ru/', 'msk', 'P3'),
    ('expomap', 'https://expomap.ru/', 'msk', 'P3'),
    ('expocalendar', 'https://expocalendar.ru/', 'msk', 'P3'),
    ('conferos', 'https://conferos.ru/', 'msk', 'P3'),
    ('jugru', 'https://jugru.org/', 'msk', 'P3'),
    ('ontico', 'https://ontico.ru/calendar.html', 'msk', 'P3'),
    ('ontico-online', 'https://ontico.online/', 'online', 'P3'),
    ('ods', 'https://ods.ai/', 'msk', 'P3'),
    ('techweek', 'https://techweek.moscow/', 'msk', 'P3'),
    ('aij', 'https://aij.ru/', 'msk', 'P3'),
    ('productsense', 'https://productsense.io/', 'msk', 'P3'),
    ('productconf', 'https://productconf.ru/', 'msk', 'P3'),
    ('peoplesense', 'https://peoplesense.ru/', 'msk', 'P3'),
    ('ideas-forum', 'https://ideas-forum.ru/', 'msk', 'P3'),
    ('asi', 'https://asi.ru/', 'msk', 'P3'),
    ('skillbox', 'https://live.skillbox.ru/calendar/', 'online', 'P3'),
    ('otus', 'https://otus.ru/events/', 'online', 'P3'),
    ('smprskg', 'https://rskg.smpracing.ru/calendar', 'msk', 'P3'),
    ('raf-rcrs', 'https://raf-rcrs.ru/', 'msk', 'P3'),
    ('moscowraceway', 'https://moscowraceway.ru/', 'msk', 'P3'),
    ('rupor', 'https://rupor.events/', 'msk', 'P3'),
    ('arttube', 'https://arttube.ru/', 'msk', 'P3'),
]

DISABLED_SOURCES = [
    ('kudamoscow', 'https://kudamoscow.ru', 'msk', 'похож на клон KudaGo — проверить аффилиацию'),
]

SOURCE_AREA = {
    'kassir-tlt': 'Тольятти', 'afishagoroda-tlt': 'Тольятти', 'bilettlt': 'Тольятти',
    'dk-tlt': 'Тольятти', 'teatr-koleso': 'Тольятти', 'tlt-puppet': 'Тольятти',
    'lada-arena': 'Тольятти', 'grebeni': 'Оренбургская область',
    'kuvandyk365': 'Кувандык', 'ural56': 'Орск',
}
ONLINE_SOURCES = {'skillbox', 'otus', 'ontico-online'}
ONLINE_HINTS = ['онлайн', 'online', 'вебинар', 'трансляц', 'стрим', 'zoom', 'зум',
                'подключени по ссылке', 'участие онлайн', 'в прямом эфире', 'эфире']

CAT_RULES = [
    ('kids', ['детск', 'детям', 'ёлка', 'елка', 'малыш', 'kids', 'семейн', 'театр кукол', 'анимац',
              'новогоднее представление', 'дед мороз', 'снегурочк', 'снеговик', 'океанариум',
              'аквариум', 'зоопарк', 'планетари', 'цирк', 'клоун', 'праздник для детей']),
    ('business', ['форум', 'конференц', 'нетворкинг', 'бизнес', 'митап', 'питч', 'стартап',
                  'предпринимат', 'делов', 'акселерат', 'бизнес-завтрак']),
    ('edu', ['лекци', 'вебинар', 'семинар', 'тренинг', 'мастер-класс', 'воркшоп', 'интенсив',
             'открытый урок', 'курс', 'интеллектуальн', 'квиз', 'викторин', 'эрудит']),
    ('music', ['концерт', 'оркестр', 'филармон', 'джаз', 'симфон', 'хор', 'акустик', 'квартирник',
               'диджей', 'dj ', 'рок-', 'опера', 'балет', 'мюзикл']),
    ('theatre', ['спектакл', 'театр', 'балет', 'опера', 'мюзикл', 'премьера', 'камерная сцена',
                 'постановк', 'драматург']),
    ('art', ['выставк', 'музей', 'экспозиц', 'галере', 'инсталляц', 'вернисаж', 'арт-', 'картин']),
    ('fest', ['фестивал', 'ярмарк', 'маркет', 'праздник', 'день города', 'фест', 'новый год',
              'новогодн', 'рождеств', 'зимн', 'снег', 'подарк', 'гирлянд', 'каток',
              'звездопад', 'салют', 'фейерверк', 'городок', 'резиденци']),
    ('sport', ['матч', 'турнир', 'забег', 'гонк', 'хоккей', 'футбол', 'каток', 'йога', 'тренировк',
               'спидвей', 'лыж', 'сноуборд', 'соревнован', 'фигурн', 'коньк']),
    ('party', ['вечеринк', 'дискотек', 'квиз', 'стендап', 'шоу', 'караоке', 'вечер ', 'клуб',
               'stand-up', 'импровиз']),
    ('tour', ['экскурс', 'прогулк', 'гид ', 'тур по', 'путешеств', 'маршрут']),
    ('cinema', ['кинопоказ', 'кино', 'фильм', 'мультфильм', 'кинофест']),
]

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

MONTHS_RE = (
    r'(?:январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]\w*|июн\w*|'
    r'июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)'
)
MON = {'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5,
       'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12}
JUNK_PATH_RE = re.compile(
    r'(?i)/(?:login|auth|signin|signup|privacy|policy|terms|about|contacts|faq|search|cart|basket|promo|bonus|map)'
)

SESSION = requests.Session()
SESSION.headers.update(HEADERS)
_local = threading.local()
_print_lock = threading.Lock()


def log(*a):
    with _print_lock:
        print(*a)


def _sess():
    s = getattr(_local, 'sess', None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        _local.sess = s
    return s


def get(url, timeout=None):
    for attempt in range(2):
        try:
            r = _sess().get(url, timeout=timeout or HTTP_TIMEOUT)
            if r.status_code >= 500 and attempt == 0:
                time.sleep(1.2)
                continue
            if r.status_code >= 400:
                log(f'HTTP {r.status_code} {url}')
                return ''
            return r.text
        except Exception as e:
            if attempt == 0:
                time.sleep(1.0)
                continue
            log('GET error', url, str(e)[:80])
            return ''
    return ''


def _kv_url(key):
    return (f"https://api.cloudflare.com/client/v4/accounts/{KV['acc']}"
            f"/storage/kv/namespaces/{KV['ns']}/values/{key}")


def kv_read(key):
    if not all(KV.values()):
        return False, None
    try:
        r = SESSION.get(_kv_url(key), headers={'Authorization': f"Bearer {KV['tok']}"}, timeout=30)
        if r.status_code == 404:
            return True, None
        if r.status_code != 200:
            log(f'GET KV {key} HTTP {r.status_code}')
            return False, None
        return True, r.json()
    except Exception as e:
        log(f'GET KV {key} error:', str(e)[:120])
        return False, None


def kv_write(key, obj, ttl=None):
    if DRY_RUN:
        log(f'[DRY_RUN] skip write {key}')
        return True
    if not all(KV.values()):
        log('ERROR: missing CF secrets')
        return False
    url = _kv_url(key) + (f'?expiration_ttl={int(ttl)}' if ttl else '')
    for attempt in range(3):
        try:
            r = SESSION.put(url, headers={'Authorization': f"Bearer {KV['tok']}",
                                          'Content-Type': 'application/json'},
                            data=json.dumps(obj, ensure_ascii=False).encode('utf-8'), timeout=30)
            if r.status_code == 200:
                return True
            log(f'PUT KV {key} HTTP {r.status_code} {r.text[:150]}')
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            return False
        except Exception as e:
            log(f'PUT KV {key} error:', str(e)[:120])
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    return False


def alert(text, reason, hours=6):
    token = os.environ.get('BOT_TOKEN', '').strip()
    admin = os.environ.get('ADMIN_ID', '').strip()
    if not token or not admin:
        return
    ok, state = kv_read('alert_state')
    state = state if isinstance(state, dict) else {}
    now = datetime.now(timezone.utc)
    last = state.get(reason)
    if last:
        try:
            if (now - datetime.fromisoformat(last)).total_seconds() < hours * 3600:
                log('ALERT throttled:', reason)
                return
        except Exception:
            pass
    try:
        requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                      json={'chat_id': admin, 'text': text, 'parse_mode': 'HTML',
                            'disable_web_page_preview': True}, timeout=15)
        state[reason] = now.isoformat()
        kv_write('alert_state', state)
    except Exception as e:
        log('ALERT send error:', str(e)[:120])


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
            score = -3 if any(k in window for k in ('регистрац', 'заявк', 'до ')) else 0
            candidates.append((score, dt))

    if not candidates:
        return None
    today = date.today()
    max_score = max(c[0] for c in candidates)
    best = [c[1] for c in candidates if c[0] == max_score]
    future = sorted(d for d in best if d >= today - timedelta(days=1))
    chosen = future[0] if future else sorted(best)[-1]
    return chosen, chosen


def _extract_place(text):
    m = re.search(
        r'(?:·|\n)\s*(?:Театр|Музей|Выставочный комплекс|ДК|Клуб|Центр|Площадка|Дворец)[^·\n]{3,55}', text)
    if m:
        return norm(m.group(0).lstrip('·').strip())[:60]
    for w in lines(text):
        wl = w.lower()
        if any(k in wl for k in ['адрес:', 'место:', 'ул.', 'пр.', 'пр-т', 'трц ', 'тц ',
                                 'музей', 'театр', 'клуб ', 'бар ', 'ресторан', 'кафе ']):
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
        rf'(?:\s+\d{{4}})?(?:\s+(?:и|[–—-])\s+\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?)?', ' ', t)
    t = re.sub(r'(?i)верн[её]м\s+\d+\s*%', ' ', t)
    t = re.sub(r'(?i)\s+со\s+скидкой\s+\d+\s*%', ' ', t)
    # Только отдельные слова дней недели (не внутри слов)
    t = re.sub(r'(?i)\s+(?:пн|вт|ср|чт|пт|сб|вс)\b', ' ', t)
    t = re.sub(r'(?i)\s+в\s+\d{1,2}:\d{2}\b', ' ', t)
    t = re.sub(r'\b\d{1,2}\b', ' ', t)
    t = re.sub(r'(?i)\bбилеты\b.*$', ' ', t)
    t = re.sub(r'(?i)^(?:москва|санкт-петербург|оренбург|самара)\s+(?=[А-ЯЁA-Z«])', '', t)
    t = re.sub(r'(?i)^(?:спектакли|выставки|мюзиклы|концерты|кино|шоу|детям|стендап|экскурсии|фестивали)\s[·•|—-]\s*', '', t)
    t = re.sub(rf'(?i)\b\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?\s*[–—-]\s*\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?', ' ', t)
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
    return _dedupe_adjacent_phrase(norm(t))[:140]


def _bad_title(t):
    if not t or len(t) < 5:
        return True
    tl = t.lower().strip()
    if tl in UI_JUNK_TITLES:
        return True
    if any(p in tl for p in ['кешбэк', 'кэшбэк', 'бонусами', 'размеру скидки', 'пушкинская карта', 'cookie']):
        return True
    if t.startswith('#') or t.startswith('@') or t.startswith('http'):
        return True
    date_only = (rf'(?i)^(?:с\s+|до\s+)?\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?'
                 rf'(?:\s+(?:и|[–—-]|по)\s+\d{{1,2}}\s+{MONTHS_RE}(?:\s+\d{{4}})?)?$')
    if re.fullmatch(date_only, tl):
        return True
    if re.match(r'^\d{2}\.\d{2}\.\d{2,4}', t):
        return True
    if not re.search(r'[а-яёa-z]{3,}', tl):
        return True
    return bool(re.fullmatch(r'[\W\d]+', t))


def classify(title, place='', src=''):
    blob = f'{title} {place} {src}'.lower()
    for cat, keys in CAT_RULES:
        if any(k in blob for k in keys):
            return cat
    return 'other'


def looks_online(text, src=''):
    if src in ONLINE_SOURCES:
        return True
    low = (text or '').lower()
    return any(k in low for k in ONLINE_HINTS)


def extract_event_from_text(raw_text, city, url, src, strict=False, ref_date=None):
    plain = norm(untag(raw_text))
    low = plain.lower()
    if any(s in low for s in (NEWS_STOP_STRICT if strict else AFISHA_STOP_SOFT)):
        return None
    words = EVENT_WORDS_STRICT if strict else EVENT_WORDS_SOFT
    emojis = EVENT_EMOJI_STRICT if strict else EVENT_EMOJI_SOFT
    if not (any(re.search(rf'\b{re.escape(w)}', low) for w in words) or any(e in plain for e in emojis)):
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
    title = ''
    for w in lines(raw_text):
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
        'title': title, 's': start_dt.isoformat(), 'e': end_dt.isoformat(),
        't_start': t_start, 't_end': t_end,
        'city': 'online' if looks_online(plain, src) else city,
        'url': url, 'src': src, 'place': place,
        'price': price_info['price'], 'price_type': price_info['price_type'],
        'reg': price_info['reg'], 'cat': classify(title, place, src),
    }


def _scrape_links_page(base_url, city, src, raw=None):
    if raw is None:
        raw = get(base_url)
    if not raw or 'ничего не найдено' in raw.lower():
        return None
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
            'title': txt, 's': start_dt.isoformat(), 'e': end_dt.isoformat(),
            't_start': t_start, 't_end': t_end,
            'city': 'online' if looks_online(raw_txt, src) else city,
            'url': href, 'src': src, 'place': place,
            'price': price_info['price'], 'price_type': price_info['price_type'],
            'reg': price_info['reg'], 'cat': classify(txt, place, src),
        })
    return ev


def _scrape_blocks_page(base_url, city, src, raw=None, window=8):
    if raw is None:
        raw = get(base_url)
    if not raw:
        return None
    ls = lines(raw)
    if not ls:
        return []
    ev, seen, buf = [], set(), []
    for x in ls:
        buf.append(x)
        if len(buf) > window:
            buf.pop(0)
        item = extract_event_from_text('\n'.join(buf), city, base_url, src, strict=False)
        if not item:
            continue
        k = (item['title'].lower(), item['s'], item['t_start'])
        if k in seen:
            continue
        seen.add(k)
        ev.append(item)
    return ev


def src_web(name, url, city):
    raw = get(url)
    if not raw:
        return None
    ev = _scrape_links_page(url, city, name, raw=raw)
    if ev is None:
        return None
    if not ev:
        ev2 = _scrape_blocks_page(url, city, name, raw=raw)
        if ev2 is None:
            return None
        ev = ev2
    return ev


def _simple_list(base, raw, city, src, title_offset):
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
        j = i + title_offset
        title = clean_event_title(L[j], src=src) if 0 <= j < len(L) else ''
        if _bad_title(title):
            continue
        ev.append({
            'title': title, 's': start_dt.isoformat(), 'e': end_dt.isoformat(),
            't_start': '', 't_end': '',
            'city': 'online' if looks_online(title, src) else city,
            'url': base, 'src': src, 'place': '', 'price': '',
            'price_type': 'unknown', 'reg': False, 'cat': classify(title, '', src),
        })
    return ev


def src_ict2go():
    base = 'https://ict2go.ru/events/'
    raw = get(base)
    return None if not raw else _simple_list(base, raw, 'msk', 'ict2go', +1)


def src_allevents(city, slug):
    base = f'https://all-events.ru/events/calendar/city-is-{slug}/?bxajaxid=/'
    raw = get(base)
    return None if not raw else _simple_list('https://all-events.ru/events/', raw, city, 'all-events', -1)


def _post_text(b):
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)<div class="tgme_widget_message_footer', b)
    if m:
        return m.group(1)
    m = re.search(r'(?is)class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>', b)
    return m.group(1) if m else ''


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
    got_any = False
    for _ in range(TG_PAGES):
        raw = get(url)
        if not raw:
            break
        got_any = True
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
    if not got_any:
        return None
    ev = []
    for b in all_blocks:
        text = _post_text(b)
        if not text:
            continue
        ml = re.search(r'(?is)class="tgme_widget_message_date"[^>]*href="([^"]+)"', b)
        post = html.unescape(ml.group(1)) if ml else 'https://t.me/' + username
        item = extract_event_from_text(text, city, post, 'TG:' + username, strict=strict, ref_date=_post_date(b))
        if item:
            ev.append(item)
    return ev


def _fetch_vk_html(slug):
    for url in (f'https://m.vk.com/{slug}', f'https://vk.com/{slug}'):
        try:
            r = _sess().get(url, timeout=HTTP_TIMEOUT, allow_redirects=True)
            txt = r.text or ''
            low = txt.lower()
            if r.status_code >= 400 or not txt:
                continue
            if 'captcha' in low or ('вход в вконтакте' in low and 'wall_item' not in low):
                continue
            return txt, str(r.url)
        except Exception as e:
            log(f'  VK {slug}: err {str(e)[:60]}')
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


TIER_EVERY_HOURS = {'P1': 0, 'P2': 6, 'P3': 24}


def tier_enabled(tier):
    if FORCE_ALL:
        return True
    every = TIER_EVERY_HOURS.get(tier, 0)
    return True if not every else datetime.now(timezone.utc).hour % every == 0


def _finalize(e):
    src = e.get('src') or ''
    base = src.split(':')[0]
    if base in SOURCE_AREA:
        e['area'] = SOURCE_AREA[base]
    if base in ONLINE_SOURCES:
        e['city'] = 'online'
    if not e.get('cat'):
        e['cat'] = classify(e.get('title', ''), e.get('place', ''), src)
    if (e.get('s') or '') > (date.today() + timedelta(days=HORIZON_DAYS)).isoformat():
        return None
    if (e.get('e') or e.get('s') or '') < (date.today() - timedelta(days=1)).isoformat():
        return None
    return e


def collect(health):
    ev, failed_sources, ok_sources = [], set(), set()
    probe = FORCE_ALL or datetime.now(timezone.utc).hour == 0
    quarantined = {s for s, h in health.items() if h.get('q')}
    tasks = [('ict2go', src_ict2go, 'ict2go', 'P1')]

    for name, url, city, tier in WEB_SOURCES:
        tasks.append((name, lambda u=url, c=city, s=name: src_web(s, u, c), name, tier))
    for city, slugs in CITY_SLUGS.items():
        if slugs.get('allevents'):
            tasks.append((f'all-events:{city}', lambda c=city, s=slugs['allevents']: src_allevents(c, s), 'all-events', 'P1'))
        if slugs.get('gorodov'):
            tasks.append((f'gorodzovet:{city}', lambda c=city, s=slugs['gorodov']: _scrape_links_page(
                f'https://gorodzovet.ru/{s}/weekend/', c, 'gorodzovet'), 'gorodzovet', 'P1'))
        if slugs.get('afisha'):
            tasks.append((f'afisha.ru:{city}', lambda c=city, s=slugs['afisha']: _scrape_links_page(
                f'https://www.afisha.ru/{s}/events/na-vyhodnye/', c, 'afisha.ru'), 'afisha.ru', 'P1'))
        if slugs.get('timepad'):
            tasks.append((f'timepad:{city}', lambda c=city, s=slugs['timepad']: _scrape_links_page(
                f'https://afisha.timepad.ru/{s}/events', c, 'timepad'), 'timepad', 'P1'))
    for username, city in TG_AFISHA_CHANNELS:
        tasks.append((f'TG-AFISHA:{username}', lambda u=username, c=city: src_tg_channel(u, c, False), 'TG:' + username, 'P1'))
    for username, city in TG_NEWS_CHANNELS:
        tasks.append((f'TG-NEWS:{username}', lambda u=username, c=city: src_tg_channel(u, c, True), 'TG:' + username, 'P1'))
    for slug, city in VK_CHANNELS:
        tasks.append((f'VK:{slug}', lambda s=slug, c=city: src_vk_channel(s, c), 'VK:' + slug, 'P1'))

    active, skipped_tier, skipped_q = [], 0, 0
    for label, fn, src_name, tier in tasks:
        if not tier_enabled(tier):
            skipped_tier += 1
            continue
        if src_name in quarantined and not probe:
            skipped_q += 1
            continue
        active.append((label, fn, src_name))

    log(f'TASKS: {len(active)} active | tier skip {skipped_tier} | quarantine skip {skipped_q} | workers={MAX_WORKERS}')

    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fn): (label, src_name) for label, fn, src_name in active}
        for fut in as_completed(futures):
            label, src_name = futures[fut]
            try:
                res = fut.result()
            except Exception as e:
                res = None
                log(label, 'EXC', str(e)[:90])
            with lock:
                if res is None:
                    failed_sources.add(src_name)
                    log(label, '-> FAILED (keeping previous)')
                else:
                    ok_sources.add(src_name)
                    ev += res
                    log(label, '->', len(res))

    final = [f for f in (_finalize(e) for e in ev) if f]
    by_city, by_cat = {}, {}
    for e in final:
        by_city[e['city']] = by_city.get(e['city'], 0) + 1
        by_cat[e.get('cat', 'other')] = by_cat.get(e.get('cat', 'other'), 0) + 1
    log('BY_CITY:', by_city)
    log('BY_CAT:', by_cat)
    return final, ok_sources, failed_sources


def update_health(health, ok_sources, failed_sources):
    now = datetime.now(timezone.utc).isoformat()
    newly_q, restored = [], []
    for s in ok_sources:
        h = health.setdefault(s, {})
        if h.get('q'):
            restored.append(s)
        h.update({'fails': 0, 'q': False, 'last_ok': now})
        h['ok'] = int(h.get('ok', 0)) + 1
    for s in failed_sources:
        h = health.setdefault(s, {})
        h['fails'] = int(h.get('fails', 0)) + 1
        h['last_fail'] = now
        if h['fails'] >= QUARANTINE_AFTER and not h.get('q'):
            h['q'] = True
            newly_q.append(s)
    return health, newly_q, restored


def _norm_key(e):
    title = re.sub(r'[^\wа-яёa-z0-9]+', ' ', (e.get('title') or '').lower()).strip()[:60]
    key = (e.get('city') or '', e.get('s') or '', e.get('t_start') or '', title)
    if DEDUP_BY_PLACE:
        key += (re.sub(r'[^\wа-яёa-z0-9]+', ' ', (e.get('place') or '').lower()).strip()[:30],)
    return key


def _src_rank(src):
    s = (src or '').lower()
    if s == 'вручную':
        return 100
    if s.startswith('tg:') or s.startswith('vk:'):
        return 1
    if any(k in s for k in ('kassir', 'ticketland', 'okkassa', 'kassy', 'quicktickets', 'bileter',
                            'ticketburg', 'gorbilet', 'bilet.mos.ru', 'mts-live', 'bilettlt', 'afishagoroda')):
        return 3
    if any(k in s for k in ('gorodzovet', 'afisha.ru', 'all-events', 'ict2go', 'timepad', 'afisha7',
                            'vkevent', 'expomap', 'expocalendar', 'interforums', 'conferos', 'rupor', 'arttube')):
        return 2
    return 4


def _card_score(e):
    return (1000 * (e.get('src') == 'вручную') + 10 * _src_rank(e.get('src'))
            + bool(e.get('price')) + bool(e.get('place')) + bool(e.get('t_start')))


def merge_events(existing, scraped, blacklist, failed_sources):
    limit = (date.today() - timedelta(days=1)).isoformat()
    blocked = {re.sub(r'\s+', ' ', str(x).lower()).strip()[:60] for x in blacklist if x}
    kept = []
    for e in existing:
        if (e.get('e') or e.get('s') or '') < limit:
            continue
        if e.get('src') == 'вручную':
            kept.append(e)
            continue
        base = (e.get('src') or '').split(':')[0]
        if e.get('src') in failed_sources or base in failed_sources:
            kept.append(e)
    by_key = {}
    for e in kept + scraped:
        t_norm = re.sub(r'\s+', ' ', (e.get('title') or '').lower()).strip()[:60]
        if e.get('src') != 'вручную' and (t_norm in blocked or _bad_title(t_norm)):
            continue
        k = _norm_key(e)
        prev = by_key.get(k)
        if not prev or _card_score(e) > _card_score(prev):
            by_key[k] = e
    result = list(by_key.values())
    result.sort(key=lambda x: (x.get('s') or '', x.get('t_start') or '99:99', x.get('title') or ''))
    return result


def guard_reasons(existing_count, final_count, ok_count, fail_count):
    reasons = []
    total = ok_count + fail_count
    if total and fail_count / total > GUARD_MAX_FAIL:
        reasons.append(f'не ответило {fail_count} из {total} источников ({round(fail_count / total * 100)}%)')
    if existing_count >= 20 and final_count < existing_count * GUARD_MIN_RATIO:
        reasons.append(f'событий стало {final_count} против {existing_count}')
    if final_count < 10:
        reasons.append(f'собрано всего {final_count} событий')
    return reasons


def push(events, ok_sources, failed_sources, health, newly_q, restored, elapsed):
    if not all(KV.values()):
        log('ERROR: missing CF secrets')
        return
    ok_read, existing = kv_read('events')
    if not ok_read:
        log('ABORT PUSH: не удалось прочитать events из KV')
        alert('Каталог не изменён: не смог прочитать данные из KV.', 'kv_read')
        return
    existing = existing if isinstance(existing, list) else []
    ok_bl, blacklist = kv_read('blacklist')
    blacklist = blacklist if isinstance(blacklist, list) else []

    final_events = merge_events(existing, events, blacklist, failed_sources)
    reasons = guard_reasons(len(existing), len(final_events), len(ok_sources), len(failed_sources))

    ok_prev, prev_meta = kv_read('collector_meta')
    prev_meta = prev_meta if isinstance(prev_meta, dict) else {}

    if reasons and not FORCE_PUSH:
        meta = dict(prev_meta)
        meta.update({
            'guard_blocked': True, 'guard_reasons': reasons,
            'ok_count': len(ok_sources), 'failed_count': len(failed_sources),
            'failed_sources': sorted(failed_sources)[:200],
            'quarantined': sorted(s for s, h in health.items() if h.get('q'))[:200],
            'attempted_at': datetime.now(timezone.utc).isoformat(),
            'candidate_events': len(final_events), 'total_events': len(existing),
            'elapsed_sec': round(elapsed, 1),
        })
        kv_write('collector_meta', meta)
        kv_write('source_health', health)
        log('GUARD BLOCKED:', reasons)
        alert('<b>Обновление остановлено</b>\nКаталог не перезаписан.\n\n' + '\n'.join('• ' + r for r in reasons) +
              '\n\nКандидатов: ' + str(len(final_events)) + ', в каталоге: ' + str(len(existing)) +
              '\nЕсли это ожидаемо — запусти с FORCE_PUSH=1.', 'guard', hours=1)
        return

    if existing:
        if not kv_write('events_backup', existing):
            log('ABORT PUSH: не удалось записать копию')
            alert('Не смог записать копию каталога — запись отменена.', 'backup_fail', hours=1)
            return
    if not kv_write('events', final_events):
        log('ABORT PUSH: запись events не удалась')
        alert('Не смог записать каталог. Прежние данные на месте.', 'write_fail', hours=1)
        return
    kv_write('source_health', health)

    by_city, by_cat = {}, {}
    for e in final_events:
        by_city[e.get('city', 'unk')] = by_city.get(e.get('city', 'unk'), 0) + 1
        by_cat[e.get('cat', 'other')] = by_cat.get(e.get('cat', 'other'), 0) + 1
    now_iso = datetime.now(timezone.utc).isoformat()
    kv_write('collector_meta', {
        'ok_count': len(ok_sources), 'failed_count': len(failed_sources),
        'failed_sources': sorted(failed_sources)[:200],
        'quarantined': sorted(s for s, h in health.items() if h.get('q'))[:200],
        'total_events': len(final_events), 'by_city': by_city, 'by_cat': by_cat,
        'elapsed_sec': round(elapsed, 1), 'updated_at': now_iso,
        'backup_count': len(existing), 'backup_at': now_iso,
        'guard_blocked': False, 'guard_reasons': [],
    })
    log('push OK total=', len(final_events), 'backup=', len(existing), 'failed=', len(failed_sources))

    if prev_meta.get('guard_blocked'):
        alert('<b>Каталог обновлён</b>\nЗаписано ' + str(len(final_events)) + ' событий.', 'recovered', hours=1)
    if newly_q:
        alert('<b>Источники отключены</b> (не отвечали ' + str(QUARANTINE_AFTER) + ' прогонов):\n' +
              '\n'.join('• ' + s for s in newly_q[:20]) + '\n\nСписок: /health', 'quarantine')
    if restored:
        log('RESTORED:', restored)
    total = len(ok_sources) + len(failed_sources)
    if total and len(failed_sources) / total > 0.25:
        alert('<b>Четверть источников молчит</b>\n' + str(len(failed_sources)) + ' из ' + str(total) +
              '. Каталог обновлён. Подробности: /status', 'partial')

    # Запись в stats для админ-панели бота
    stats = kv_read('stats')[1]
    if not isinstance(stats, dict):
        stats = {'daily': {}, 'cities': {}, 'categories': {}, 'actions': {},
                 'ugc': {'submitted': 0, 'approved': 0, 'rejected': 0},
                 'total_users': 0, 'total_queries': 0, 'users_seen': {},
                 'collector_runs': []}
    today = date.today().isoformat()
    if today not in stats['daily']:
        stats['daily'][today] = {'users': 0, 'new': 0, 'queries': 0}
    stats['collector_runs'].append({
        'at': now_iso, 'total_events': len(final_events),
        'by_city': by_city, 'by_cat': by_cat,
        'ok': len(ok_sources), 'failed': len(failed_sources),
    })
    stats['collector_runs'] = stats['collector_runs'][-30:]
    kv_write('stats', stats)


if __name__ == '__main__':
    started = time.time()
    ok_h, health = kv_read('source_health')
    health = health if isinstance(health, dict) else {}
    ev, ok_src, fail_src = collect(health)
    health, newly_q, restored = update_health(health, ok_src, fail_src)
    elapsed = time.time() - started
    log('collected', len(ev), 'ok=', len(ok_src), 'failed=', len(fail_src),
        'quarantined=', sum(1 for h in health.values() if h.get('q')), 'elapsed=', round(elapsed, 1), 's')
    if DRY_RUN:
        log('DRY_RUN: ничего не записано. Причины для остановки:',
            guard_reasons(0, len(ev), len(ok_src), len(fail_src)))
    else:
        push(ev, ok_src, fail_src, health, newly_q, restored, elapsed)
