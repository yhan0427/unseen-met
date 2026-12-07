"""Turn cached raw Met JSON into compact site data + summary statistics.

Outputs
  data/objects.json    every sampled object, columnar (one list per field)
  data/claw_pool.json  public-domain objects with an image that are NOT on view
                       (the claw machine's prize pool; a few thousand items)
  data/stats_sample.json  API-sample on-view vs storage shares by gender, region, era,
                       department, with weighted estimates and 95% CIs

Definitions
  on view   GalleryNumber is non-empty on the day the data were fetched.
  weights   stratified design: each object in department d carries
            w = N_d / n_d (department size / number sampled), so totals and
            shares describe the whole online collection, not the sample.
  CIs       the wider of two 95% intervals for the share on view in a group:
            (a) stratified normal: Var(p) = sum_d W_d^2 p~_d (1 - p~_d) / (n_d - 1) * fpc_d,
                with W_d = department d's share of the group's weighted size and
                p~_d = (k_d + 0.5) / (n_d + 1) so all-0 / all-1 strata still add variance;
            (b) Wilson on the Kish effective sample size.
"""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"

# --------------------------------------------------------------------------- #
# Region: a deliberately coarse, explainable mapping.
# Priority: artistNationality -> culture -> country -> department fallback.
# --------------------------------------------------------------------------- #
REGION_RULES = [
    ("North America", r"\b(american|united states|canad|new york|philadelphia|boston|native american|lakota|navajo|hopi|cree|cheyenne|haudenosaunee|inuit|tlingit)"),
    ("Latin America & Caribbean", r"\b(mexic|peru|bolivi|colombi|ecuador|guatemal|costa rica|panama|brazil|argentin|chile|venezuel|cuba|haiti|puerto ric|aztec|maya|inca|moche|nazca|olmec|teotihuacan|wari|chimu|paracas|mesoamerica|andean|caribbean|tolita|calima|quimbaya|nasca)"),
    ("East Asia", r"\b(chin|japan|korea|tibet|mongol|taiwan)"),
    ("South & Southeast Asia", r"\b(india|pakistan|nepal|bangladesh|sri lanka|ceylon|thai|cambodia|khmer|vietnam|indonesia|java|bali|burm|myanmar|lao|malay|philippin|mughal|deccan|rajput|kashmir|bengal|himalaya)"),
    ("West Asia & North Africa", r"\b(egypt|iran|persia|iraq|syria|turk|ottoman|anatolia|mesopotamia|assyria|babylon|sumer|akkad|elam|levant|israel|palestin|lebanon|jordan|arab|yemen|morocc|algeria|tunisia|libya|islamic|seljuq|safavid|timurid|mamluk|achaemenid|sasanian|parthian|urartian|phoenician|hittite|bactria|central asia|uzbek|afghan|caucas|armenia|georgia|azerbaijan)"),
    ("Oceania", r"\b(australia|new zealand|maori|papua|new guinea|melanes|polynes|micrones|hawai|fiji|samoa|tonga|solomon|vanuatu|marquesas|tahiti|asmat|sepik|caroline|marshall|torres)"),
    ("Sub-Saharan Africa", r"\b(niger|nigeria|ghana|mali|congo|cameroon|gabon|angola|ethiopia|kenya|tanzania|zimbabwe|zambia|benin|togo|burkina|ivory|c[oô]te d|guinea|sierra leone|liberia|senegal|south africa|sudan|madagascar|yoruba|igbo|edo\b|akan|asante|dogon|bamana|baule|dan\b|fang|kongo|kuba|luba|chokwe|songye|senufo|lobi|mende|zulu|xhosa|swahili|bwa|mossi|african)"),
    ("Europe", r"\b(french|france|british|english|england|scot|irish|wales|welsh|german|austria|italian|ital|rome|roman|greek|greece|etrusc|cypri|minoan|myc|spanish|spain|portug|dutch|netherland|flemish|flander|belgi|swiss|switzerl|swed|norw|danish|denmark|finn|russia|polish|poland|czech|bohemia|hungar|europe|venet|florent|byzant|celtic|frankish|visigoth|langobard|merovingian|carolingian|anglo|norman|gothic|romanesque|scandinav|baltic|ukrain|serbia|croat|roman(ia)?|bulgar)"),
]
DEPT_FALLBACK = {
    "Egyptian Art": "West Asia & North Africa",
    "Ancient West Asian Art": "West Asia & North Africa",
    "Islamic Art": "West Asia & North Africa",
    "Greek and Roman Art": "Europe",
    "Medieval Art": "Europe",
    "The Cloisters": "Europe",
    "European Paintings": "Europe",
    "European Sculpture and Decorative Arts": "Europe",
    "American Decorative Arts": "North America",
    "Asian Art": "East Asia",
    "The American Wing": "North America",  # most of the department; South Asia caught by rules above
}
REGION_ORDER = ["Europe", "North America", "East Asia", "South & Southeast Asia",
                "West Asia & North Africa", "Sub-Saharan Africa", "Latin America & Caribbean",
                "Oceania", "Unknown"]
COMPILED = [(name, re.compile(pat, re.I)) for name, pat in REGION_RULES]


def region_of(o):
    for field in ("artistNationality", "culture", "country"):
        text = (o.get(field) or "").strip()
        if not text:
            continue
        for name, rx in COMPILED:
            if rx.search(text):
                return name
    return DEPT_FALLBACK.get(o.get("department"), "Unknown")


ERA_BINS = [
    ("Before 1 CE", -10**9, 0),
    ("1–999", 1, 999),
    ("1000–1499", 1000, 1499),
    ("1500s", 1500, 1599),
    ("1600s", 1600, 1699),
    ("1700s", 1700, 1799),
    ("1800s", 1800, 1899),
    ("1900–1949", 1900, 1949),
    ("1950–today", 1950, 10**9),
]


def era_of(o):
    y = o.get("objectBeginDate")
    if not isinstance(y, int) or (y == 0 and not (o.get("objectDate") or "").strip()):
        return "Unknown"
    for name, lo, hi in ERA_BINS:
        if lo <= y <= hi:
            return name
    return "Unknown"


def gender_of(o):
    """The API only ever records 'Female' (blank otherwise), so we can say
    'identified woman artist' vs 'named artist, not flagged' vs 'no named artist'."""
    genders = [(c.get("gender") or "") for c in (o.get("constituents") or [])]
    if "Female" in (o.get("artistGender") or "") or "Female" in genders:
        return "Woman artist"
    if (o.get("artistDisplayName") or "").strip():
        return "Named artist (not flagged female)"
    return "No named artist"


def on_view(o):
    return bool((o.get("GalleryNumber") or "").strip())


# --------------------------------------------------------------------------- #
def stratified_share(rows):
    """rows: list of (dept, on_view_bool). Returns weighted share on view + CI.
    Uses department sample sizes/frame sizes from the global PLAN."""
    by_d = defaultdict(lambda: [0, 0])  # dept -> [n_in_group, n_on_view]
    for d, v in rows:
        by_d[d][0] += 1
        by_d[d][1] += int(v)
    est_total = 0.0
    est_on = 0.0
    parts = []
    for d, (n, k) in by_d.items():
        w = PLAN[d]["N"] / PLAN[d]["n"]
        est_total += n * w
        est_on += k * w
        parts.append((d, n, k, n * w))
    if est_total == 0:
        return None
    p = est_on / est_total
    # Stratified variance. A stratum with 0 or all objects on view would add
    # zero variance (and make the CI falsely narrow), so each stratum's p is
    # smoothed with +0.5/+1 (Jeffreys-style) before computing its variance.
    var = 0.0
    for d, n, k, size in parts:
        W = size / est_total
        pd = (k + 0.5) / (n + 1)
        fpc = 1 - PLAN[d]["n"] / PLAN[d]["N"]
        var += W * W * pd * (1 - pd) / max(n - 1, 1) * fpc
    se = math.sqrt(var)
    # Wilson interval on the Kish effective sample size. We report the wider
    # of the two intervals, so small or sparse groups never look too precise.
    ws = [PLAN[d]["N"] / PLAN[d]["n"] for d, _ in rows]
    n_eff = sum(ws) ** 2 / sum(w * w for w in ws)
    z = 1.96
    denom = 1 + z * z / n_eff
    centre = (p + z * z / (2 * n_eff)) / denom
    half = z * math.sqrt(p * (1 - p) / n_eff + z * z / (4 * n_eff ** 2)) / denom
    lo = min(centre - half, p - z * se)
    hi = max(centre + half, p + z * se)
    return {
        "n_sample": len(rows),
        "n_on_view_sample": sum(int(v) for _, v in rows),
        "est_objects": round(est_total),
        "est_on_view": round(est_on),
        "share_on_view": round(p, 4),
        "ci95": [round(max(0.0, lo), 4), round(min(1.0, hi), 4)],
    }


def breakdown(objs, key, order=None):
    groups = defaultdict(list)
    for o in objs:
        groups[o[key]].append((o["dept"], o["onView"]))
    out = []
    for g, rows in groups.items():
        s = stratified_share(rows)
        if s:
            out.append({"group": g, **s})
    if order:
        rank = {g: i for i, g in enumerate(order)}
        out.sort(key=lambda r: rank.get(r["group"], 999))
    else:
        out.sort(key=lambda r: -r["est_objects"])
    # share of the wall vs share of storage held by each group
    tot_on = sum(r["est_on_view"] for r in out) or 1
    tot_off = sum(r["est_objects"] - r["est_on_view"] for r in out) or 1
    for r in out:
        r["share_of_wall"] = round(r["est_on_view"] / tot_on, 4)
        r["share_of_storage"] = round((r["est_objects"] - r["est_on_view"]) / tot_off, 4)
    return out


def main():
    global PLAN
    plan = json.loads((OUT / "sample_plan.json").read_text())
    PLAN = {}
    objs = []
    missing = 0
    for did, info in plan["departments"].items():
        name = info["name"]
        got = []
        for oid in info["sampled_ids"]:
            f = RAW / f"{oid}.json"
            if not f.exists():
                continue
            o = json.loads(f.read_text())
            if o.get("_missing") or not o.get("objectID"):
                missing += 1
                continue
            got.append(o)
        if not got:
            continue
        PLAN[name] = {"N": info["N"], "n": len(got)}
        for o in got:
            objs.append({
                "id": o["objectID"],
                "dept": name,
                "title": (o.get("title") or "").strip(),
                "artist": (o.get("artistDisplayName") or "").strip(),
                "date": (o.get("objectDate") or "").strip(),
                "year": o.get("objectBeginDate"),
                "culture": (o.get("culture") or "").strip(),
                "nationality": (o.get("artistNationality") or "").strip(),
                "classification": (o.get("classification") or "").strip(),
                "medium": (o.get("medium") or "").strip()[:140],
                "pd": bool(o.get("isPublicDomain")),
                "img": o.get("primaryImageSmall") or "",
                "url": o.get("objectURL") or "",
                "gallery": (o.get("GalleryNumber") or "").strip(),
                "onView": on_view(o),
                "gender": gender_of(o),
                "region": region_of(o),
                "era": era_of(o),
                "accessionYear": str(o.get("accessionYear") or ""),
            })

    # ---- objects.json (columnar, compact) ----
    fields = ["id", "dept", "title", "artist", "date", "year", "culture", "nationality",
              "classification", "pd", "img", "url", "gallery", "onView", "gender", "region", "era"]
    (OUT / "objects.json").write_text(json.dumps(
        {"fields": fields, "rows": [[o[f] for f in fields] for o in objs]},
        ensure_ascii=False, separators=(",", ":")))

    # ---- claw_pool.json ----
    pool = [o for o in objs if o["pd"] and o["img"] and not o["onView"] and o["title"]]
    pool_size_full = len(pool)
    import random
    random.Random(7).shuffle(pool)
    pool = sorted(pool[:4000], key=lambda o: o["id"])  # keep the site download small
    keep = ["id", "title", "artist", "date", "culture", "dept", "medium", "img", "url", "accessionYear", "region", "gender"]
    (OUT / "claw_pool.json").write_text(json.dumps(
        {"fetched": plan["fetched_at"], "items": [{k: o[k] for k in keep} for o in pool]},
        ensure_ascii=False, separators=(",", ":")))

    # ---- stats.json ----
    overall = stratified_share([(o["dept"], o["onView"]) for o in objs])
    named = [o for o in objs if o["gender"] != "No named artist"]
    stats = {
        "snapshot_date": plan["fetched_at"],
        "sample": {
            "n_objects": len(objs),
            "n_missing_from_api": missing,
            "frame_size": sum(v["N"] for v in plan["departments"].values()),
            "per_dept_cap": plan["per_dept"],
            "seed": plan["seed"],
            "claw_pool_size": len(pool),
            "claw_eligible_in_sample": pool_size_full,
            "pd_with_image_share": round(sum(1 for o in objs if o["pd"] and o["img"]) / len(objs), 4),
        },
        "overall": overall,
        "gender": breakdown(objs, "gender", ["Woman artist", "Named artist (not flagged female)", "No named artist"]),
        "gender_named_only": breakdown(named, "gender", ["Woman artist", "Named artist (not flagged female)"]),
        "region": breakdown(objs, "region", REGION_ORDER),
        "era": breakdown(objs, "era", [b[0] for b in ERA_BINS] + ["Unknown"]),
        "department": breakdown(objs, "dept"),
        "notes": [
            "on view = GalleryNumber non-empty on snapshot_date",
            "estimates are weighted by N_dept/n_dept (stratified sample)",
            "the API flags only 'Female'; 'Named artist (not flagged female)' includes men and unflagged women",
            "region is a coarse keyword mapping of nationality/culture/country with a department fallback",
        ],
    }
    (OUT / "stats_sample.json").write_text(json.dumps(stats, indent=1, ensure_ascii=False))

    print(f"objects: {len(objs):,}  missing: {missing}  claw pool: {len(pool):,}")
    print(f"overall on view: {overall['share_on_view']:.2%}  CI {overall['ci95']}")
    for key in ("gender", "gender_named_only", "region", "era"):
        print(f"\n[{key}]")
        for r in stats[key]:
            print(f"  {r['group']:<36} n={r['n_sample']:>6}  on view {r['share_on_view']:6.2%}  "
                  f"CI [{r['ci95'][0]:.2%}, {r['ci95'][1]:.2%}]  wall {r['share_of_wall']:.1%}  storage {r['share_of_storage']:.1%}")


PLAN = {}
if __name__ == "__main__":
    main()
