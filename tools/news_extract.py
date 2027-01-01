#!/usr/bin/env python3
"""Pull aluminium headlines out of Roy's newsletter mails (runs on his Mac, next to macdata.py).

  python3 news_extract.py --since 2026-12-18 > news_raw.json

Sources: AL Circle daily newsletter, Light Metal Age "Aluminum Bulletin", Google Alert "industry 4 aluminum".
Prints a JSON list of {date, src, title, url}. Only reads the local Apple Mail index (a copy), never changes mail.
"""
import argparse, email, email.policy, html, json, os, re, shutil, sys
from urllib.parse import quote, unquote, urlparse, parse_qs, urlencode, urlunparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.expanduser('~/mnt/Claude/klil-tools'))
import macdata  # Roy's tested mail reader: mail_root, copy_db, find_emlx, parse_day, loc

SENDERS = {'newsletters@alcircle.com': 'AL Circle', 'lma@lightmetalage.com': 'Light Metal Age',
           'googlealerts-noreply@google.com': 'Google Alert', 'news@e.scmp.com': 'SCMP'}
SKIP_SUBJ = re.compile(r'webinar|register|subscription|offer|greetings|message from our ceo|magazine|summit', re.I)


def clean_url(u):
    u = html.unescape(u)
    if 'trendmicro.com' in u and 'url=' in u:  # Klil mail gateway wraps links
        u = unquote(parse_qs(urlparse(u).query).get('url', [u])[0])
    if 'google.com/url' in u:
        u = parse_qs(urlparse(u).query).get('url', [u])[0]
    p = urlparse(u)
    q = [(k, v) for k, v in parse_qs(p.query).items() if not k.startswith('utm_')]
    return urlunparse(p._replace(query=urlencode(q, doseq=True), fragment=''))


def anchors(htm):
    for href, inner in re.findall(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', htm, flags=re.S | re.I):
        t = html.unescape(re.sub(r'<[^>]+>', ' ', inner))
        t = re.sub(r'\s+', ' ', t).strip()
        if len(t) >= 25:
            yield clean_url(href), t


def slug_title(u):
    sl = urlparse(u).path.rstrip('/').split('/')[-1]
    sl = re.sub(r'-\d{4,}$', '', sl)
    t = sl.replace('-', ' ').strip()
    return t[:1].upper() + t[1:]


def items(src, htm, txt, subj=''):
    out = []
    if src == 'SCMP':  # one story per mail: the subject is the headline, the first long link is the story
        for u, t in anchors(htm):
            if 'preferences' not in t.lower() and 'unsubscribe' not in t.lower():
                return [(subj.strip(), u)]
        return []
    if src == 'AL Circle':  # plain text: "Title… [ https://www.alcircle.com/news/...-122574?utm... ]"
        for t, u in re.findall(r'^([^\[\n]{20,}?)[ \t]*\[ (https://www\.alcircle\.com/news/[^\s\]]+) \]', txt, flags=re.M):
            u = clean_url(u)
            if re.search(r'/news/[^/]+-\d{4,}', u):
                t = t.strip()
                out.append((slug_title(u) if t.endswith('…') else t, u))
    elif src == 'Light Metal Age':  # "** Title (url)"
        for t, u in re.findall(r'\*\* (.+?) \((https?://[^)\s]+)\)', txt):
            u = clean_url(u)
            if 'lightmetalage.com/news/' in u:
                out.append((t.strip(), u))
    else:  # Google Alert
        for u, t in anchors(htm):
            if 'google.' not in urlparse(u).netloc:
                out.append((t, u))
    seen, res = set(), []
    for t, u in out:
        if u not in seen:
            seen.add(u); res.append((t, u))
    return res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--since', required=True); ap.add_argument('--until')
    a = ap.parse_args()
    root = macdata.mail_root()
    c, tmp = macdata.copy_db(os.path.join(root, 'MailData'), 'Envelope Index')
    try:
        since = int(macdata.parse_day(a.since).timestamp())
        until = int(macdata.parse_day(a.until, end=True).timestamp()) if a.until else 2**40
        q = """select m.ROWID, m.date_received, a.address, s.subject, mb.url from messages m
               join addresses a on a.ROWID=m.sender left join subjects s on s.ROWID=m.subject
               join mailboxes mb on mb.ROWID=m.mailbox
               where m.date_received>=? and m.date_received<? and lower(a.address) in (%s)
               order by m.date_received""" % ','.join('?' * len(SENDERS))
        rows = c.execute(q, [since, until] + list(SENDERS)).fetchall()
        res, seen_subj = [], set()
        for rid, ts, addr, subj, url in rows:
            subj = subj or ''
            if SKIP_SUBJ.search(subj):
                continue
            day = macdata.loc(ts)[:10]
            key = (subj, day)
            if key in seen_subj:  # same newsletter in several mailboxes
                continue
            p = macdata.find_emlx(root, url, int(rid))
            if not p:
                if SENDERS[addr.lower()] == 'SCMP' and subj:  # body not downloaded (e.g. in Trash): headline from the subject
                    seen_subj.add(key)
                    res.append({'date': day, 'src': 'SCMP', 'title': subj.strip(),
                                'url': 'https://www.scmp.com/search/' + quote(subj.strip())})
                continue
            raw = open(p, 'rb').read()
            first, _, rest = raw.partition(b'\n')
            if first.strip().isdigit():
                raw = rest[: int(first.strip())]
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            def part(kind):
                h = msg.get_body(preferencelist=(kind,))
                if not h:
                    return ''
                try:
                    return h.get_content()
                except Exception:
                    return (h.get_payload(decode=True) or b'').decode(h.get_content_charset() or 'utf-8', 'replace')
            htm, txt = part('html'), part('plain')
            if not (htm or txt):
                continue
            seen_subj.add(key)
            src = SENDERS[addr.lower()]
            for t, u in items(src, htm, txt, subj):
                res.append({'date': day, 'src': src, 'title': t, 'url': u})
        json.dump(res, sys.stdout, ensure_ascii=False, indent=0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
