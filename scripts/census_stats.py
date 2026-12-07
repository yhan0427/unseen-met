"""Wall-vs-storage statistics for the WHOLE Met open-access collection.

Input : data/csv/MetObjects.csv  (github.com/metmuseum/openaccess, ~340 MB,
        not committed; download it with the curl line in the README)
Output: data/stats.json

Because this covers every object in the open-access file, the shares are a
census, not an estimate: there is no sampling error. We still report a 95%
Wilson interval for each share, read as "how precisely a group of this size
pins down its underlying show-rate"; it mostly flags groups that are too small
to say much about.

Definitions are shared with build_data.py (gender_of / region_of / era_of /
on_view), so the API sample and the census are classified the same way.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_data import ERA_BINS, REGION_ORDER, era_of, gender_of, on_view, region_of  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "csv" / "MetObjects.csv"
OUT = ROOT / "data" / "stats.json"

csv.field_size_limit(10**8)


def to_int(s):
    try:
        return int(str(s).strip())
    except ValueError:
        return None


def as_api_dict(r):
    """Map a CSV row onto the API field names the shared classifiers expect."""
    return {
        "department": r["Department"],
        "artistDisplayName": r["Artist Display Name"],
        "artistGender": r["Artist Gender"],          # pipe-separated, e.g. "|Female"
        "artistNationality": r["Artist Nationality"],
        "culture": r["Culture"],
        "country": r["Country"],
        "objectDate": r["Object Date"],
        "objectBeginDate": to_int(r["Object Begin Date"]),
        "GalleryNumber": r["Gallery Number"],
    }


def wilson(k, n, z=1.96):
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def breakdown(rows, key, order=None, min_n=0):
    cnt = defaultdict(lambda: [0, 0])
    for r in rows:
        cnt[r[key]][0] += 1
        cnt[r[key]][1] += r["onView"]
    tot_on = sum(v[1] for v in cnt.values()) or 1
    tot_off = sum(v[0] - v[1] for v in cnt.values()) or 1
    out = []
    for g, (n, k) in cnt.items():
        if n < min_n:
            continue
        out.append({
            "group": g,
            "n_sample": n,            # = number of objects (census); name kept for the site
            "n_on_view_sample": k,
            "est_objects": n,
            "est_on_view": k,
            "share_on_view": round(k / n, 4),
            "ci95": wilson(k, n),
            "share_of_wall": round(k / tot_on, 4),
            "share_of_storage": round((n - k) / tot_off, 4),
        })
    if order:
        rank = {g: i for i, g in enumerate(order)}
        out.sort(key=lambda r: rank.get(r["group"], 999))
    else:
        out.sort(key=lambda r: -r["n_sample"])
    return out


def main():
    rows = []
    with open(CSV, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            o = as_api_dict(r)
            rows.append({
                "dept": r["Department"],
                "onView": int(on_view(o)),
                "gender": gender_of(o),
                "region": region_of(o),
                "era": era_of(o),
                "pd": r["Is Public Domain"] == "True",
                "year": to_int(r["AccessionYear"]),
            })

    n = len(rows)
    k = sum(r["onView"] for r in rows)
    named = [r for r in rows if r["gender"] != "No named artist"]
    pd_rows = [r for r in rows if r["pd"]]
    # commit date of the openaccess file we downloaded (see README); edit if you refresh it
    snapshot = "2026-11-30"

    stats = {
        "snapshot_date": snapshot,
        "source": "MetObjects.csv, github.com/metmuseum/openaccess (full open-access collection)",
        "built_on": dt.date.today().isoformat(),
        "sample": {  # kept under this name so the site code stays simple
            "kind": "census",
            "n_objects": n,
            "frame_size": n,
        },
        "overall": {
            "n_sample": n, "n_on_view_sample": k, "est_objects": n, "est_on_view": k,
            "share_on_view": round(k / n, 4), "ci95": wilson(k, n),
        },
        "public_domain_on_view": round(sum(r["onView"] for r in pd_rows) / max(1, len(pd_rows)), 4),
        "gender": breakdown(rows, "gender", ["Woman artist", "Named artist (not flagged female)", "No named artist"]),
        "gender_named_only": breakdown(named, "gender", ["Woman artist", "Named artist (not flagged female)"]),
        "region": breakdown(rows, "region", REGION_ORDER),
        "era": breakdown(rows, "era", [b[0] for b in ERA_BINS] + ["Unknown"]),
        "department": breakdown(rows, "dept"),
        "notes": [
            "on view = 'Gallery Number' non-empty in the open-access CSV (commit of snapshot_date)",
            "census of every object in the open-access CSV; ci95 is a Wilson interval on each share",
            "the Met only flags 'Female'; 'Named artist (not flagged female)' includes men and unflagged women",
            "region is a coarse keyword mapping of nationality/culture/country with a department fallback",
        ],
    }

    # women's share among named-artist objects, on the wall vs in storage
    w = next(g for g in stats["gender_named_only"] if g["group"] == "Woman artist")
    stats["women_named"] = {
        "share_of_named_on_wall": w["share_of_wall"],
        "share_of_named_in_storage": w["share_of_storage"],
    }

    # Department-adjusted comparison: if women's objects were shown at the same
    # rate as other named artists' objects *in the same department*, how many
    # would be on view? (indirect standardisation; observed / expected)
    by_dept = defaultdict(lambda: {"w": [0, 0], "o": [0, 0]})
    for r in named:
        side = "w" if r["gender"] == "Woman artist" else "o"
        by_dept[r["dept"]][side][0] += 1
        by_dept[r["dept"]][side][1] += r["onView"]
    observed = sum(v["w"][1] for v in by_dept.values())
    expected = sum(v["w"][0] * (v["o"][1] / v["o"][0]) for v in by_dept.values() if v["o"][0])
    stats["women_named"]["dept_adjusted"] = {
        "observed_on_view": observed,
        "expected_on_view_at_others_rate": round(expected, 1),
        "ratio": round(observed / expected, 3) if expected else None,
        "note": "observed / expected < 1 means women's works are shown less often than other named artists' works in the same departments",
    }

    OUT.write_text(json.dumps(stats, indent=1, ensure_ascii=False))
    print("women, dept-adjusted:", stats["women_named"])
    print(f"objects: {n:,}   on view: {k:,} ({k / n:.2%})   public-domain on view: {stats['public_domain_on_view']:.2%}")
    for key in ("gender", "gender_named_only", "region", "era", "department"):
        print(f"\n[{key}]")
        for r in stats[key]:
            print(f"  {r['group']:<40} n={r['n_sample']:>7,}  on view {r['share_on_view']:6.2%}  "
                  f"wall {r['share_of_wall']:6.1%}  storage {r['share_of_storage']:6.1%}")


if __name__ == "__main__":
    main()
