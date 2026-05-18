#!/usr/bin/env python3
"""Wayback scraper for EasyMortgage.nl historical rates."""
import os, time, json, requests
from concurrent.futures import ThreadPoolExecutor, as_completed

DATES = [
    "20200807", "20201028", "20210127", "20210414", "20210621",
    "20210922", "20220122", "20220706", "20221129", "20230321",
    "20230330", "20230409", "20230927", "20240224", "20240618",
    "20240623", "20240810", "20240811", "20240815", "20240818",
    "20241031", "20241114", "20241117", "20241127", "20241130",
]
MATURITIES = ["1","2","4","5","6","7","10","12","15","17","20","25","30"]
LTVS = ["nhg","60","80","90","100"]

OUTPUT_DIR = "wayback_easymortgage"
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
AVAIL = "https://archive.org/wayback/available"
PARALLEL = 4
RETRIES = 3

session = requests.Session()
session.headers.update(HEADERS)

def find_snapshot(target_url, date):
    for attempt in range(RETRIES):
        try:
            r = session.get(AVAIL, params={"url": target_url, "timestamp": date}, timeout=15)
            if r.status_code == 200:
                snap = r.json().get("archived_snapshots", {}).get("closest", {})
                if snap.get("available"):
                    return snap["url"], snap["timestamp"]
                return None, None
            time.sleep(2 ** attempt)
        except Exception:
            time.sleep(2 ** attempt)
    return None, None

def to_raw(url):
    if "id_/" in url: return url
    parts = url.split("/", 5)
    if len(parts) >= 5 and parts[4].isdigit():
        parts[4] += "id_"
        return "/".join(parts)
    return url

def download(snap_url, out_path):
    raw_url = to_raw(snap_url)
    for attempt in range(RETRIES):
        try:
            r = session.get(raw_url, timeout=30)
            if r.status_code == 200 and len(r.content) > 500:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return True, "OK"
            if r.status_code == 404:
                return False, "404"
            time.sleep(2 ** attempt)
        except Exception as e:
            if attempt == RETRIES - 1:
                return False, f"err:{e}"
            time.sleep(2 ** attempt)
    return False, "max_retries"

def task(date, maturity, ltv):
    if maturity is None and ltv is None:
        target = "https://www.easymortgage.nl/rates/"
        label = "index"
    else:
        target = f"https://www.easymortgage.nl/rates/{maturity}-year-fixed/{ltv}/"
        label = f"{maturity}y_{ltv}"
    out_dir = os.path.join(OUTPUT_DIR, date)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{label}.html")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 500:
        return (date, label, "SKIP cached")
    snap_url, snap_ts = find_snapshot(target, date)
    if not snap_url:
        return (date, label, "NOT_FOUND")
    ok, msg = download(snap_url, out_path)
    return (date, label, "OK" if ok else f"FAIL {msg}")

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    jobs = []
    for d in DATES:
        jobs.append((d, None, None))  # index page
        for m in MATURITIES:
            for l in LTVS:
                jobs.append((d, m, l))
    print(f"Total jobs: {len(jobs)}")
    results = {"OK":0, "SKIP cached":0, "NOT_FOUND":0, "FAIL":0}
    fails = []
    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        futures = {ex.submit(task, *j): j for j in jobs}
        for i, fut in enumerate(as_completed(futures), 1):
            date, label, status = fut.result()
            key = status if status in results else "FAIL"
            results[key] = results.get(key, 0) + 1
            if key == "FAIL":
                fails.append((date, label, status))
            if i % 20 == 0 or i == len(jobs):
                print(f"[{i}/{len(jobs)}] {date} {label}: {status}  | OK={results['OK']} cached={results['SKIP cached']} 404={results['NOT_FOUND']} fail={results['FAIL']}")
    print("\n=== SUMMARY ===")
    for k, v in results.items():
        print(f"  {k}: {v}")
    if fails:
        print("\nFailures:")
        for f in fails[:30]:
            print(" ", f)
    print("\nZipping...")
    os.system(f"zip -r wayback_easymortgage.zip {OUTPUT_DIR}")
    print("\nUpload wayback_easymortgage.zip to Claude to continue.")

if __name__ == "__main__":
    main()
