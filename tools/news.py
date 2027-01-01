#!/usr/bin/env python3
"""Keep the market-headlines list for the price pages.

  python3 tools/news.py REPO news_raw.json     merge items from news_extract.py into data/headlines.json

Each item is scored for what matters to Klil (LME, premiums, extrusion, billet, scrap, duties, China, Europe);
off-topic items (bauxite, alumina, cans, people moves, other industries) are dropped. Keeps the best 5 a day,
last 30 days. Headlines are public news (title + link only), so the file is not encrypted.
"""
import json, os, re, sys, datetime

PLUS3 = r'\blme\b|premium|price|backwardation|contango|extru|billet|scrap|anti.?dumping|\bdut(y|ies)\b|tariff|cbam|shfe|' \
        r'inventor|warrant|surplus|deficit|outlook|section 232|squeeze|stocks?\b'
PLUS2 = r'china|chinese|europe|\beu\b|israel|turkey|germany|italy|greece|smelter|ingot|export|import|recycl|secondary'
MINUS = r'semiconductor|smartphone|rare earth|bauxite|alumina\b|red mud|charity|toyota|coal|solar|battery|data centre|' \
        r'\bceo\b|\bcfo\b|names |appoint|\bart\b|workforce|hydrogen|warship|grid reform|profit|acquir|acquisition|' \
        r'sawing|automation|\bcans?\b|top ten|fta talks|skills'
FIX = {'lme': 'LME', 'eu': 'EU', 'us': 'US', 'uk': 'UK', 'cbam': 'CBAM', 'gcc': 'GCC', 'shfe': 'SHFE', 'al': 'AL',
       'china': 'China', 'chinas': "China's", 'india': 'India', 'indias': "India's", 'eus': "EU's", 'japan': 'Japan',
       'europe': 'Europe', 'europes': "Europe's", 'thailand': 'Thailand', 'germany': 'Germany', 'italy': 'Italy',
       'canada': 'Canada', 'australian': 'Australian', 'indonesia': 'Indonesia', 'vedanta': 'Vedanta', 'rusal': 'Rusal',
       'turkey': 'Turkey', 'africa': 'Africa', 'south': 'South', 'us': 'US', 'q1': 'Q1', 'q2': 'Q2', 'mt': 'Mt', 'kt': 'kt'}
SCMP_KEEP = r'tariff|export control|export ban|export curb|rebate|trade truce|trade war|trade deal|trade talks|rare earth|metal|alumin|steel|smelter|overcapacity|anti.?dumping|sanction|critical mineral'
GOLAN_BLOCK = r'scrap|billet|ingot|rotterdam|argus|taint'


def tidy(t):
    if t and t == t[:1].upper() + t[1:].lower() and ' ' in t:  # looks like a title built from the URL
        t = ' '.join(FIX.get(w.lower(), w) for w in t.split(' '))
        t = re.sub(r"\b([A-Z]\w+) s\b", r"\1's", t)
    return re.sub(r'\s+', ' ', t).strip()


def score(x):
    t = x['title'].lower()
    if t.startswith(('view all', 'read more')) or 'vietnam.vn' in x['url']:
        return -99
    if x['src'] == 'Google Alert' and 'alumin' not in t:
        return -99
    if x['src'] == 'SCMP':  # general China news: only trade / metals items
        return 6 if re.search(SCMP_KEEP, t) else -99
    s = 3 * len(re.findall(PLUS3, t)) + 2 * len(re.findall(PLUS2, t)) - 5 * len(re.findall(MINUS, t))
    return s + (1 if 'alumin' in t or '\bal\b' in t else 0)


def merge(repo, raw_path):
    path = os.path.join(repo, 'data', 'headlines.json')
    old = json.load(open(path, encoding='utf-8'))['rows'] if os.path.exists(path) else []
    raw = json.load(open(raw_path, encoding='utf-8'))
    byurl = {x['url']: x for x in old}
    for x in raw:
        s = score(x)
        if s >= 3 and x['url'] not in byurl:
            byurl[x['url']] = {'date': x['date'], 'src': x['src'], 'title': tidy(x['title']), 'url': x['url'], 's': s}
    cut = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    rows, seen_t = [], set()
    for day in sorted({x['date'] for x in byurl.values() if x['date'] >= cut}, reverse=True):
        best = sorted([x for x in byurl.values() if x['date'] == day], key=lambda x: -x['s'])
        k = 0
        for x in best:
            key = re.sub(r'\W+', '', x['title'].lower())[:60]
            if key in seen_t or k >= 5:
                continue
            seen_t.add(key); rows.append(x); k += 1
    json.dump({'rows': rows}, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('headlines:', len(rows), 'rows,', len({x['date'] for x in rows}), 'days, newest', rows[0]['date'] if rows else '-')


def golan_safe(rows):
    return [x for x in rows if not re.search(GOLAN_BLOCK, x['title'].lower())]


if __name__ == '__main__':
    merge(sys.argv[1], sys.argv[2])
