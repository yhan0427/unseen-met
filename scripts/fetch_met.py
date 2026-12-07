"""Fetch a stratified random sample of objects from the Met Collection API.

Usage:
    python3 scripts/fetch_met.py                # ~20k objects (default)
    python3 scripts/fetch_met.py --per-dept 200 # quick small run

Method
------
1. Download the list of all object IDs for every curatorial department
   (GET /objects?departmentIds=D). This is the sampling frame.
2. Shuffle each department's IDs with a fixed seed and keep the first
   --per-dept (small departments are taken whole). Objects are fetched
   round-robin across departments in that random order, so if the run is
   stopped early, whatever is cached is still a simple random sample within
   every department (build_data.py uses only what is cached). Equal allocation over-samples small departments; build_data.py
   re-weights by N_dept / n_dept so collection-wide numbers stay unbiased.
3. GET /objects/{id} for every sampled ID and cache the raw JSON in
   data/raw/{id}.json. Re-running skips anything already cached.

Politeness: the Met asks for <= 80 requests/second. In practice the API's
firewall returns 403 well below that, so we default to ~2 req/s
with 2 worker threads, back off on 403/429/5xx, and retry up to 5 times.
Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

API = "https://collectionapi.metmuseum.org/public/collection/v1"
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
FRAME = ROOT / "data" / "frame"
UA = "UnseenMet-class-project/0.1 (educational, non-commercial)"


class RateLimiter:
    def __init__(self, rate: float):
        self.interval = 1.0 / rate
        self.lock = threading.Lock()
        self.next_t = time.monotonic()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if self.next_t < now:
                self.next_t = now
            sleep_for = self.next_t - now
            self.next_t += self.interval
        if sleep_for > 0:
            time.sleep(sleep_for)


LIMIT = RateLimiter(4)


def get_json(url: str, tries: int = 10):
    delay = 5.0
    for attempt in range(tries):
        LIMIT.wait()
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None  # object withdrawn from the API
            if e.code in (403, 429) or e.code >= 500:
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError(f"giving up on {url}")


def load_frame():
    FRAME.mkdir(parents=True, exist_ok=True)
    depts = get_json(f"{API}/departments")["departments"]
    frame = {}
    for d in depts:
        f = FRAME / f"dept_{d['departmentId']}.json"
        if f.exists():
            ids = json.loads(f.read_text())
        else:
            res = get_json(f"{API}/objects?departmentIds={d['departmentId']}")
            ids = (res or {}).get("objectIDs") or []
            f.write_text(json.dumps(ids))
        frame[d["departmentId"]] = {"name": d["displayName"], "ids": ids}
        print(f"  {d['displayName']:<45} {len(ids):>7,} objects", flush=True)
    return frame


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-dept", type=int, default=1100)
    ap.add_argument("--seed", type=int, default=20261210)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--rate", type=float, default=2.0, help="requests per second")
    args = ap.parse_args()
    global LIMIT
    LIMIT = RateLimiter(args.rate)

    print("Sampling frame (all object IDs per department):")
    frame = load_frame()

    rng = random.Random(args.seed)
    plan = {}
    for did, info in sorted(frame.items()):
        ids = sorted(set(info["ids"]))
        rng.shuffle(ids)                       # random order, fixed by the seed
        plan[did] = ids[: args.per_dept]       # any prefix is a simple random sample
    sample_meta = {
        "seed": args.seed,
        "per_dept": args.per_dept,
        "fetched_at": time.strftime("%Y-%m-%d"),
        "departments": {
            str(did): {"name": frame[did]["name"], "N": len(set(frame[did]["ids"])), "sampled_ids": ids}
            for did, ids in plan.items()
        },
    }
    (ROOT / "data" / "sample_plan.json").write_text(json.dumps(sample_meta))

    RAW.mkdir(parents=True, exist_ok=True)
    # Round-robin across departments, in each department's random order, so a
    # run stopped early still leaves a balanced stratified sample on disk.
    todo = []
    for i in range(max(len(v) for v in plan.values())):
        for ids in plan.values():
            if i < len(ids) and not (RAW / f"{ids[i]}.json").exists():
                todo.append(ids[i])
    total = sum(len(v) for v in plan.values())
    print(f"\nSample: {total:,} objects; {len(todo):,} still to fetch.", flush=True)

    def fetch(oid):
        obj = get_json(f"{API}/objects/{oid}")
        (RAW / f"{oid}.json").write_text(json.dumps(obj if obj else {"_missing": True, "objectID": oid}))
        return oid

    done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(fetch, oid) for oid in todo]  # executor runs them in order
        for fut in as_completed(futs):
            try:
                fut.result()
            except Exception as e:  # keep going; a re-run will retry
                print("  error:", e, file=sys.stderr, flush=True)
            done += 1
            if done % 500 == 0:
                rate = done / (time.time() - t0)
                print(f"  {done:,}/{len(todo):,}  ({rate:.1f}/s)", flush=True)
    print("Done.")


if __name__ == "__main__":
    main()
