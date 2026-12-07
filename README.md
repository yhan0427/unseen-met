# Unseen Met ✦ 看不见的大都会

**Live:** https://yhan0427.github.io/unseen-met/

A tiny data toy about museum storage. Press a button and a pastel claw machine pulls a random public-domain artwork out of the Met's storage: a work that was **not on any gallery wall** the day the data were fetched. Below the machine, **Wall vs. Storage** shows who gets wall space by artist gender, region and era.

The site is static (HTML, CSS and plain JS), with no build step and no API key. It works on phones and has an English / 中文 toggle.

## Problem

Museums show a small slice of what they own. Visitors only see the slice, so they can't tell what is missing, or whether the slice is skewed toward certain artists, places or periods. Unseen Met makes the hidden part visible in two ways: one object at a time (the claw), and in aggregate (the charts).

## Key findings (Met open-access data, snapshot Nov 30, 2026)

| | |
|---|---|
| Objects in the open-access file | **503,480** |
| On view (has a gallery number) | **45,209 = 9.0%**, so about 91% are in storage |
| Public-domain objects on view | 11.8% |
| Share of named-artist objects by artists flagged as women | **5.2%** of storage, **3.7%** of the wall |
| Women's works on view, observed vs. expected at other named artists' rate *within the same department* | **371 vs. 360 (1.03×)** |
| On view, by department | Egyptian Art 73%, The Cloisters 49%, European Paintings 43% … Photographs 0.3%, **Drawings and Prints 0.05%** |
| On view, by era | before 1 CE **39%** … 1900–1949 1.4%, since 1950 **1.5%** |
| On view, by region | West Asia & N. Africa 42% (driven by Egyptian Art), Oceania 21%, Sub-Saharan Africa 17%, Europe 6.8%, East Asia 4.3%, North America 2.4% |

**In plain language:** fewer than 1 in 10 Met objects is on a wall. Women are under-represented on the wall (3.7% of named-artist wall space). But within any one department their works are shown about as often as other named artists' works. So the gap comes mostly from **what the museum collected** and **where it sits**: women's work is concentrated in prints, costume and photography, which are light-sensitive and rarely shown. Age matters as much as anything. Ancient objects (especially Egyptian) fill the galleries, while modern works on paper stay in drawers. These numbers describe who gets seen. On their own they do not prove curatorial bias.

## Data

| File | What it is | How it's made |
|---|---|---|
| `data/stats.json` | Wall-vs-storage shares by gender, region, era and department, with counts, share of wall, share of storage and 95% Wilson intervals, plus the department-adjusted women comparison | `scripts/census_stats.py` from the full CSV |
| `data/claw_pool.json` | Claw prizes: public-domain objects with an image and **no gallery number** at fetch time (≤ 4,000) | `scripts/build_data.py` from the API sample |
| `data/objects.json` | Every sampled API object, columnar (`fields` + `rows`) | `scripts/build_data.py` |
| `data/stats_sample.json` | The same breakdowns estimated from the API sample (design-weighted, stratified CIs), used as a cross-check | `scripts/build_data.py` |
| `data/sample_plan.json` | Seed, department frame sizes and the random order of sampled IDs | `scripts/fetch_met.py` |

Sources (both CC0):
- **Met Collection API**, `collectionapi.metmuseum.org/public/collection/v1` (`/objects`, `/objects/{id}`): live records with image URLs.
- **Met open-access CSV**, [`MetObjects.csv`](https://github.com/metmuseum/openaccess) (341 MB, not committed): every open-access object, including `Gallery Number`.

## Method

1. **Census for the charts.** `census_stats.py` reads every row of `MetObjects.csv` and classifies each object as follows.
   - **on view**: `Gallery Number` is non-empty.
   - **gender**: *Woman artist* if any constituent's gender is `Female`; *Other named artist* if there is an artist name but no flag; *No named artist* otherwise.
   - **region**: a coarse keyword mapping of artist nationality, then culture, then country, falling back to department (e.g. Egyptian Art → West Asia & North Africa).
   - **era**: from `Object Begin Date`.

   Because this is the whole open-access collection, the shares have no sampling error. The 95% Wilson intervals mostly flag small groups.
2. **Department-adjusted comparison.** For women artists the script uses indirect standardization: expected on view = Σ over departments of (women's objects in d) × (other named artists' on-view rate in d). Observed ÷ expected ≈ 1 means "same department, same odds".
3. **Stratified API sample for the claw.** `fetch_met.py` lists every object ID per department (19 departments, 503,587 IDs), shuffles each list with a fixed seed (`20261210`) and fetches up to 1,100 per department, round-robin. Any partial run is therefore still a simple random sample within every department. Raw JSON is cached in `data/raw/`, and re-running resumes. `build_data.py` weights each object by N_dept / n_dept. The sample's on-view estimate agrees with the census within its 95% CI (see `stats_sample.json`; 9.3%, 95% CI 7.6–11.3%, at n ≈ 3,200 vs. 9.0%). Sample CIs take the wider of a stratified interval (with each department's share smoothed, so departments with none or all on view still count) and a Wilson interval on the Kish effective n.
4. **Politeness.** The Met allows up to 80 req/s, but its firewall returned HTTP 403 at ~15 req/s. The fetcher defaults to 2 req/s with 2 threads and backs off exponentially on 403/429/5xx. In practice that is ~1 object/s, which is why the charts use the CSV.

## Limitations

- **"On view" is a snapshot.** It reflects one day (Nov 30, 2026 for the charts; the API fetch date for claw prizes). Works on paper rotate in and out, galleries close for renovation (e.g. Ancient West Asian Art shows 0.4%), and loans away count as storage. "Not on view" means "not on view that day", not "never shown".
- **Gender is sparse and one-sided.** The Met only records `Female`. *Other named artist* includes men and women the Met has not flagged, so the women's share is a lower bound. Gender is only meaningful for named artists (40% of objects have none).
- **Region is coarse.** Keyword matching on free-text nationality/culture, with department fallbacks, misses some objects; 5% are *Unknown*. Some fields describe where an object was found, not who made it.
- **Composition drives the totals.** Department (and light sensitivity) explains much of every gap, so raw rates shouldn't be read as curators' preferences. The department-adjusted ratio is the fairer gender comparison.
- **Open-access file ≠ everything.** It covers the objects the Met publishes (~500k), not every item it holds.
- The claw pool is a random sample from the API, re-filtered to public-domain works with images.

## How to run

```bash
python3 -m http.server 8000
```
Then open http://localhost:8000. Opening `index.html` directly won't work, because the page fetches JSON.

Rebuild the data (Python 3.9+, standard library only):

```bash
curl -L -o data/csv/MetObjects.csv https://media.githubusercontent.com/media/metmuseum/openaccess/master/MetObjects.csv
python3 scripts/census_stats.py      # data/stats.json (seconds)
python3 scripts/fetch_met.py         # API sample, resumable; --per-dept 200 for a quick run
python3 scripts/build_data.py        # data/objects.json, claw_pool.json, stats_sample.json
```

If you download a newer CSV, update `snapshot` in `census_stats.py`.

## Project layout

```
index.html          page
css/style.css       pastel claw-machine styles
js/app.js           claw animation, i18n, finding text
js/charts.js        dot + interval charts and the table view (plain SVG)
scripts/            data pipeline
data/               generated JSON (raw cache and CSV are gitignored)
```

A student prototype using the Met's open-access data. Not affiliated with The Metropolitan Museum of Art.
