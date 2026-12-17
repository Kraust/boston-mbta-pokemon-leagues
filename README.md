# Boston Area Pokemon Leagues + MBTA Overlay

An interactive map and Google My Maps (KML/KMZ) export of **Northeast Pokemon Leagues** located within **2 miles of an active MBTA transit stop**, overlaid with all **180 active MBTA routes** and **324 Rail, Silver Line & Ferry stations**.

## Features
- **39 Pokemon League venues** filtered from the *Northeast Pokemon Leagues - 12/1/2026* map (out of 784 total Northeast venues) within 2.0 miles of an MBTA stop
- **All 180 active MBTA routes** from the official MBTA GTFS feed in official colors:
  - Subway & Light Rail (8 lines: Red, Mattapan, Orange, Blue, Green B/C/D/E)
  - Silver Line (6 routes: SL1–SL5, SLW)
  - Commuter Rail (14 lines)
  - Ferry (8 routes)
  - Bus Routes (144 routes)
- **Interactive web map (`index.html`)** with venue search, max-distance slider (`0.25–2.00 mi`), transit mode filters, toggleable MBTA layers, 2-mile radius ring, and Google Maps / MBTA Transit Directions links
- **Google My Maps KML/KMZ files** (`boston_mbta_pokemon_leagues.kmz`, `boston_mbta_pokemon_leagues.kml`, and 7 individual per-layer KMLs under `layers/`)

## Importing into Google My Maps
1. Open [Google My Maps](https://www.google.com/mymaps) and create a new map.
2. Either import `boston_mbta_pokemon_leagues.kmz` into a single layer, or create 7 layers and import each file from `layers/` for independent toggles.
