#!/usr/bin/env python3
"""Build Roy's aluminium price pages from the data in this repo.

  build.py build REPO_DIR PASSWORD [CLAUDE_OUT_HTML]
      writes REPO_DIR/golan/index.html  (open page, no Argus data)
             REPO_DIR/klil/index.html   (all data, AES-GCM encrypted with PASSWORD)
             CLAUDE_OUT_HTML            (optional, all data unencrypted - for Roy's private Claude artifact;
                                         NEVER write it inside the repo)
  build.py get-premiums REPO_DIR PASSWORD OUT_JSON    decrypt data/premiums_weekly.enc.json to a plain file
  build.py set-premiums REPO_DIR PASSWORD IN_JSON     encrypt a plain premiums file into data/premiums_weekly.enc.json

Public data files in data/: aluminium_prices_daily.json, changjiang_daily.json, usdils_daily.json ({"rows": [...]})
Argus premiums are licensed to Klil for internal use only, so they are stored only encrypted.
"""
import json, os, re, sys, base64, datetime, zoneinfo
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ITER = 250000
b64e = lambda b: base64.b64encode(b).decode()

def key(pw, salt, it=ITER):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())

def encrypt(obj, pw):
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(key(pw, salt)).encrypt(iv, json.dumps(obj, separators=(',', ':')).encode(), None)
    return {'salt': b64e(salt), 'iv': b64e(iv), 'ct': b64e(ct), 'iter': ITER}

def decrypt(enc, pw):
    d = lambda s: base64.b64decode(s)
    return json.loads(AESGCM(key(pw, d(enc['salt']), enc['iter'])).decrypt(d(enc['iv']), d(enc['ct']), None))

def rows(repo, name):
    return json.load(open(os.path.join(repo, 'data', name), encoding='utf-8'))['rows']

def js(o):  # safe inside <script>
    return json.dumps(o, separators=(',', ':')).replace('</', '<\\/')

def strip(s, internal):
    """Klil pages keep the internal (Argus) parts; the Golan page has them removed from the source entirely."""
    if internal:
        return s.replace('<!--INT-->', '').replace('<!--/INT-->', '').replace('/*INT*/', '').replace('/*/INT*/', '')
    s = re.sub(r'<!--INT-->.*?<!--/INT-->', '', s, flags=re.S)
    return re.sub(r'/\*INT\*/.*?/\*/INT\*/', '', s, flags=re.S)

def page(tpl, title, short, data, enc, internal=True):
    tpl = strip(tpl, internal)
    s = tpl.replace('__TITLE__', title).replace('__SHORT__', short).replace('__H1__', 'Aluminium prices')
    return s.replace('/*DATA*/null', js(data) if data else 'null').replace('/*ENC*/null', js(enc) if enc else 'null')

def build(repo, pw, claude_out=None):
    tpl = open(os.path.join(repo, 'tools', 'template.html'), encoding='utf-8').read()
    pdata = decrypt(json.load(open(os.path.join(repo, 'data', 'premiums_weekly.enc.json'))), pw)
    prem, scrap = pdata['rows'], pdata.get('scrap', [])
    contracts = pdata.get('contracts', [])
    hp = os.path.join(repo, 'data', 'headlines.json')
    news = json.load(open(hp, encoding='utf-8'))['rows'] if os.path.exists(hp) else []
    news = [{k: x[k] for k in ('date', 'src', 'title', 'url')} for x in news]
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from news import golan_safe
    built = datetime.datetime.now(zoneinfo.ZoneInfo('Asia/Jerusalem')).strftime('%d %b %Y %H:%M') + ' Israel time'
    base = {'prices': rows(repo, 'aluminium_prices_daily.json'), 'cj': rows(repo, 'changjiang_daily.json'),
            'ils': rows(repo, 'usdils_daily.json'), 'built': built, 'news': golan_safe(news)}
    for sub in ('golan', 'klil'):
        os.makedirs(os.path.join(repo, sub), exist_ok=True)
    golan = page(tpl, 'Klil Golan aluminium prices', 'Al prices', base, None, internal=False)
    low = golan.lower()
    for w in ('billet', 'ingot', 'rotterdam', 'argus', 'p1020', 'premt', 'prem=', 'd.prem', '__enc=/*', 'password', 'בילט', 'מטיל', 'רוטרדם', 'ארגוס', 'scrap', 'taint', 'גרוטאות'):
        assert w not in low, 'Golan page must not contain: ' + w
    open(os.path.join(repo, 'golan', 'index.html'), 'w', encoding='utf-8').write(golan)
    open(os.path.join(repo, 'klil', 'index.html'), 'w', encoding='utf-8').write(
        page(tpl, 'Klil aluminium prices', 'Klil Al', None, encrypt(dict(base, prem=prem, scrap=scrap, news=news, contracts=contracts), pw)))
    if claude_out:
        assert not os.path.abspath(claude_out).startswith(os.path.abspath(repo)), 'unencrypted page must stay outside the repo'
        open(claude_out, 'w', encoding='utf-8').write(page(tpl, 'Klil aluminium prices', 'Klil Al', dict(base, prem=prem, scrap=scrap, news=news, contracts=contracts), None))
    print('built', built, '| days', len(base['prices']), '| last LME/SHFE row', base['prices'][-1]['date'],
          '| changjiang', base['cj'][-1]['date'], '| usdils', base['ils'][-1]['date'], '| premiums', prem[-1]['date'])

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'build':
        build(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == 'get-premiums':
        p = decrypt(json.load(open(os.path.join(sys.argv[2], 'data', 'premiums_weekly.enc.json'))), sys.argv[3])
        json.dump(p, open(sys.argv[4], 'w'), indent=1)
    elif cmd == 'set-premiums':
        p = json.load(open(sys.argv[4]))
        assert isinstance(p.get('rows'), list) and p['rows'], 'bad premiums file'
        json.dump(encrypt(p, sys.argv[3]), open(os.path.join(sys.argv[2], 'data', 'premiums_weekly.enc.json'), 'w'))
    else:
        sys.exit(__doc__)
