# Updating the Map (Human & AI Agent Guide)

This guide explains how to refresh the **Boston Area Pokemon Leagues & Events Map (with MBTA Overlay)** and KML/KMZ files whenever **Jessi's Northeast Pokemon Leagues reference map** or the **MBTA GTFS transit feed** changes.

The update pipeline is fully automated in [`scripts/update_map.py`](scripts/update_map.py) and uses **only the Python 3 standard library** (no `pip install` or API keys required).

---

## Data Sources

| Source | Default URL | Notes |
| --- | --- | --- |
| **Jessi's Reference Map** (Google My Maps) | `https://www.google.com/maps/d/u/0/viewer?mid=1gWWDDJvzW5mNn_-5TIrMN7_XkUre9RQ` | Public Google My Map (*Northeast Pokemon Leagues*). If Jessi publishes a brand-new map instead of updating this one in place, pass the new URL or `mid` via `--map-url` / `--mid`. |
| **MBTA Transit Data** (Official Static GTFS) | `https://cdn.mbta.com/MBTA_GTFS.zip` | Official MBTA feed containing all routes, canonical shapes, stops, and stations. |
| **Play! Pokémon Events** (`pokedata.ovh`) | `https://www.pokedata.ovh/events/tocsv.php` | Community mirror of Play! Pokémon Event Locator listings (MA, RI, NH, CT) matched by official `League ID`. Baked into `index.html` as a snapshot and also live-refreshed in the browser on page load. |

---

## Automated Daily Refresh (GitHub Actions)

The workflow in [`.github/workflows/update-map.yml`](.github/workflows/update-map.yml) runs automatically **every day at 10:17 UTC** (~5:17 AM EST / 6:17 AM EDT):
- Runs a full `python3 scripts/update_map.py` refresh (Jessi's map + MBTA GTFS + `pokedata.ovh` events), falling back to `--events-only` if Google My Maps or MBTA GTFS transiently fails.
- Commits and pushes any changed HTML/KML/KMZ files to `main` and triggers a GitHub Pages rebuild (`POST /repos/{owner}/{repo}/pages/builds`).
- Can also be run manually anytime from GitHub's **Actions → Daily Map & Events Refresh → Run workflow** (choosing `full` or `events-only`).

---

## Quick Update (Manual)

### 1. Run the update script

From the repository root:

```bash
# Refresh using the existing Google My Map ID + latest MBTA GTFS + pokedata.ovh events:
python3 scripts/update_map.py

# Fast refresh of ONLY the baked-in upcoming events snapshot (no GTFS/My Maps download):
python3 scripts/update_map.py --events-only
```

If Jessi published a **new** Google My Maps link (different `mid=` parameter):

```bash
python3 scripts/update_map.py --map-url "https://www.google.com/maps/d/u/0/viewer?mid=NEW_MAP_ID_HERE"
```

If you also want to make the new `mid` the default for future runs, update `DEFAULT_MID` near the top of `scripts/update_map.py` (and the source URL table above).

### 2. Optional flags

| Flag | Default | Purpose |
| --- | --- | --- |
| `--map-url URL` | *(none)* | Full Google My Maps URL (automatically extracts `mid=...`) |
| `--mid ID` | `1gWWDDJvzW5mNn_-5TIrMN7_XkUre9RQ` | Google My Maps ID |
| `--radius-miles N` | `2.0` | MBTA-accessible threshold in statute miles from any active MBTA stop |
| `--area-miles N` | `60.0` | Greater Boston regional radius in statute miles from downtown Boston |
| `--gtfs-url URL` | `https://cdn.mbta.com/MBTA_GTFS.zip` | Override MBTA GTFS download URL |
| `--viewer-html PATH` | *(download)* | Use a locally downloaded Google My Maps viewer HTML file |
| `--gtfs-zip PATH` | *(download)* | Use a locally downloaded `MBTA_GTFS.zip` file |
| `--events-csv PATH` | *(download)* | Use a locally downloaded `pokedata.ovh` semicolon-delimited CSV file |
| `--events-url URL` | `https://www.pokedata.ovh/events/tocsv.php` | Override `pokedata.ovh` events CSV endpoint |
| `--events-only` | `false` | Refresh only the embedded events in `index.html` / `boston_mbta_pokemon_leagues.html` |
| `--skip-events` | `false` | Skip downloading upcoming events during a full map refresh |

### 3. Review & test locally

`scripts/update_map.py` automatically regenerates and validates all outputs:
- `index.html` and `boston_mbta_pokemon_leagues.html` (identical interactive Leaflet maps)
- `boston_mbta_pokemon_leagues.kmz` and `boston_mbta_pokemon_leagues.kml` (combined Google My Maps files)
- `layers/01_pokemon_leagues_within_2mi_mbta.kml` through `layers/08_pokemon_leagues_greater_boston_beyond_2mi.kml`

Check what changed and preview the map in your browser:

```bash
git status
git diff --stat
open index.html   # macOS (or open index.html in any browser)
```

Verify in the browser:
- Map tiles load cleanly (Esri Light Gray / Street / Dark / OSM — **no API key warnings**).
- All MBTA route layers render in official colors and toggle properly.
- Clicking a venue opens its popup with address, contact info, nearest MBTA stop, and working Google Maps / MBTA Directions links.

### 4. Commit and publish to GitHub Pages

```bash
git add index.html boston_mbta_pokemon_leagues.html boston_mbta_pokemon_leagues.kmz boston_mbta_pokemon_leagues.kml layers/
# Also `git add scripts/update_map.py UPDATING.md README.md` if you updated DEFAULT_MID or docs
git commit -m "Update Pokemon Leagues and MBTA data (YYYY-MM-DD)"
git push origin main
```

GitHub Pages automatically redeploys `https://kraust.github.io/boston-mbta-pokemon-leagues/` within ~1–2 minutes.

---

## Step-by-Step Instructions for AI Models / Agents

If you are an AI agent asked to update this repository:

1. **Confirm the reference map URL:** Check whether the user provided a new Google My Maps URL (`mid=...`) or wants to refresh from `DEFAULT_MID` in `scripts/update_map.py`.
2. **Run the updater:** Execute `python3 scripts/update_map.py` (with `--map-url "<URL>"` if a new map URL was provided). If network access requires elevated/unsandboxed execution, download the viewer HTML and `MBTA_GTFS.zip` first and pass `--viewer-html` and `--gtfs-zip` to run processing locally.
3. **Check for ungeocoded MA/RI venues (optional sanity check):** If the venue count drops unexpectedly, inspect the KML export (`https://www.google.com/maps/d/kml?mid=<MID>&forcekml=1`) to verify no Massachusetts or Rhode Island venues failed geocoding inside Google My Maps.
4. **Update `DEFAULT_MID` if the map ID changed:** If Jessi created a new map ID, update `DEFAULT_MID` in `scripts/update_map.py` and the URL in `UPDATING.md` / `README.md`.
5. **Confirm automated validation passed:** `scripts/update_map.py` asserts:
   - Valid KML XML & KMZ structure
   - Google My Maps hard limits: `<= 10` folders, `<= 2,000` placemarks per layer, `< 5 MB` per file
   - Embedded `MAP_DATA` JSON parses cleanly in `index.html` and `boston_mbta_pokemon_leagues.html`
   - No `cartocdn.com` tile URLs (CARTO requires an API key)
6. **Report the diff to the user** (old vs. new venue count, added/removed stores if any) and push to `origin main`.

---

## Repository Architecture & Important Technical Notes

| File / Folder | Purpose |
| --- | --- |
| `scripts/update_map.py` | End-to-end updater: downloads sources, filters venues, simplifies GTFS shapes, writes KML/KMZ & HTML, validates outputs |
| `templates/map_template.html` | HTML/CSS/JS template for the Leaflet web map (`__MAP_DATA_JSON__` placeholder) |
| `index.html` | Published GitHub Pages map (generated from `templates/map_template.html`) |
| `boston_mbta_pokemon_leagues.html` | Identical copy of `index.html` for standalone download |
| `boston_mbta_pokemon_leagues.kmz` / `.kml` | All-in-one Google My Maps import file (8 folders, ~586 features) |
| `layers/*.kml` | Individual per-layer KML files for separate toggleable layers in Google My Maps |

### Key Implementation Details (Don't Break These!)

1. **Why we parse Google My Maps Viewer HTML (`var _pageData`) instead of `kml?forcekml=1`:**
   Jessi's map is imported from an Excel spreadsheet (`.xlsx`). Google My Maps' KML export omits `<Point>` coordinates for spreadsheet-imported maps and only outputs raw `<address>` text. The viewer HTML embeds Google's pre-geocoded `[lat, lng]` coordinates inside `var _pageData`.
2. **How MBTA routes are filtered:**
   - Excludes temporary/hidden routes (`listed_route == '1'` or `route_desc == 'Rail Replacement Bus'`).
   - Uses `canonical_route_pattern == '1'` where available (Subway & Commuter Rail), falling back to `route_pattern_typicality == '1'` (then `1–4`) for Silver Line, Ferry, and Bus routes.
   - Polylines are simplified with Ramer-Douglas-Peucker (`0.00012°` for Rail/Ferry, `0.00022°` for Bus) to keep KML/KMZ and HTML files compact and fast.
3. **Basemap tiles (Do NOT use CARTO):**
   `basemaps.cartocdn.com` returns an "API key required" watermark tile. Keep keyless tiles in `templates/map_template.html` (currently Esri World Light Gray + Reference, Esri World Street Map, Esri World Dark Gray + Reference, and OpenStreetMap).
4. **Leaflet custom panes & renderers:**
   Keep explicit per-pane renderers (`L.canvas({ pane: 'busPane' })`, `L.svg({ pane: 'subwayPane' })`, etc.) and do **not** enable `preferCanvas: true` on `L.map(...)`, or rail routes will fall back to the default `overlayPane` and draw underneath bus routes.
5. **Google My Maps limits:**
   Every KML/KMZ file must remain under **5 MB**, **<= 10 layers**, and **<= 2,000 features per layer**. Bus stops (~7,300) are used for the 2-mile distance filter but are intentionally omitted as pins from the station layer; only consolidated Rail, Silver Line, and Ferry stations (~324) are plotted as station pins.

---

## Troubleshooting

- **`Could not find var _pageData in Google My Maps viewer HTML`**:
  The Google My Map may have been set to private or deleted, or Google returned a consent/rate-limit page. Open the URL in a browser to confirm it is publicly viewable, save the page HTML, and run with `--viewer-html /path/to/saved.html`.
- **`Parsed _pageData but found 0 geocoded venues`**:
  Google occasionally shifts internal array indices in `_pageData`. Inspect the JSON inside `var _pageData = "..."` in the viewer HTML and update `parse_google_mymaps_viewer()` in `scripts/update_map.py`.
- **MBTA GTFS download fails**:
  Verify the current static GTFS archive URL at [https://www.mbta.com/developers/gtfs](https://www.mbta.com/developers/gtfs) and pass it via `--gtfs-url` (or download manually and pass `--gtfs-zip`).
