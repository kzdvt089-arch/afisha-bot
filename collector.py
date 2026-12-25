# -*- coding: utf-8 -*-
"""
collector.py — сбор событий: Москва, СПб, Самара, Оренбург (+области) и Онлайн.
"""

import html
import json
import os
import re
import sys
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

MSK = timezone(timedelta(hours=3))
TG_MAX_AGE_DAYS = int(os.environ.get('TG_MAX_AGE_DAYS', '90'))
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
    ('kudamoscow', 'https://kudamoscow.ru', 'msk', 'похож на клон KudaGo'),
]

SOURCE_AREA = {
    'kassir-tlt': 'Тольятти', 'afishagoroda-tlt': 'Тольятти', 'bilettlt': 'Тольятти',
    'dk-tlt': 'Тольятти', 'teatr-koleso': 'Тольятти', 'tlt-puppet': 'Тольятти',
    'lada-arena': 'Тольятти', 'grebeni': 'Оренбургская область',
    'kuvandyk365': 'Кувандык', 'ural56': 'Орск',
}
ONLINE_SOURCES = {'skillbox', 'otus', 'ontico-online'}

# Категория по первому совпадению; слова ищем с начала (те же правила, что в worker.js)
CAT_RULES = [
    ('kids', ['детск', 'детям', 'для детей', '[её]лк', '[её]лочн', 'малыш', 'kids', 'семейн', 'театр[а-яё]* кукол',
              'кукольн', 'анимац', 'новогоднее представление', 'дед[а-яё]* мороз', 'снегурочк', 'снеговик',
              'океанариум', 'аквариум', 'зоопарк', 'планетари', 'цирк(?!ул)', 'клоун']),
    ('business', ['форум', 'конференц', 'нетворкинг', 'бизнес', 'митап', 'питч', 'стартап', 'предпринимат',
                  'делов', 'акселерат']),
    ('edu', ['лекци', 'вебинар', 'семинар', 'тренинг', 'мастер[- ]класс', 'воркшоп', 'интенсив(?!н)',
             'открытый урок', 'курс(?:ы|а|ов)?(?![а-яё])', 'интеллектуальн', 'квиз', 'викторин', 'эрудит']),
    ('music', ['концерт', 'оркестр', 'филармон', 'джаз', 'симфон',
               'хор(?:а|у|ом|ы|ов(?:ой|ая|ое|ые|ого))?(?![а-яё])', 'акусти', 'квартирник', 'диджей',
               'dj(?![a-z])', 'рок-', 'опер(?:а|ы|у|е|ой|н[а-яё]*|етт[а-яё]*)(?![а-яё])', 'балет', 'мюзикл']),
    ('theatre', ['спектакл', 'театр', 'премьера', 'камерная сцена', 'постановк', 'драматург']),
    ('tour', ['экскурс', 'прогулк', 'гид(?![а-яё])', 'тур по ', 'путешеств', 'маршрут']),
    ('art', ['выставк', 'музе[йяюеи]', 'экспозиц', 'галере', 'инсталляц', 'вернисаж', 'арт-', 'картин']),
    ('fest', ['фестивал', '[а-яё]+фестивал', 'фест(?![а-яё])', 'ярмарк', 'маркет(?!инг|ол|плейс)', 'праздник',
              'день города', 'новый год', 'новогодн', 'рождеств', 'зимн', 'снег', 'подарк', 'гирлянд', 'каток',
              'звездопад', 'салют', 'фейерверк', 'городок', 'резиденци']),
    ('sport', ['матч', 'турнир', 'забег', 'гонк', 'хоккей', 'футбол', 'йога', 'тренировк', 'спидвей', 'лыж',
               'сноуборд', 'соревнован', 'фигурн', 'коньк']),
    ('party', ['вечеринк', 'дискотек', 'стендап', 'шоу', 'караоке', 'вечер(?![а-яё])', 'клуб', 'stand-up',
               'импровиз']),
    ('cinema', ['кинопоказ', 'кино', 'фильм', 'мультфильм', 'кинофест']),
]

CAT_RES = [(cat, re.compile(r'(?<![a-zа-яё0-9])(?:' + '|'.join(keys) + ')')) for cat, keys in CAT_RULES]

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
    'купить билеты', 'билеты', 'вход свободный', 'свободный вход', 'бесплатно', 'регистрация',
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

MONTHS_RE = (
    r'(?<![а-яё])(?:'
    r'(?:январ|феврал|апрел|июн|июл|сентябр|октябр|ноябр|декабр)[ьяе]'
    r'|марта|марте|март|ма[йяе]|августа|августе|август'
    r'|янв|фев|мар|апр|июн|июл|авг|сент|сен|окт|ноя|дек'
    r')(?![а-яё])'
)
MON = {
    'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5, 'мае': 5,
    'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12,
}
JUNK_PATH_RE = re.compile(
    r'(?i)/(?:login|auth|signin|signup|privacy|policy|terms|about|contacts|faq|search|cart|basket|promo|bonus|map)'
    r'(?=[/._?\-]|$)'
)

SIGNUP_WORDS = ('регистрац', 'заявк', 'билет', 'скидк', 'акци', 'приём', 'прием', 'подач', 'запис')
MAX_SPAN_DAYS = 370
_CLOCK = r'(?:[01]?\d|2[0-3]):[0-5]\d'
STREET_DATE_RE = re.compile(
    r'(?<![а-яёА-ЯЁ])(?:'
    r'(?i:ул\.|пр-т|пр-кт|пр\.|пл\.|пер\.|б-р|им\.|имени)\s*\d{1,2}(?:-?(?:го|е))?\s+'
    r'(?i:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)'
    r'|(?i:улиц[аеыу]|площад[ьи]|проспекте?|переул(?:ок|ке)|бульваре?)\s+\d{1,2}(?:-?(?:го|е))?\s+'
    r'(?:Января|Февраля|Марта|Апреля|Мая|Июня|Июля|Августа|Сентября|Октября|Ноября|Декабря)'
    r')(?![а-яё])'
)
ADDRESS_RE = re.compile(
    r'(?i)(?<![а-яё])(?:адрес:|место:|ул\.|улица |пр-т|пр-кт|пр\.|проспект |наб\.|набережн|пл\.|трц |тц |дк )[^·|\n]{2,50}'
)
PRICE_UNIT = r'(?:руб(?:лей|ля|ль)?(?![а-яё])\.?|р\.|р(?![а-яё.\-])|₽)'
WEEKDAY_RE = re.compile(
    r'(?:(?:в|во)\s+)?(?:пн|вт|ср|чт|пт|сб|вс|понедельник|вторник|среду|среда|четверг|пятницу|пятница|'
    r'субботу|суббота|воскресенье|сегодня|завтра|выходные|начало)[\s,.:;—-]*'
)
SALES_ONLINE_RE = re.compile(
    r'(?:билет\w*|купить|оплат\w*|регистрац\w*|запис\w*|касс\w*|бронирован\w*|заказ\w*)'
    r'(?:\s+(?:на\s+сайте|только|можно))?\s+(?:онлайн|online)'
    r'|(?:онлайн|online)[\s-]+(?:касс\w*|билет\w*|регистрац\w*|запис\w*|оплат\w*|заказ\w*|бронир\w*)'
)
ONLINE_RE = re.compile(
    r'(?<![а-яёa-z])(?:онлайн|online|вебинар|zoom|зуме?(?![а-яё])|стрим(?:е|а|у|ом|ы)?(?![а-яё])'
    r'|подключени\w+ по ссылке|участие онлайн|в прямом эфире)'
)

# «Дед Мороз» — персонаж, а не прогноз погоды
SANTA_RE = re.compile(r'дед\w*[\s-]+мороз\w*|морозк\w*|мороз\w* иванович\w*')
# короткие слова ищем целиком: «хор» не должен находиться в «хороший»
EXACT_WORDS = {
    'хор': r'хор(?:а|у|ы|ов|ом|е)?(?![а-яё])',
    'dj': r'dj(?![a-z])',
    'показ': r'показ(?:а|ы|ов|е)?(?![а-яё])',
}


def _word_re(words):
    return re.compile(r'(?<![а-яёa-z])(?:' + '|'.join(EXACT_WORDS.get(w, re.escape(w)) for w in words) + ')')


STOP_STRICT_RE = _word_re(NEWS_STOP_STRICT)
STOP_SOFT_RE = _word_re(AFISHA_STOP_SOFT)
WORDS_STRICT_RE = _word_re(EVENT_WORDS_STRICT)
WORDS_SOFT_RE = _word_re(EVENT_WORDS_SOFT)
# слова, по которым строка похожа на название (без «билет», «регистрация», «вход свободный»)
TITLE_HINT_RE = _word_re([w for w in EVENT_WORDS_SOFT
                          if w not in ('купить билет', 'билет', 'регистраци', 'вход свободный')])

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


def today_msk():
    """Сегодня по Москве (в CI часы в UTC)."""
    return datetime.now(MSK).date()


def decode_body(r):
    """Кодировка: из заголовка, иначе из <meta>, иначе utf-8, иначе угаданная."""
    if 'charset=' in (r.headers.get('content-type') or '').lower():
        return r.text
    data = r.content
    m = re.search(rb'(?i)<meta[^>]+charset=["\']?\s*([\w-]+)', data[:4096])
    for enc in ([m.group(1).decode('ascii')] if m else []) + ['utf-8']:
        try:
            return data.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode(r.apparent_encoding or 'utf-8', errors='replace')


def get(url, timeout=None):
    for attempt in range(2):
        try:
            r = _sess().get(url, timeout=timeout or HTTP_TIMEOUT)
            if (r.status_code >= 500 or r.status_code == 429) and attempt == 0:
                time.sleep(1.2)
                continue
            if r.status_code >= 400:
                log(f'HTTP {r.status_code} {url}')
                return ''
            return decode_body(r)
        except Exception as e:
            if attempt == 0:
                time.sleep(1.0)
                continue
            log('GET error', url, str(e)[:80])
            return ''
    return ''


def _kv_url(key):
    return (
        f"https://api.cloudflare.com/client/v4/accounts/{KV['acc']}"
        f"/storage/kv/namespaces/{KV['ns']}/values/{key}"
    )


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
            r = SESSION.put(
                url,
                headers={'Authorization': f"Bearer {KV['tok']}", 'Content-Type': 'application/json'},
                data=json.dumps(obj, ensure_ascii=False).encode('utf-8'),
                timeout=30,
            )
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
    _, state = kv_read('alert_state')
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
        r = requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={
                'chat_id': admin, 'text': text, 'parse_mode': 'HTML',
                'disable_web_page_preview': True,
            },
            timeout=15,
        )
        if not r.ok:
            log('ALERT send failed: HTTP', r.status_code)
            return
        state[reason] = now.isoformat()
        kv_write('alert_state', state)
    except Exception as e:
        log('ALERT send error:', type(e).__name__)


def norm(s):
    s = re.sub(r'[\u00a0\u2009\u202f\u200b]', ' ', s or '')
    return re.sub(r'\s+', ' ', s).strip()


def untag(h):
    h = re.sub(r'(?s)<!--.*?-->', ' ', h)
    h = re.sub(r'(?is)<(script|style|noscript|svg).*?</\1>', ' ', h)
    h = re.sub(r'(?i)<br\s*/?>', '\n', h)
    return html.unescape(re.sub(r'(?s)<[^>]+>', '\n', h))


def lines(h):
    return [norm(x) for x in untag(h).split('\n') if norm(x)]


def _mon(w):
    w = (w or '').lower()
    for k in ['янв', 'фев', 'мар', 'апр', 'мая', 'мае', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек']:
        if w.startswith(k):
            return MON[k]
    return None


def _mk(mn, d, year_hint=None, ref_date=None):
    base = ref_date or today_msk()
    yr = year_hint or base.year
    try:
        dt = date(yr, mn, d)
    except ValueError:
        return None
    # Год не указан, а дата сильно в прошлом (относительно поста или сегодня) — это следующий год.
    if not year_hint and dt < base - timedelta(days=90 if ref_date else 180):
        try:
            dt = date(yr + 1, mn, d)
        except ValueError:
            return None
    return dt


def extract_time(text):
    m = re.search(rf'(?<![\d:])({_CLOCK})(?![\d:])(?:\s*[–—-]\s*({_CLOCK})(?![\d:]))?', text or '')
    if not m:
        return '', ''
    return tuple(v.zfill(5) if v else '' for v in m.groups())


def _range(d1, m1, y1, d2, m2, y2, ref_date):
    """Период считаем от даты окончания: «1 ноября — 15 января» начинается годом раньше."""
    end = _mk(m2, d2, y2, ref_date=ref_date)
    if not end:
        return None
    try:
        start = date(y1 or end.year, m1, d1)
        if not y1 and start > end:
            start = date(end.year - 1, m1, d1)
    except ValueError:
        return None
    if not 0 <= (end - start).days <= MAX_SPAN_DAYS:
        return None
    return start, end


def _is_signup_range(text, pos):
    """«Регистрация с 1 по 10 декабря» — это не даты самого события."""
    clause = re.split(r'[.!?;\n]', text[max(0, pos - 30):pos])[-1].lower()
    return any(k in clause for k in SIGNUP_WORDS)


def extract_date_span(text, ref_date=None):
    cleaned = STREET_DATE_RE.sub(' ', text or '')
    cleaned = re.sub(r'\b\d{1,2}:\d{2}(?:\s*[–—-]\s*\d{1,2}:\d{2})?\b', ' ', cleaned)
    cleaned = re.sub(r'№\s*\d+', ' ', cleaned)

    span_re = re.compile(
        rf'(?i)(?<![\d.:])(\d{{1,2}})\s+({MONTHS_RE})\.?(?:\s+(20\d\d))?(?:\s*(?:года|г\.))?\s*'
        rf'(?:[–—-]|по(?![а-яё]))\s*(\d{{1,2}})\s+({MONTHS_RE})\.?(?:\s+(20\d\d))?'
    )
    for m in span_re.finditer(cleaned):
        if _is_signup_range(cleaned, m.start()):
            continue
        d1, m1, y1, d2, m2, y2 = m.groups()
        span = _range(int(d1), _mon(m1), int(y1 or 0), int(d2), _mon(m2), int(y2 or 0), ref_date)
        if span:
            return span

    same_mon_re = re.compile(
        rf'(?i)(?<![\d.:])(\d{{1,2}})\s*(?:[–—-]|по(?![а-яё]))\s*(\d{{1,2}})\s+({MONTHS_RE})\.?(?:\s+(20\d\d))?'
    )
    for m in same_mon_re.finditer(cleaned):
        if _is_signup_range(cleaned, m.start()):
            continue
        d1, d2, mon, yr = m.groups()
        span = _range(int(d1), _mon(mon), int(yr or 0), int(d2), _mon(mon), int(yr or 0), ref_date)
        if span:
            return span

    dotted_re = re.compile(
        r'(?<![\d.])(\d{1,2})\.(\d{2})(?:\.(20\d\d|\d\d))?\s*[–—-]\s*'
        r'(\d{1,2})\.(\d{2})(?:\.(20\d\d|\d\d))?(?!\d|\.\d)'
    )
    for m in dotted_re.finditer(cleaned):
        if _is_signup_range(cleaned, m.start()):
            continue
        d1, m1, y1, d2, m2, y2 = (int(x or 0) for x in m.groups())
        y1, y2 = (y + 2000 if 0 < y < 100 else y for y in (y1, y2))
        if 1 <= m1 <= 12 and 1 <= m2 <= 12:
            span = _range(d1, m1, y1, d2, m2, y2, ref_date)
            if span:
                return span

    candidates = []
    for mm in re.finditer(MONTHS_RE, cleaned, re.I):
        mn = _mon(mm.group(0))
        if not mn:
            continue
        window = cleaned[max(0, mm.start() - 45):mm.start()]
        dm = re.search(r'(?<![\d.:])(\d{1,2})(?:-?(?:го|е))?\s*$', window, re.I)
        if not dm or not 1 <= int(dm.group(1)) <= 31:
            continue
        ym = re.match(r'\.?\s*(20\d\d)(?!\d)', cleaned[mm.end():])
        dt = _mk(mn, int(dm.group(1)), int(ym.group(1)) if ym else None, ref_date=ref_date)
        if not dt:
            continue
        wlow = window.lower()
        before = window[:dm.start(1)].lower()
        until = bool(re.search(r'(?<![а-яё])до\s*$', before))
        if until and any(k in wlow for k in SIGNUP_WORDS):
            continue  # «регистрация до 5 декабря» — срок записи, а не событие
        score = 0
        if any(k in wlow for k in ('состоится', 'пройдет', 'пройдёт', 'начало', 'концерт', 'фестиваль', 'выставка', 'спектакль')):
            score += 3
        if any(k in wlow for k in SIGNUP_WORDS):
            score -= 1
        if until:
            score -= 2
        candidates.append((score, dt))

    for dm in re.finditer(r'(?<![\d.])(\d{1,2})\.(\d{1,2})(?:\.(20\d\d|\d\d))?(?!\d|\.\d)', cleaned):
        # без года требуем две цифры месяца: «1.5 часа» — не дата
        if not dm.group(3) and len(dm.group(2)) != 2:
            continue
        d, mn = int(dm.group(1)), int(dm.group(2))
        yr = int(dm.group(3) or 0)
        if 0 < yr < 100:
            yr += 2000
        if not (1 <= d <= 31 and 1 <= mn <= 12):
            continue
        dt = _mk(mn, d, yr, ref_date=ref_date)
        if not dt:
            continue
        window = cleaned[max(0, dm.start() - 40):dm.start()].lower()
        until = bool(re.search(r'(?<![а-яё])до\s*$', window))
        if until and any(k in window for k in SIGNUP_WORDS):
            continue
        score = -3 if until or any(k in window for k in ('регистрац', 'заявк')) else 0
        candidates.append((score, dt))

    if not candidates:
        return None
    today = today_msk()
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
    ls = lines(text)
    if len(ls) > 1:  # первая строка — обычно название, а не место
        for w in ls[1:]:
            wl = w.lower()
            if len(w) <= 90 and any(k in wl for k in [
                'адрес:', 'место:', 'ул.', 'пр.', 'пр-т', 'трц ', 'тц ',
                'музей', 'театр', 'клуб ', 'бар ', 'ресторан', 'кафе ',
            ]):
                return w[:60]
    m = ADDRESS_RE.search(norm(text if len(ls) > 1 else ' '.join(ls)))
    return norm(m.group(0))[:60] if m else ''


# «вход бесплатный», «участие свободное», «бесплатное посещение» — тоже бесплатно.
# «Бесплатная парковка» сюда не попадает: нужно слово про вход или участие.
FREE_RE = re.compile(
    r'бесплатно|(?:вход|участие|посещение)\s*(?:[—–-]\s*)?(?:свободн|бесплатн)'
    r'|(?:свободн|бесплатн)[а-яё]+\s+(?:вход|участие|посещение)')


def _extract_price(text):
    tl = (text or '').lower()
    m = re.search(rf'(?:от\s*)?(?<![\d.,])(?:\d{{1,3}}(?: \d{{3}})+|\d{{2,6}})\s*{PRICE_UNIT}', tl)
    has_free = bool(FREE_RE.search(tl))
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


def _drop_date(m):
    """Даты из названия убираем, но праздники («8 Марта», «9 Мая») оставляем."""
    return m.group(0) if re.search(r'(?<!\d)(?:8 Марта|9 Мая|1 Мая|23 Февраля)', m.group(0)) else ' '


def clean_event_title(raw_title, place='', src=''):
    t = norm(raw_title)
    if not t:
        return ''
    # маркеры списка, номера «1. », возраст «6+», дата и время в начале строки
    t = re.sub(
        r'^(?:[\s+•·|–—\-#*)]+|\d{1,2}[.)]\s+|\d{1,2}\+\s*|\d{1,2}\.\d{2}(?:\.\d{2,4})?(?![\d.])[\s,]*)+',
        '', t).strip()
    t = re.sub(rf'(?i)(?:от\s*)?(?<![\d.,])(?:\d{{1,3}}(?: \d{{3}})+|\d{{1,6}})\s*{PRICE_UNIT}', ' ', t)
    t = re.sub(r'(?i)\b(?:со\s+)?скидк\w*\s+до(?:\s+\d+\s*%?)?', ' ', t)
    t = re.sub(r'(?i)верн[её]м\s+\d+\s*%?', ' ', t)
    t = re.sub(r'(?i)\s+со\s+скидкой\s+\d+\s*%?', ' ', t)
    t = re.sub(r'(?i)\b\d+\s*%', ' ', t)
    t = re.sub(r'(?i)\(\s*(?:пн|вт|ср|чт|пт|сб|вс)\.?\s*\)', ' ', t)
    t = re.sub(r'(?i)\s+(?:пн|вт|ср|чт|пт|сб|вс)\b', ' ', t)
    t = re.sub(r'(?i)\b(?:в\s+)?\d{1,2}:\d{2}(?:\s*[–—-]\s*\d{1,2}:\d{2})?\b', ' ', t)
    # периоды, затем одиночные даты
    pre = r'(?<![\d.:])(?:(?<![а-яё])(?:с|до|по)\s+)?'
    year = r'(?:\s+20\d\d(?:\s*(?:года|г\.))?)?'
    t = re.sub(
        rf'(?i){pre}\d{{1,2}}(?:\s+{MONTHS_RE}\.?{year})?\s*(?:[–—-]|по(?![а-яё])|и(?![а-яё]))\s*'
        rf'\d{{1,2}}\s+{MONTHS_RE}\.?{year}', ' ', t)
    t = re.sub(rf'(?i){pre}\d{{1,2}}\s+{MONTHS_RE}\.?{year}', _drop_date, t)
    t = re.sub(r'(?<![\d.])\d{1,2}\.\d{2}\.(?:20)?\d\d(?!\d)(?:\s*[–—-]\s*\d{1,2}\.\d{2}\.(?:20)?\d\d)?', ' ', t)
    t = norm(t)
    # «Билеты на концерт Басты» → «Концерт Басты»; хвост «… билеты» отрезаем
    m = re.match(r'(?i)^(?:купить\s+)?билеты?\s+на\s+(.+)$', t)
    if m:
        t = m.group(1)[:1].upper() + m.group(1)[1:]
    t = re.sub(r'(?i)(?<=\S)\s+(?:купить\s+)?билет(?:ы|ов)?(?![а-яё]).*$', ' ', t).strip()
    t = re.sub(r'^(?i:москва|санкт-петербург|оренбург|самара)\s+(?=[А-ЯЁA-Z«])', '', t)
    t = re.sub(r'(?i)^(?:спектакли|выставки|мюзиклы|концерты|кино|шоу|детям|стендап|экскурсии|фестивали)\s[·•|—-]\s*', '', t)
    t = re.sub(rf'(?i)(?<!\d)\s+{MONTHS_RE}\s*$', '', t)
    t = re.sub(r'(?i)(?:^|[\s,;:])от\s*\d[\d ]{0,6}\s*$', ' ', t)
    t = re.sub(r'[,:]\s*(?=[,;:]|$)', ' ', t)
    if src == 'gorbilet':
        quotes = re.findall(r'«([^»]{4,90})»', t)
        if quotes:
            t = '«' + quotes[-1] + '»'
    if '·' in t:
        parts = [norm(x) for x in t.split('·') if norm(x)]
        if parts:
            t = parts[0]
    if place and t.endswith(place) and len(t) > len(place):
        t = t[:-len(place)].strip(' ·—-')
    t = re.sub(r'\s*\([^)]*$', '', t)
    t = re.sub(r'\s+со\s+скидкой\s+до\s*$', '', t, flags=re.I)
    edges = r'^[\s·•|—–,:;\-₽%]+|[\s·•|—–,:;\-₽%]+$'
    t = re.sub(edges, '', norm(t))
    t = re.sub(r'(?:\s+(?:в|на|с|со|до|от|к|по|и|за|из|у))+$', '', t)  # повисшие предлоги
    t = re.sub(edges, '', t)
    return _dedupe_adjacent_phrase(norm(t))[:140]


def _bad_title(t):
    if not t or len(t) < 4:
        return True
    tl = t.lower().strip()
    if tl in UI_JUNK_TITLES:
        return True
    if any(p in tl for p in ['кешбэк', 'кэшбэк', 'бонусами', 'размеру скидки', 'пушкинская карта', 'cookie']):
        return True
    if t.startswith('#') or t.startswith('@') or t.startswith('http'):
        return True
    if WEEKDAY_RE.fullmatch(tl):
        return True
    # Голые даты/месяцы/время (включая "19. Декабря", "Января 2027, 11:00", "Декабрь 2026")
    if re.fullmatch(
        rf'(?i)(?:\d{{1,2}}\.\s*)?{MONTHS_RE}(?:\s+\d{{2,4}})?(?:\s*,?\s*\d{{1,2}}:\d{{2}})?[\s,.:;—-]*(?:от\s*\d[\d\s]*)?',
        tl,
    ):
        return True
    if re.match(rf'(?i)^(?:\d{{1,2}}\.\s*)?{MONTHS_RE}\s*[,:]', tl):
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
    blob = f'{title} {place} {src}'.lower()
    for cat, rx in CAT_RES:
        if rx.search(blob):
            return cat
    return 'other'


def looks_online(text, src=''):
    if src in ONLINE_SOURCES:
        return True
    # «Билеты онлайн», «онлайн-касса» — способ покупки, а не формат события
    low = SALES_ONLINE_RE.sub(' ', (text or '').lower())
    return bool(ONLINE_RE.search(low))


def extract_event_from_text(raw_text, city, url, src, strict=False, ref_date=None):
    plain = norm(untag(raw_text))
    low = plain.lower()
    if (STOP_STRICT_RE if strict else STOP_SOFT_RE).search(SANTA_RE.sub(' ', low)):
        return None
    if not (WORDS_STRICT_RE if strict else WORDS_SOFT_RE).search(low):
        return None
    span = extract_date_span(plain, ref_date=ref_date)
    if not span:
        return None
    start_dt, end_dt = span
    if end_dt < today_msk() - timedelta(days=1):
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
    if not raw:
        return None
    ev, seen = [], set()
    base_host = urlparse(base_url).netloc.lower()
    for m in re.finditer(r'(?is)<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', raw):
        try:
            href = urljoin(base_url, html.unescape(m.group(1)))
            parsed = urlparse(href)
        except ValueError:
            continue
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
        if end_dt < today_msk() - timedelta(days=1):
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


def _scrape_blocks_page(base_url, city, src, raw=None):
    """Страницы без ссылок-карточек: отталкиваемся от строк с датой и ищем название рядом."""
    if raw is None:
        raw = get(base_url)
    if not raw:
        return None
    ls = lines(raw)
    dated = [i for i, x in enumerate(ls) if len(x) <= 200 and extract_date_span(x)]
    dated_set = set(dated)

    def has_words(j):
        return 0 <= j < len(ls) and bool(TITLE_HINT_RE.search(ls[j].lower()))

    # где на странице название — перед датой или после неё
    step = 1 if sum(has_words(i + 1) for i in dated) > sum(has_words(i - 1) for i in dated) else -1
    ev, seen = [], set()
    for i in dated:
        own = clean_event_title(ls[i], src=src)
        title, used = (own, i) if (not _bad_title(own) and has_words(i)) else ('', i)
        for n in (1, 2, 3):
            j = i + step * n
            if title or not 0 <= j < len(ls) or j in dated_set:
                break
            cand = clean_event_title(ls[j], src=src)
            if not _bad_title(cand):
                title, used = cand, j
        if not title and not _bad_title(own):
            title = own
        if not title:
            continue
        tail = []
        for j in range(max(i, used) + 1, min(len(ls), max(i, used) + 3)):
            if j in dated_set:
                break
            tail.append(ls[j])
        block = [title, ls[i]] + tail
        item = extract_event_from_text('\n'.join(block), city, base_url, src, strict=False)
        if not item:
            continue
        k = (item['title'].lower(), item['s'], item['t_start'])
        if k not in seen:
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
        if end_dt < today_msk() - timedelta(days=1):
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
    oldest_useful = today_msk() - timedelta(days=TG_MAX_AGE_DAYS)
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
        dates = [d for d in (_post_date(b) for b in blocks) if d]
        if dates and max(dates) < oldest_useful:
            break  # дальше только совсем старые посты
        url = f'https://t.me/s/{username}?before={min(ids)}'
    if not got_any:
        return None
    ev = []
    for b in all_blocks:
        # теги оформления внутри строки не должны разрывать название
        text = re.sub(r'(?i)</?(?:b|i|em|strong|u|s|a|code|tg-emoji)(?:\s[^>]*)?>', '', _post_text(b))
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
            txt = decode_body(r) or ''
            low = txt.lower()
            if r.status_code >= 400 or not txt:
                continue
            has_wall = 'wall_item' in low or 'wi_body' in low or 'pi_text' in low
            if not has_wall and ('captcha' in low or 'вход в вконтакте' in low):
                continue
            return txt, str(r.url)
        except Exception as e:
            log(f'  VK {slug}: err {str(e)[:60]}')
    return '', f'https://vk.com/{slug}'


def src_vk_channel(slug, city):
    raw, final_url = _fetch_vk_html(slug)
    if not raw:
        return None
    parts = re.split(r'(?i)<div[^>]+class="[^"]*(?:wall_item|wi_body|pi_text)[^"]*"', raw)[1:]
    blocks = [p.split('>', 1)[-1] for p in parts]  # убираем остаток открывающего тега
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


def _parse_iso(value):
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def tier_due(tier, h, now):
    """Пора ли опрашивать: по времени с прошлого прогона, а не по часу суток."""
    every = TIER_EVERY_HOURS.get(tier, 0)
    if FORCE_ALL or not every:
        return True
    last = _parse_iso(h.get('run_at'))
    return last is None or now - last >= timedelta(hours=every, minutes=-40)


def quarantine_retry(h, now):
    last = _parse_iso(h.get('last_fail'))
    return FORCE_ALL or last is None or now - last >= timedelta(hours=23)


def _finalize(e):
    src = e.get('src') or ''
    base = src.split(':')[0]
    if base in SOURCE_AREA:
        e['area'] = SOURCE_AREA[base]
    if base in ONLINE_SOURCES:
        e['city'] = 'online'
    if not e.get('cat'):
        e['cat'] = classify(e.get('title', ''), e.get('place', ''), src)
    if (e.get('s') or '') > (today_msk() + timedelta(days=HORIZON_DAYS)).isoformat():
        return None
    if (e.get('e') or e.get('s') or '') < (today_msk() - timedelta(days=1)).isoformat():
        return None
    return e


def collect(health):
    tasks = [('ict2go', src_ict2go, 'P1')]
    for name, url, city, tier in WEB_SOURCES:
        tasks.append((name, lambda u=url, c=city, s=name: src_web(s, u, c), tier))
    for city, slugs in CITY_SLUGS.items():
        if slugs.get('allevents'):
            tasks.append((f'all-events:{city}', lambda c=city, s=slugs['allevents']: src_allevents(c, s), 'P1'))
        if slugs.get('gorodov'):
            tasks.append((f'gorodzovet:{city}', lambda c=city, s=slugs['gorodov']: _scrape_links_page(
                f'https://gorodzovet.ru/{s}/weekend/', c, 'gorodzovet'), 'P1'))
        if slugs.get('afisha'):
            tasks.append((f'afisha.ru:{city}', lambda c=city, s=slugs['afisha']: _scrape_links_page(
                f'https://www.afisha.ru/{s}/events/na-vyhodnye/', c, 'afisha.ru'), 'P1'))
        if slugs.get('timepad'):
            tasks.append((f'timepad:{city}', lambda c=city, s=slugs['timepad']: _scrape_links_page(
                f'https://afisha.timepad.ru/{s}/events', c, 'timepad'), 'P1'))
    for username, city in TG_AFISHA_CHANNELS:
        tasks.append((f'TG:{username}', lambda u=username, c=city: src_tg_channel(u, c, False), 'P1'))
    for username, city in TG_NEWS_CHANNELS:
        tasks.append((f'TG:{username}', lambda u=username, c=city: src_tg_channel(u, c, True), 'P1'))
    for slug, city in VK_CHANNELS:
        tasks.append((f'VK:{slug}', lambda s=slug, c=city: src_vk_channel(s, c), 'P1'))

    known = {key for key, _, _ in tasks}
    now = datetime.now(timezone.utc)
    active, skipped_tier, skipped_q = [], 0, 0
    for key, fn, tier in tasks:
        h = health.get(key) or {}
        if h.get('q'):
            if not quarantine_retry(h, now):
                skipped_q += 1
                continue
        elif not tier_due(tier, h, now):
            skipped_tier += 1
            continue
        active.append((key, fn))

    log(f'TASKS: {len(active)} active | tier skip {skipped_tier} | quarantine skip {skipped_q} | workers={MAX_WORKERS}')

    ev, ok_keys, failed_keys, empty_keys = [], set(), set(), set()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fn): key for key, fn in active}
        for fut in as_completed(futures):
            key = futures[fut]
            try:
                res = fut.result()
            except Exception as e:
                res = None
                log(key, 'EXC', str(e)[:90])
            if res is None:
                failed_keys.add(key)
                log(key, '-> FAILED (keeping previous)')
            elif not res:
                empty_keys.add(key)
                log(key, '-> EMPTY (keeping previous)')
            else:
                ok_keys.add(key)
                for e in res:
                    e['sk'] = key  # по этому ключу замещаем старые записи источника
                ev += res
                log(key, '->', len(res))

    final = [f for f in (_finalize(e) for e in ev) if f]
    by_city, by_cat = {}, {}
    for e in final:
        by_city[e['city']] = by_city.get(e['city'], 0) + 1
        by_cat[e.get('cat', 'other')] = by_cat.get(e.get('cat', 'other'), 0) + 1
    log('BY_CITY:', by_city)
    log('BY_CAT:', by_cat)
    return final, ok_keys, failed_keys, empty_keys, known


def update_health(health, ok_keys, failed_keys, empty_keys=(), known=None):
    now = datetime.now(timezone.utc).isoformat()
    if known is not None:
        health = {k: v for k, v in health.items() if k in known}
    newly_q, restored = [], []
    for s in set(ok_keys) | set(empty_keys):
        h = health.setdefault(s, {})
        if h.get('q'):
            restored.append(s)
        h.update({'fails': 0, 'q': False, 'tried': now})
        if s in ok_keys:
            h['last_ok'] = now
            h['ok'] = int(h.get('ok', 0)) + 1
    for s in failed_keys:
        h = health.setdefault(s, {})
        h['fails'] = int(h.get('fails', 0)) + 1
        h['last_fail'] = now
        h['tried'] = now
        if h['fails'] >= QUARANTINE_AFTER and not h.get('q'):
            h['q'] = True
            newly_q.append(s)
    return health, newly_q, restored


def _plain(value):
    return re.sub(r'[^\wа-яёa-z0-9]+', ' ', str(value or '').lower().replace('ё', 'е')).strip()


def _norm_key(e):
    key = (e.get('city') or '', e.get('s') or '', e.get('t_start') or '', _plain(e.get('title'))[:60])
    if DEDUP_BY_PLACE:
        key += (_plain(e.get('place'))[:30],)
    return key


def _src_rank(src):
    s = (src or '').lower()
    if s == 'вручную':
        return 100
    if s.startswith('tg:') or s.startswith('vk:'):
        return 1
    if any(k in s for k in (
        'kassir', 'ticketland', 'okkassa', 'kassy', 'quicktickets', 'bileter',
        'ticketburg', 'gorbilet', 'bilet.mos.ru', 'mts-live', 'bilettlt', 'afishagoroda',
    )):
        return 3
    if any(k in s for k in (
        'gorodzovet', 'afisha.ru', 'all-events', 'ict2go', 'timepad', 'afisha7',
        'vkevent', 'expomap', 'expocalendar', 'interforums', 'conferos', 'rupor', 'arttube',
    )):
        return 2
    return 4


def _card_score(e):
    return (
        1000 * (e.get('src') == 'вручную') + 10 * _src_rank(e.get('src'))
        + bool(e.get('price')) + bool(e.get('place')) + bool(e.get('t_start'))
    )


def _legacy_key(e):
    """Ключ источника для записей, сохранённых до появления поля sk."""
    src = e.get('src') or ''
    if src in ('gorodzovet', 'afisha.ru', 'timepad', 'all-events'):
        return f"{src}:{e.get('city')}"
    return src


def merge_events(existing, scraped, blacklist, ok_keys, known_keys):
    """Старые записи сохраняем, пока их источник не отдал свежий список."""
    limit = (today_msk() - timedelta(days=1)).isoformat()

    def short(value):
        return re.sub(r'\s+', ' ', str(value).lower().replace('ё', 'е')).strip()[:60]

    blocked = {short(x) for x in blacklist if x}
    kept = []
    for e in existing:
        if not isinstance(e, dict) or (e.get('e') or e.get('s') or '') < limit:
            continue
        if e.get('src') == 'вручную':
            kept.append(e)
            continue
        key = e.get('sk') or _legacy_key(e)
        if key in ok_keys or key not in known_keys:
            continue
        kept.append(dict(e, cat=classify(e.get('title', ''), e.get('place', ''), e.get('src', ''))))
    by_key = {}
    for e in kept + scraped:
        if e.get('src') != 'вручную' and (short(e.get('title') or '') in blocked or _bad_title(e.get('title') or '')):
            continue
        if re.fullmatch(r'\d:\d\d', e.get('t_start') or ''):
            e = dict(e, t_start='0' + e['t_start'])
        k = _norm_key(e)
        prev = by_key.get(k)
        if not prev or _card_score(e) > _card_score(prev):
            by_key[k] = e
    # то же событие без времени — дубль записи со временем
    timed = {k[:2] + k[3:] for k in by_key if k[2]}
    result = [e for k, e in by_key.items() if k[2] or e.get('src') == 'вручную' or k[:2] + k[3:] not in timed]
    result.sort(key=lambda x: (x.get('s') or '', x.get('t_start') or '99:99', x.get('title') or ''))
    return result


def guard_reasons(existing_count, final_count, ok_count, fail_count, empty_count=0):
    reasons = []
    total = ok_count + fail_count + empty_count
    if total and fail_count / total > GUARD_MAX_FAIL:
        reasons.append(f'не ответило {fail_count} из {total} источников ({round(fail_count / total * 100)}%)')
    if existing_count >= 20 and final_count < existing_count * GUARD_MIN_RATIO:
        reasons.append(f'событий стало {final_count} против {existing_count}')
    if final_count < 10:
        reasons.append(f'собрано всего {final_count} событий')
    return reasons


def push(events, ok_keys, failed_keys, health, newly_q, restored, elapsed,
         empty_keys=(), known_keys=(), health_ok=True):
    """True — каталог записан."""
    if not all(KV.values()):
        log('ERROR: missing CF secrets')
        return False
    ok_read, existing = kv_read('events')
    if not ok_read:
        log('ABORT PUSH: не удалось прочитать events из KV')
        alert('Каталог не изменён: не смог прочитать данные из KV.', 'kv_read')
        return False
    existing = existing if isinstance(existing, list) else []
    ok_bl, blacklist = kv_read('blacklist')
    if not ok_bl:
        log('ABORT PUSH: не удалось прочитать blacklist')
        alert('Каталог не изменён: не смог прочитать чёрный список.', 'kv_read')
        return False
    blacklist = blacklist if isinstance(blacklist, list) else []

    final_events = merge_events(existing, events, blacklist, ok_keys, known_keys)
    limit = (today_msk() - timedelta(days=1)).isoformat()
    alive = sum(1 for e in existing if isinstance(e, dict) and (e.get('e') or e.get('s') or '') >= limit)
    reasons = guard_reasons(alive, len(final_events), len(ok_keys), len(failed_keys), len(empty_keys))

    _, prev_meta = kv_read('collector_meta')
    prev_meta = prev_meta if isinstance(prev_meta, dict) else {}
    quarantined = sorted(s for s, h in health.items() if h.get('q'))[:200]

    if reasons and not FORCE_PUSH:
        for h in health.values():
            h.pop('tried', None)  # результаты не записаны — источники не считаем опрошенными
        meta = dict(prev_meta)
        meta.update({
            'guard_blocked': True, 'guard_reasons': reasons,
            'ok_count': len(ok_keys), 'failed_count': len(failed_keys), 'empty_count': len(empty_keys),
            'failed_sources': sorted(failed_keys)[:200], 'quarantined': quarantined,
            'attempted_at': datetime.now(timezone.utc).isoformat(),
            'candidate_events': len(final_events), 'total_events': len(existing),
            'elapsed_sec': round(elapsed, 1),
        })
        kv_write('collector_meta', meta)
        if health_ok:
            kv_write('source_health', health)
        log('GUARD BLOCKED:', reasons)
        alert(
            '<b>Обновление остановлено</b>\nКаталог не перезаписан.\n\n'
            + '\n'.join('• ' + r for r in reasons)
            + '\n\nКандидатов: ' + str(len(final_events)) + ', в каталоге: ' + str(len(existing))
            + '\nЕсли это ожидаемо — запусти с FORCE_PUSH=1.',
            'guard',
            hours=1,
        )
        return False

    if existing:
        if not kv_write('events_backup', existing):
            log('ABORT PUSH: не удалось записать копию')
            alert('Не смог записать копию каталога — запись отменена.', 'backup_fail', hours=1)
            return False
    if not kv_write('events', final_events):
        log('ABORT PUSH: запись events не удалась')
        alert('Не смог записать каталог. Прежние данные на месте.', 'write_fail', hours=1)
        return False
    for h in health.values():
        if 'tried' in h:
            h['run_at'] = h.pop('tried')
    if health_ok:
        kv_write('source_health', health)

    by_city, by_cat = {}, {}
    for e in final_events:
        by_city[e.get('city', 'unk')] = by_city.get(e.get('city', 'unk'), 0) + 1
        by_cat[e.get('cat', 'other')] = by_cat.get(e.get('cat', 'other'), 0) + 1
    now_iso = datetime.now(timezone.utc).isoformat()
    kv_write('collector_meta', {
        'ok_count': len(ok_keys), 'failed_count': len(failed_keys), 'empty_count': len(empty_keys),
        'failed_sources': sorted(failed_keys)[:200], 'quarantined': quarantined,
        'total_events': len(final_events), 'by_city': by_city, 'by_cat': by_cat,
        'elapsed_sec': round(elapsed, 1), 'updated_at': now_iso,
        'backup_count': len(existing), 'backup_at': now_iso,
        'guard_blocked': False, 'guard_reasons': [],
    })
    log('push OK total=', len(final_events), 'backup=', len(existing), 'failed=', len(failed_keys))

    if prev_meta.get('guard_blocked'):
        alert('<b>Каталог обновлён</b>\nЗаписано ' + str(len(final_events)) + ' событий.', 'recovered', hours=1)
    if newly_q:
        alert(
            '<b>Источники отключены</b> (не отвечали ' + str(QUARANTINE_AFTER) + ' прогонов):\n'
            + '\n'.join('• ' + s for s in newly_q[:20]) + '\n\nСписок: /health',
            'quarantine',
        )
    if restored:
        log('RESTORED:', restored)
    total = len(ok_keys) + len(failed_keys) + len(empty_keys)
    if total and len(failed_keys) / total > 0.25:
        alert(
            '<b>Четверть источников молчит</b>\n' + str(len(failed_keys)) + ' из ' + str(total)
            + '. Каталог обновлён. Подробности: /health',
            'partial',
        )

    # журнал прогонов — отдельным ключом: 'stats' пишет только Worker
    ok_runs, runs = kv_read('collector_runs')
    if ok_runs:
        runs = runs if isinstance(runs, list) else []
        runs.append({
            'at': now_iso, 'total_events': len(final_events), 'by_city': by_city, 'by_cat': by_cat,
            'ok': len(ok_keys), 'failed': len(failed_keys), 'empty': len(empty_keys),
        })
        kv_write('collector_runs', runs[-30:])
    return True


if __name__ == '__main__':
    started = time.time()
    health_ok, health = kv_read('source_health')
    health = health if isinstance(health, dict) else {}
    ev, ok_keys, failed_keys, empty_keys, known_keys = collect(health)
    health, newly_q, restored = update_health(health, ok_keys, failed_keys, empty_keys, known_keys)
    elapsed = time.time() - started
    log(
        'collected', len(ev), 'ok=', len(ok_keys), 'empty=', len(empty_keys), 'failed=', len(failed_keys),
        'quarantined=', sum(1 for h in health.values() if h.get('q')), 'elapsed=', round(elapsed, 1), 's',
    )
    if DRY_RUN:
        log(
            'DRY_RUN: ничего не записано. Причины для остановки:',
            guard_reasons(0, len(ev), len(ok_keys), len(failed_keys), len(empty_keys)),
        )
    elif not push(ev, ok_keys, failed_keys, health, newly_q, restored, elapsed,
                  empty_keys, known_keys, health_ok):
        sys.exit(1)
