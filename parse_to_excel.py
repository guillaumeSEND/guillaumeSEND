#!/usr/bin/env python3
"""Parse scraped EasyMortgage Wayback HTML into rates.xlsx.

Reads wayback_easymortgage/<date>/<maturity>y_<ltv>.html files, extracts
the interest rate, writes:
  - Sheet "rates_long": date, maturity, ltv, rate, source_file, snapshot_size
  - Sheet "pivot":      date x (maturity_ltv) matrix
  - Sheet "missing":    files that couldn't be parsed

Dependency: openpyxl (pip install openpyxl)
"""
import os, re, html
from pathlib import Path
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

ROOT = Path("wayback_easymortgage")
OUT = "rates.xlsx"

MATURITIES = ["1","2","4","5","6","7","10","12","15","17","20","25","30"]
LTVS = ["nhg","60","80","90","100"]

# Match "3,45 %" / "3.45%" / "3,45%" — Dutch decimal comma is common.
RATE_RE = re.compile(r"(\d{1,2})[.,](\d{2})\s*%")
TAG_RE = re.compile(r"<[^>]+>")

def strip_html(s: str) -> str:
    s = TAG_RE.sub(" ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()

def candidate_rates(text: str):
    """Return all (rate_float, span_start) candidates from text."""
    out = []
    for m in RATE_RE.finditer(text):
        whole, frac = m.group(1), m.group(2)
        val = float(f"{whole}.{frac}")
        if 0.1 <= val <= 15.0:  # plausible mortgage rate
            out.append((val, m.start()))
    return out

def extract_rate(html_text: str, maturity: str, ltv: str):
    """Best-effort rate extraction for a single (maturity, ltv) page.

    Strategy: pick the % closest to a hint phrase (maturity + 'year' /
    'jaar', or 'NHG' / LTV value). Fall back to the first plausible %.
    """
    text = strip_html(html_text)
    if not text:
        return None
    cands = candidate_rates(text)
    if not cands:
        return None

    hints = []
    hints.append(rf"\b{maturity}\s*[- ]?\s*(?:year|jaar|jr)\b")
    if ltv == "nhg":
        hints.append(r"\bNHG\b")
    else:
        hints.append(rf"\b{ltv}\s*%")
        hints.append(rf"\bLTV\s*{ltv}\b")

    best = None
    best_dist = 10**9
    for pat in hints:
        for hm in re.finditer(pat, text, flags=re.IGNORECASE):
            hpos = hm.start()
            for val, vpos in cands:
                d = abs(vpos - hpos)
                if d < best_dist:
                    best_dist = d
                    best = val
    if best is not None and best_dist < 400:
        return best
    # Fallback: most common low rate (mortgage pages often show one big %)
    return cands[0][0]

def main():
    if not ROOT.exists():
        raise SystemExit(f"Directory {ROOT}/ not found. Run scrape_wayback.py first or unzip wayback_easymortgage.zip here.")

    rows = []          # (date, maturity, ltv, rate, file, size)
    missing = []       # (date, maturity, ltv, file, reason)

    for date_dir in sorted(ROOT.iterdir()):
        if not date_dir.is_dir():
            continue
        date = date_dir.name
        for m in MATURITIES:
            for l in LTVS:
                fname = f"{m}y_{l}.html"
                fpath = date_dir / fname
                if not fpath.exists():
                    missing.append((date, m, l, str(fpath), "file_absent"))
                    continue
                size = fpath.stat().st_size
                try:
                    raw = fpath.read_text(encoding="utf-8", errors="ignore")
                except Exception as e:
                    missing.append((date, m, l, str(fpath), f"read_err:{e}"))
                    continue
                rate = extract_rate(raw, m, l)
                if rate is None:
                    missing.append((date, m, l, str(fpath), "no_rate_found"))
                else:
                    rows.append((date, m, l, rate, str(fpath), size))

    wb = Workbook()

    ws = wb.active
    ws.title = "rates_long"
    ws.append(["date", "maturity_years", "ltv", "rate_pct", "source_file", "size_bytes"])
    for r in rows:
        ws.append(list(r))
    for i, w in enumerate([12, 16, 8, 12, 50, 12], 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Pivot: rows=date, cols=maturity_ltv
    pivot = wb.create_sheet("pivot")
    col_keys = [f"{m}y_{l}" for m in MATURITIES for l in LTVS]
    pivot.append(["date"] + col_keys)
    by_date = {}
    for date, m, l, rate, *_ in rows:
        by_date.setdefault(date, {})[f"{m}y_{l}"] = rate
    for date in sorted(by_date):
        line = [date] + [by_date[date].get(k, "") for k in col_keys]
        pivot.append(line)
    pivot.column_dimensions["A"].width = 12
    for i in range(2, len(col_keys) + 2):
        pivot.column_dimensions[get_column_letter(i)].width = 9

    miss = wb.create_sheet("missing")
    miss.append(["date", "maturity_years", "ltv", "file", "reason"])
    for r in missing:
        miss.append(list(r))
    for i, w in enumerate([12, 16, 8, 50, 20], 1):
        miss.column_dimensions[get_column_letter(i)].width = w

    wb.save(OUT)
    print(f"Wrote {OUT}")
    print(f"  parsed rates: {len(rows)}")
    print(f"  missing/failed: {len(missing)}")
    print(f"  dates covered: {len(by_date)}")

if __name__ == "__main__":
    main()
