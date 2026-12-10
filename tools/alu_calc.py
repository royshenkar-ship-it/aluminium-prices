#!/usr/bin/env python3
"""
alu_calc.py - checks, merge and report numbers for Roy's "Aluminium prices" dashboard.
Built by Claude, Nov 2026. Pure Python 3, no packages. Used by the "Daily aluminium prices"
scheduled task: the task still reads the sources (Westmetall, SHFE, chinamoney, Changjiang);
this script does everything after that, the same way every day.

1) merge   python3 alu_calc.py merge --prices prices.json --changjiang cj.json --new new.json \
                 --today YYYY-MM-DD --out-prices aluminium_prices_daily.json --out-cj changjiang_daily.json
   new.json = {"prices":     [{"date","lme_cash","lme_3m","shfe_cny","usdcny","contract"}, ...],
               "changjiang": [{"date","cj_cny"}, ...]}       (any field may be null / missing)
   - sanity ranges: LME 1,500-6,000 and |cash-3M| <= 400; SHFE and Changjiang 12,000-40,000;
     USD/CNY 6.0-8.0; Changjiang a multiple of 10 and within 3,000 CNY of that day's SHFE.
     A value failing these is DROPPED and listed under "dropped".
   - a day-on-day move above 6% is KEPT but listed under "recheck": re-read it once from the
     source; if the source confirms it, keep the file; if not, fix new.json and run merge again.
   - rows older than 10 days before --today are final and never changed (listed under "frozen").
   - a prices row is kept only if it has lme_cash or shfe_cny. Nothing is ever deleted.
   - writes the output files only when something changed ("changed_prices"/"changed_cj").

2) report  python3 alu_calc.py report --prices aluminium_prices_daily.json --changjiang changjiang_daily.json \
                 --premiums premiums_weekly.json --today YYYY-MM-DD
   Prints the finished report text (the scheduled task's step 9 format) and, on stderr, the numbers as JSON.
"""
import argparse, json, sys
from datetime import date, timedelta

PF = ["lme_cash", "lme_3m", "shfe_cny", "usdcny", "contract"]


def load_rows(path):
    if not path:
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f).get("rows", [])


def num(v):
    if v in (None, "", "-"):
        return None
    if isinstance(v, str):
        v = v.replace(",", "").strip()
    return float(v)


def check_price(r, dropped):
    d = r["date"]
    for k in ("lme_cash", "lme_3m"):
        if r.get(k) is not None and not 1500 <= r[k] <= 6000:
            dropped.append(f"{d} {k} {r[k]} out of 1,500-6,000"); r[k] = None
    if r.get("lme_cash") is not None and r.get("lme_3m") is not None and abs(r["lme_cash"] - r["lme_3m"]) > 400:
        dropped.append(f"{d} cash {r['lme_cash']} vs 3M {r['lme_3m']} differ > 400"); r["lme_cash"] = r["lme_3m"] = None
    if r.get("shfe_cny") is not None and not 12000 <= r["shfe_cny"] <= 40000:
        dropped.append(f"{d} shfe_cny {r['shfe_cny']} out of 12,000-40,000"); r["shfe_cny"] = None; r["contract"] = None
    if r.get("usdcny") is not None and not 6.0 <= r["usdcny"] <= 8.0:
        dropped.append(f"{d} usdcny {r['usdcny']} out of 6.0-8.0"); r["usdcny"] = None


def moves(rows, fields, start):
    out = []
    for f in fields:
        prev = None
        for r in rows:
            v = r.get(f)
            if v is None:
                continue
            if prev is not None and r["date"] >= start and abs(v / prev[1] - 1) > 0.06:
                out.append(f"{r['date']} {f} {v} vs {prev[1]} on {prev[0]} ({(v / prev[1] - 1) * 100:+.1f}%)")
            prev = (r["date"], v)
    return out


def cmd_merge(a):
    today = date.fromisoformat(a.today)
    cutoff = (today - timedelta(days=10)).isoformat()
    prices = {r["date"]: dict(r) for r in load_rows(a.prices)}
    cj = {r["date"]: dict(r) for r in load_rows(a.changjiang)}
    new = json.load(open(a.new, encoding="utf-8"))
    res = {"dropped": [], "recheck": [], "frozen": [], "added": [], "updated": [], "cj_added": [], "cj_updated": []}

    for n in new.get("prices", []):
        d = n["date"]
        if d > today.isoformat():
            res["dropped"].append(f"{d} is in the future"); continue
        if d < cutoff:
            res["frozen"].append(d); continue
        r = {"date": d}
        for k in PF:
            r[k] = n.get(k) if k == "contract" else num(n.get(k))
        check_price(r, res["dropped"])
        old = prices.get(d)
        merged = dict(old) if old else {"date": d, **{k: None for k in PF}}
        for k in PF:
            if r.get(k) is not None:
                merged[k] = r[k]
        if merged.get("shfe_cny") is None:
            merged["contract"] = None
        if merged.get("lme_cash") is None and merged.get("shfe_cny") is None:
            continue
        if old != merged:
            prices[d] = merged
            (res["updated"] if old else res["added"]).append(d)

    shfe_by_day = {d: r.get("shfe_cny") for d, r in prices.items()}
    for n in new.get("changjiang", []):
        d, v = n["date"], num(n.get("cj_cny"))
        if v is None:
            continue
        if d < cutoff:
            res["frozen"].append(f"cj {d}"); continue
        bad = None
        if not 12000 <= v <= 40000:
            bad = "out of 12,000-40,000"
        elif round(v) % 10:
            bad = "not a multiple of 10"
        elif shfe_by_day.get(d) and abs(v - shfe_by_day[d]) > 3000:
            bad = f"more than 3,000 from SHFE {shfe_by_day[d]}"
        if bad:
            res["dropped"].append(f"{d} cj_cny {v} {bad}"); continue
        old = cj.get(d)
        if not old or old.get("cj_cny") != v:
            cj[d] = {"date": d, "cj_cny": v}
            (res["cj_updated"] if old else res["cj_added"]).append(d)

    prows = [prices[d] for d in sorted(prices)]
    crows = [cj[d] for d in sorted(cj)]
    res["recheck"] = moves(prows, ["lme_cash", "lme_3m", "shfe_cny"], cutoff) + moves(crows, ["cj_cny"], cutoff)
    res["changed_prices"] = bool(res["added"] or res["updated"])
    res["changed_cj"] = bool(res["cj_added"] or res["cj_updated"])
    if res["changed_prices"] and a.out_prices:
        json.dump({"rows": prows}, open(a.out_prices, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    if res["changed_cj"] and a.out_cj:
        json.dump({"rows": crows}, open(a.out_cj, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    res["rows"] = {"prices": len(prows), "changjiang": len(crows)}
    print(json.dumps(res, ensure_ascii=False, indent=1))


def avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def f0(v, sign=False):
    if v is None:
        return "n/a"
    from decimal import Decimal, ROUND_HALF_UP
    v = int(Decimal(str(v)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))   # 3,140.5 -> 3,141
    return f"{v:+,}" if sign else f"{v:,}"


def period_stats(rows, cjd, pred):
    sel = [r for r in rows if pred(r["date"])]
    lme = avg([r.get("lme_cash") for r in sel])
    c3 = avg([r["lme_cash"] - r["lme_3m"] for r in sel if r.get("lme_cash") is not None and r.get("lme_3m") is not None])
    both = [r for r in sel if r.get("lme_cash") is not None and r.get("shfe_cny") is not None and r.get("usdcny")]
    sh = [r for r in sel if r.get("shfe_cny") is not None and r.get("usdcny")]
    shi = avg([r["shfe_cny"] / r["usdcny"] for r in sh])
    shx = avg([r["shfe_cny"] / 1.13 / r["usdcny"] for r in sh])
    spi = avg([r["shfe_cny"] / r["usdcny"] - r["lme_cash"] for r in both])
    spx = avg([r["shfe_cny"] / 1.13 / r["usdcny"] - r["lme_cash"] for r in both])
    cjgap = avg([cjd[r["date"]] / r["usdcny"] - r["lme_cash"] for r in sel
                 if r["date"] in cjd and r.get("lme_cash") is not None and r.get("usdcny")])
    return dict(lme=lme, c3=c3, shfe_incl=shi, shfe_ex=shx, spread_incl=spi, spread_ex=spx, cj_gap=cjgap, days=len(sel))


def cmd_report(a):
    today = date.fromisoformat(a.today)
    rows = sorted(load_rows(a.prices), key=lambda r: r["date"])
    crow = sorted(load_rows(a.changjiang), key=lambda r: r["date"])
    cjd = {r["date"]: r["cj_cny"] for r in crow}
    prem = sorted(load_rows(a.premiums), key=lambda r: r["date"]) if a.premiums else []
    lines, notes, head = [], [], []
    tstr = today.isoformat()

    both = [r for r in rows if r.get("lme_cash") is not None and r.get("shfe_cny") is not None and r.get("usdcny")]
    L = both[-1] if both else None
    trow = next((r for r in rows if r["date"] == tstr), None)
    if trow is None:
        notes.append("No LME or SHFE price for today yet")
    else:
        if trow.get("lme_cash") is None:
            notes.append("LME not yet published / closed today")
        if trow.get("shfe_cny") is None:
            notes.append("SHFE closed today / not yet published")
    nums = {}
    if L:
        c3 = L["lme_cash"] - L["lme_3m"] if L.get("lme_3m") is not None else None
        si, sx = L["shfe_cny"] / L["usdcny"], L["shfe_cny"] / 1.13 / L["usdcny"]
        nums.update(date=L["date"], lme=L["lme_cash"], m3=L.get("lme_3m"), c3=c3, shfe=L["shfe_cny"],
                    shfe_incl=si, shfe_ex=sx, spread_incl=si - L["lme_cash"], spread_ex=sx - L["lme_cash"])
        state = "backwardation" if (c3 or 0) > 0 else "contango"
        if c3 is not None and c3 > 0:
            head.append(f"BACKWARDATION: LME {f0(c3, True)} US$/t")
        lines.append(f"Aluminium {L['date']}: LME cash ${f0(L['lme_cash'])} | 3M ${f0(L.get('lme_3m'))} | "
                     f"cash-3M {f0(c3, True)} ({state}) | SHFE ¥{f0(L['shfe_cny'])} = ${f0(si)} incl. VAT / ${f0(sx)} ex-VAT | "
                     f"spread incl. VAT {f0(si - L['lme_cash'], True)}, ex-VAT {f0(sx - L['lme_cash'], True)}")
    # Changjiang
    byd = {r["date"]: r for r in rows}
    cj_l = next((c for c in reversed(crow) if byd.get(c["date"], {}).get("lme_cash") is not None and byd[c["date"]].get("usdcny")), None)
    cj_s = next((c for c in reversed(crow) if byd.get(c["date"], {}).get("shfe_cny") is not None), None)
    mtd = lambda d: d[:7] == tstr[:7]
    ytd = lambda d: d[:4] == tstr[:4]
    m, y = period_stats(rows, cjd, mtd), period_stats(rows, cjd, ytd)
    if cj_l:
        r = byd[cj_l["date"]]
        usd = cj_l["cj_cny"] / r["usdcny"]
        gap = usd - r["lme_cash"]
        part = f"Changjiang spot {cj_l['date']}: ¥{f0(cj_l['cj_cny'])} = ${f0(usd)} incl. VAT | Changjiang - LME cash {f0(gap, True)} (month to date avg {f0(m['cj_gap'], True)})"
        nums.update(cj_date=cj_l["date"], cj=cj_l["cj_cny"], cj_usd=usd, cj_gap=gap)
        if cj_s:
            k = cj_s["cj_cny"] - byd[cj_s["date"]]["shfe_cny"]
            nums.update(cj_shfe_date=cj_s["date"], cj_minus_shfe=k)
            dd = "" if cj_s["date"] == cj_l["date"] else f" on {cj_s['date']}"
            part += f" | China spot - SHFE future {f0(k, True)} CNY{dd} ({'backwardation' if k > 0 else 'contango'})"
            if k > 0:
                head.append(f"CHINA {f0(k, True)} CNY/t")
        lines.append(part)
    if not crow or crow[-1]["date"] != tstr:
        notes.append("Changjiang not updated today")
    for lab, s in (("Month to date", m), ("Year to date", y)):
        lines.append(f"{lab}: LME ${f0(s['lme'])}, cash-3M {f0(s['c3'], True)}, SHFE ${f0(s['shfe_incl'])} incl. / "
                     f"${f0(s['shfe_ex'])} ex-VAT, spread {f0(s['spread_incl'], True)} incl. / {f0(s['spread_ex'], True)} ex-VAT")
    nums.update(mtd=m, ytd=y)
    if prem:
        p = prem[-1]
        rng = lambda lo, hi: "n/a" if p.get(lo) is None else (f"${f0(p[lo])}" if p.get(hi) in (None, p[lo]) else f"${f0(p[lo])}-{f0(p[hi])}")
        lines.append(f"Rotterdam premiums (Argus, {p['date']}): ingot DP {rng('dp_low', 'dp_high')}, DUP {rng('dup_low', 'dup_high')}, "
                     f"billet Rdam {rng('billet_rdam_low', 'billet_rdam_high')}, billet Italy {rng('billet_it_low', 'billet_it_high')}")
        if (today - date.fromisoformat(p["date"])).days > 9:
            notes.append(f"Premiums not updated since {p['date']} - check Chrome / Argus sign-in")
    lines.append("Dashboard updated.")
    print("\n".join(([" | ".join(head)] if head else []) + lines + notes))
    print(json.dumps(nums, ensure_ascii=False, default=str), file=sys.stderr)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    m = s.add_parser("merge")
    m.add_argument("--prices", required=True); m.add_argument("--changjiang"); m.add_argument("--new", required=True)
    m.add_argument("--today", required=True); m.add_argument("--out-prices"); m.add_argument("--out-cj")
    r = s.add_parser("report")
    r.add_argument("--prices", required=True); r.add_argument("--changjiang"); r.add_argument("--premiums")
    r.add_argument("--today", required=True)
    a = p.parse_args()
    {"merge": cmd_merge, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
