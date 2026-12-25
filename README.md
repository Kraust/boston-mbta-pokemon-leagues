# Boston Area Pokemon Leagues & Events Map (with MBTA Overlay)

**Live Map:** [https://kraust.github.io/boston-mbta-pokemon-leagues/](https://kraust.github.io/boston-mbta-pokemon-leagues/)

An interactive map and Google My Maps (KML/KMZ) export of **Greater Boston / MBTA Region Pokemon Leagues** from **Jessi's Northeast Pokemon Leagues** reference map (within **60 miles of downtown Boston**, covering both MBTA-accessible and unrestricted regional venues), with **upcoming Play! Pokémon events** and all **180 active MBTA routes** and **324 Rail, Silver Line & Ferry stations** overlaid.

## Features
- **82 Greater Boston Pokemon League venues** filtered from [Jessi's Northeast Pokemon Leagues map](https://www.google.com/maps/d/u/0/viewer?mid=1gWWDDJvzW5mNn_-5TIrMN7_XkUre9RQ) (out of 784 total Northeast venues) within 60 miles of Boston — **39 within 2.0 miles of an MBTA stop** and **43 additional regional venues** across Eastern/Central MA, RI, Southern NH, and border CT
- **Unrestricted by default, with optional MBTA filtering**: browse all Greater Boston venues out of the box, or toggle **MBTA-accessible only** to restrict by max distance (`0.25–5.00 mi`) and/or transit mode (`Subway`, `Silver Line`, `Commuter Rail`, `Bus`, `Ferry`)
- **All 180 active MBTA routes** from the official [MBTA GTFS feed](https://cdn.mbta.com/MBTA_GTFS.zip) in official colors:
  - Subway & Light Rail (8 lines: Red, Mattapan, Orange, Blue, Green B/C/D/E)
  - Silver Line (6 routes: SL1–SL5, SLW)
  - Commuter Rail (14 lines)
  - Ferry (8 routes)
  - Bus Routes (144 routes)
- **Interactive web map (`index.html`)** with venue search, **MBTA-accessible only** toggle & max-distance slider (`0.25–5.00 mi`), transit mode filters, **upcoming Play! Pokémon events overlay** (live-refreshed from [pokedata.ovh](https://www.pokedata.ovh/events/) with baked-in fallback) filterable by **Game (`TCG`/`VGC`/`GO`)**, **Event Type (`Prerelease`/`Cup`/`Challenge`/`League`)**, and **Date Window (`7d`/`14d`/`30d`)**, toggleable MBTA layers, MBTA radius ring, keyless Esri/OSM basemaps, and Google Maps / MBTA Transit / Event Locator links
- **Google My Maps KML/KMZ files** (`boston_mbta_pokemon_leagues.kmz`, `boston_mbta_pokemon_leagues.kml`, and 8 individual per-layer KMLs under `layers/`)

## URL Query Parameters (Shareable Links)
The map automatically syncs your active filters to the URL (or click **Copy Link** in the sidebar). Supported parameters:

| Parameter | Aliases | Values / Example |
| --- | --- | --- |
| `mbta` | — | `1` / `true` to restrict to MBTA distance, `0` / `false` for unrestricted Greater Boston (default) |
| `mode` | — | `all`, `subway`, `silver`, `cr`, `bus`, `ferry` (e.g., `?mode=subway`; implies MBTA filter unless `dist=any`) |
| `dist` | `distance`, `radius`, `maxDist` | Max MBTA distance in miles from `0.25` to `5.00` (e.g., `?dist=0.25`, `?dist=2`), or `any` for unrestricted |
| `game` | `games` | Comma-separated subset of `tcg,vgc,go` (e.g., `?game=tcg,vgc`) |
| `event` | `events`, `type`, `types`, `category` | Comma-separated subset of `prerelease,cup,challenge,league` (e.g., `?event=cup,challenge`) |
| `window` | `days`, `range` | Upcoming date window: `7`, `14`, `30`, or `all` (e.g., `?window=30`) |
| `q` | `search` | Filter text by store name, city, address, route, or event title (e.g., `?q=cambridge`) |
| `layers` | — | Comma-separated subset of `subway,cr,sl,ferry,bus,stations,ring`, or `none` |
| `basemap` | `base`, `theme` | `light`, `street`, `dark`, `osm` |
| `venue` | `store`, `league` | Pre-select & zoom to a venue by League ID or name (e.g., `?venue=pandemonium`) |
| `lat`, `lng`, `z` | `zoom` | Custom initial viewport (e.g., `?lat=42.36&lng=-71.06&z=13`) |
| `sidebar` | — | `0` / `false` / `collapsed` to start with the sidebar collapsed |

Example: [`?mode=subway&dist=0.25&layers=subway,stations`](https://kraust.github.io/boston-mbta-pokemon-leagues/?mode=subway&dist=0.25&layers=subway,stations)

## Importing into Google My Maps
1. Open [Google My Maps](https://www.google.com/mymaps) and create a new map.
2. Either import `boston_mbta_pokemon_leagues.kmz` into a single layer, or create 8 layers and import each file from `layers/` for independent toggles.

## Updating the Map
A GitHub Actions workflow (`.github/workflows/update-map.yml`) runs **daily at 10:17 UTC** (~5–6 AM ET) to automatically refresh venues, MBTA GTFS routes, and the baked-in `pokedata.ovh` events snapshot (and can also be triggered manually from the **Actions** tab).

To refresh locally from Jessi's reference map, MBTA GTFS, and `pokedata.ovh`:

```bash
python3 scripts/update_map.py
# Refresh only the baked-in upcoming events snapshot from pokedata.ovh:
python3 scripts/update_map.py --events-only
# Or if Jessi published a new map URL:
python3 scripts/update_map.py --map-url "https://www.google.com/maps/d/u/0/viewer?mid=NEW_MAP_ID"
```

See **[UPDATING.md](UPDATING.md)** for full human & AI agent update instructions, architecture notes, and troubleshooting.
