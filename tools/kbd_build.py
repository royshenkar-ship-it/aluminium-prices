#!/usr/bin/env python3
"""Build the "קליל נתונים בסיסים" (Klil Basic Data) page.

  kbd_build.py build REPO_DIR PASSWORD PLAIN_JSON RUN_DATE RUN_TIME [CLAUDE_OUT_HTML]
      PLAIN_JSON: {"YYYY-MM-DD":[13 values], ...} parsed from the Priority 07:15 morning report
      writes REPO_DIR/klil-data/index.html with all data AES-GCM encrypted with PASSWORD.
      CLAUDE_OUT_HTML (optional, must be outside the repo): same page unencrypted for Roy's Claude artifact.
Production data is Klil-internal, so it is stored in the repo only encrypted.
"""
import sys, os, json, base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
b64e = lambda b: base64.b64encode(b).decode()
def encrypt(obj, pw, it=200000):
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, separators=(',', ':'), ensure_ascii=False).encode(), None)
    return {'salt': b64e(salt), 'iv': b64e(iv), 'iter': it, 'ct': b64e(ct)}
js = lambda o: json.dumps(o, separators=(',', ':'), ensure_ascii=False)
if __name__ == '__main__' and sys.argv[1] == 'build':
    repo, pw, plain, rd, rt = sys.argv[2:7]
    tpl = open(os.path.join(repo, 'tools', 'kbd_template.html'), encoding='utf-8').read()
    payload = {'data': json.load(open(plain)), 'run': {'d': rd, 't': rt}}
    out = tpl.replace('/*ENC*/null', js(encrypt(payload, pw)))
    for w in ('"2026-', '"2025-'):
        assert w not in out, 'plain data leaked into the encrypted page'
    os.makedirs(os.path.join(repo, 'klil-data'), exist_ok=True)
    open(os.path.join(repo, 'klil-data', 'index.html'), 'w', encoding='utf-8').write(out)
    if len(sys.argv) > 7:
        co = sys.argv[7]
        assert not os.path.abspath(co).startswith(os.path.abspath(repo)), 'unencrypted page must stay outside the repo'
        open(co, 'w', encoding='utf-8').write(tpl.replace('/*DATA*/null', js(payload)))
    print('built', len(payload['data']), 'days, run', rd, rt)
