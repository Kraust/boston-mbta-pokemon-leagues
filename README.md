# Boston Area Pokemon Leagues + MBTA Overlay

**Live Map:** [https://kraust.github.io/boston-mbta-pokemon-leagues/](https://kraust.github.io/boston-mbta-pokemon-leagues/)

An interactive map and Google My Maps (KML/KMZ) export of **Jessi's Northeast Pokemon Leagues** reference map filtered to venues within **2 miles of an active MBTA transit stop**, overlaid with all **180 active MBTA routes** and **324 Rail, Silver Line & Ferry stations**.

## Features
- **39 Pokemon League venues** filtered from [Jessi's Northeast Pokemon Leagues map](https://www.google.com/maps/d/u/0/viewer?mid=1gWWDDJvzW5mNn_-5TIrMN7_XkUre9RQ) (out of 784 total Northeast venues) within 2.0 miles of an MBTA stop
- **All 180 active MBTA routes** from the official [MBTA GTFS feed](https://cdn.mbta.com/MBTA_GTFS.zip) in official colors:
  - Subway & Light Rail (8 lines: Red, Mattapan, Orange, Blue, Green B/C/D/E)
  - Silver Line (6 routes: SL1–SL5, SLW)
  - Commuter Rail (14 lines)
  - Ferry (8 routes)
  - Bus Routes (144 routes)
- **Interactive web map (`index.html`)** with venue search, max-distance slider (`0.25–2.00 mi`), transit mode filters, toggleable MBTA layers, 2-mile radius ring, keyless Esri/OSM basemaps, and Google Maps / MBTA Transit Directions links
- **Google My Maps KML/KMZ files** (`boston_mbta_pokemon_leagues.kmz`, `boston_mbta_pokemon_leagues.kml`, and 7 individual per-layer KMLs under `layers/`)

## Importing into Google My Maps
1. Open [Google My Maps](https://www.google.com/mymaps) and create a new map.
2. Either import `boston_mbta_pokemon_leagues.kmz` into a single layer, or create 7 layers and import each file from `layers/` for independent toggles.

## Updating the Map
To refresh the map from Jessi's reference map and the latest MBTA GTFS data:

```bash
python3 scripts/update_map.py
# Or if Jessi published a new map URL:
python3 scripts/update_map.py --map-url "https://www.google.com/maps/d/u/0/viewer?mid=NEW_MAP_ID"
```

See **[UPDATING.md](UPDATING.md)** for full human & AI agent update instructions, architecture notes, and troubleshooting.
