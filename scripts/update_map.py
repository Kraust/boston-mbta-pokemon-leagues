#!/usr/bin/env python3
"""
Update the Boston Area Pokemon Leagues & Events Map (with MBTA Overlay) and KML/KMZ files
from Jessi's Northeast Pokemon Leagues Google My Map and the official MBTA GTFS feed.

Uses only the Python 3 standard library (no external packages required).

Examples:
    # Standard refresh using the default Google My Map ID and latest MBTA GTFS:
    python3 scripts/update_map.py

    # Update using a new Google My Maps URL or map ID (mid):
    python3 scripts/update_map.py --map-url "https://www.google.com/maps/d/u/0/viewer?mid=NEW_MAP_ID"
    python3 scripts/update_map.py --mid NEW_MAP_ID

    # Refresh ONLY upcoming Play! Pokemon events from pokedata.ovh (fast, keeps existing venues & MBTA data):
    python3 scripts/update_map.py --events-only

    # Use local cached files (offline / testing):
    python3 scripts/update_map.py --viewer-html /path/to/viewer.html --gtfs-zip /path/to/MBTA_GTFS.zip --events-csv /path/to/events.csv
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html as html_lib
import io
import json
import math
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

DEFAULT_MID = "1gWWDDJvzW5mNn_-5TIrMN7_XkUre9RQ"
DEFAULT_GTFS_URL = "https://cdn.mbta.com/MBTA_GTFS.zip"
DEFAULT_EVENTS_URL = "https://www.pokedata.ovh/events/tocsv.php"
BOSTON_CENTER = (42.3554, -71.0655)  # Boston Common
DEFAULT_AREA_RADIUS_MILES = 60.0
POKEDATA_STATES = ["Massachusetts", "Rhode Island", "New Hampshire", "Connecticut"]
KML_NS = "http://www.opengis.net/kml/2.2"
ET.register_namespace("", KML_NS)

REPO_ROOT = Path(__file__).resolve().parent.parent
LAYERS_DIR = REPO_ROOT / "layers"
TEMPLATE_PATH = REPO_ROOT / "templates" / "map_template.html"


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.7613  # Earth radius in statute miles
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def rdp_simplify(pts, eps_deg: float):
    """Iterative Ramer-Douglas-Peucker polyline simplification on [(lat, lng), ...]."""
    if len(pts) <= 2:
        return pts
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    eps2 = eps_deg * eps_deg
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        x1, y1 = pts[i]
        x2, y2 = pts[j]
        dx, dy = x2 - x1, y2 - y1
        seg_len2 = dx * dx + dy * dy
        max_d2 = -1.0
        idx = -1
        for k in range(i + 1, j):
            xk, yk = pts[k]
            if seg_len2 == 0.0:
                d2 = (xk - x1) ** 2 + (yk - y1) ** 2
            else:
                t = ((xk - x1) * dx + (yk - y1) * dy) / seg_len2
                if t < 0.0:
                    px, py = x1, y1
                elif t > 1.0:
                    px, py = x2, y2
                else:
                    px, py = x1 + t * dx, y1 + t * dy
                d2 = (xk - px) ** 2 + (yk - py) ** 2
            if d2 > max_d2:
                max_d2 = d2
                idx = k
        if max_d2 > eps2 and idx != -1:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(pts, keep) if k]


def hex_to_kml_color(hex_rgb: str, alpha: str = "ff") -> str:
    """Convert RRGGBB hex to KML AABBGGRR."""
    h = hex_rgb.lstrip("#").upper()
    if len(h) != 6:
        h = "0288D1"
    return f"{alpha.lower()}{h[4:6].lower()}{h[2:4].lower()}{h[0:2].lower()}"


def extract_mid(map_url: str | None, mid: str) -> str:
    if not map_url:
        return mid
    parsed = urllib.parse.urlparse(map_url)
    qs = urllib.parse.parse_qs(parsed.query)
    if "mid" in qs and qs["mid"]:
        return qs["mid"][0]
    raise ValueError(f"Could not find 'mid=' query parameter in URL: {map_url}")


def download_file(url: str, dest: Path) -> None:
    print(f"Downloading {url} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
    print(f"  Saved {dest.stat().st_size:,} bytes -> {dest}")


def parse_google_mymaps_viewer(viewer_html_path: Path):
    """
    Extract all geocoded placemarks from Google My Maps viewer HTML (`var _pageData`).

    Why viewer HTML instead of `kml?forcekml=1`?
    When a Google My Map is imported from a spreadsheet (e.g. `.xlsx`), the KML export
    only includes `<address>` strings without `<Point>` coordinates. The viewer page
    embeds Google's pre-geocoded `[lat, lng]` coordinates inside `var _pageData`.
    """
    raw_html = viewer_html_path.read_text(encoding="utf-8")
    m = re.search(r'var _pageData = "(.*?)";', raw_html)
    if not m:
        raise RuntimeError(
            "Could not find `var _pageData` in Google My Maps viewer HTML. "
            "Verify the map is publicly viewable (Anyone with the link can view)."
        )
    page_data = json.loads(json.loads('"' + m.group(1) + '"'))

    map_title = ""
    try:
        map_title = str(page_data[1][2] or "")
    except Exception:
        pass

    # Extract features from all layers in page_data[1][6]
    venues = []
    layers = page_data[1][6]
    for layer in layers:
        layer_groups = layer[12] if len(layer) > 12 and isinstance(layer[12], list) else []
        for grp in layer_groups:
            if not (isinstance(grp, list) and len(grp) > 13 and isinstance(grp[13], list)):
                continue
            for feat_list in grp[13]:
                if not isinstance(feat_list, list):
                    continue
                for feat in feat_list:
                    try:
                        fid = str(feat[0])
                        lat, lng = feat[1][0][0]
                        if not (isinstance(lat, (int, float)) and isinstance(lng, (int, float))):
                            continue
                        name = ""
                        if feat[5] and feat[5][0] and feat[5][0][1]:
                            name = str(feat[5][0][1][0] or "")
                        fields = {}
                        if len(feat[5]) > 3 and feat[5][3]:
                            for item in feat[5][3]:
                                k = item[0]
                                vals = item[1]
                                v = next((x for x in vals if x is not None), "")
                                fields[k] = str(v)
                        venues.append(
                            {
                                "id": fid,
                                "name": name,
                                "lat": round(float(lat), 6),
                                "lng": round(float(lng), 6),
                                "fields": fields,
                            }
                        )
                    except (IndexError, TypeError, ValueError):
                        continue

    if not venues:
        raise RuntimeError(
            "Parsed `_pageData` but found 0 geocoded venues. "
            "Google My Maps may have changed its internal `_pageData` array layout."
        )
    return map_title, venues


def load_mbta_gtfs(gtfs_zip_path: Path):
    """Load active listed MBTA routes, canonical shapes, active stops, and rail/ferry stations."""
    zf = zipfile.ZipFile(gtfs_zip_path)

    def read_csv(name):
        with zf.open(name) as f:
            return list(csv.DictReader(io.TextIOWrapper(f, "utf-8")))

    # 1. Active listed routes (exclude unlisted & temporary rail replacement shuttles)
    routes = {}
    for r in read_csv("routes.txt"):
        if r.get("listed_route") == "1" or r.get("route_desc") == "Rail Replacement Bus":
            continue
        rt = r["route_type"]
        if rt in ("0", "1"):
            mode = "Subway"
        elif rt == "2":
            mode = "Commuter Rail"
        elif rt == "4":
            mode = "Ferry"
        elif r["route_color"].upper() == "7C878E" or r["route_short_name"].startswith("SL"):
            mode = "Silver Line"
        else:
            mode = "Bus"
        color = r["route_color"].upper() or "FFC72C"
        display_color = "E0A100" if (mode == "Bus" and color == "FFC72C") else color
        label = r["route_short_name"] or r["route_long_name"]
        full_name = (
            f"Route {r['route_short_name']}: {r['route_long_name']}"
            if r["route_short_name"]
            and r["route_long_name"]
            and r["route_short_name"] not in r["route_long_name"]
            else (r["route_long_name"] or r["route_short_name"])
        )
        routes[r["route_id"]] = {
            "route_id": r["route_id"],
            "short_name": r["route_short_name"],
            "long_name": r["route_long_name"],
            "label": label,
            "full_name": full_name,
            "desc": r["route_desc"],
            "mode": mode,
            "color": color,
            "display_color": display_color,
            "sort_order": int(r["route_sort_order"] or 999999),
        }

    # 2. Trips -> (route_id, shape_id)
    trip_info = {}
    route_fallback_shapes = defaultdict(list)
    with zf.open("trips.txt") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, "utf-8")):
            rid = row["route_id"]
            if rid in routes:
                sid = row["shape_id"]
                trip_info[row["trip_id"]] = (rid, sid)
                if sid and len(route_fallback_shapes[rid]) < 2 and sid not in route_fallback_shapes[rid]:
                    route_fallback_shapes[rid].append(sid)

    # 3. Canonical / primary shapes per route
    rp_by_route = defaultdict(list)
    for rp in read_csv("route_patterns.txt"):
        if rp["route_id"] in routes:
            rp_by_route[rp["route_id"]].append(rp)

    route_shape_ids = {}
    for rid in routes:
        pats = rp_by_route[rid]
        canon = [p for p in pats if p.get("canonical_route_pattern") == "1"]
        if canon:
            chosen = canon
        else:
            t1 = [p for p in pats if p.get("route_pattern_typicality") == "1"]
            chosen = (
                t1
                if t1
                else [p for p in pats if p.get("route_pattern_typicality") in ("1", "2", "3", "4")]
            )
        sids = []
        for p in chosen:
            tid = p["representative_trip_id"]
            if tid in trip_info and trip_info[tid][1]:
                sid = trip_info[tid][1]
                if sid not in sids:
                    sids.append(sid)
        route_shape_ids[rid] = sids or route_fallback_shapes[rid]

    # 4. Load & simplify shape geometries
    needed_shapes = {sid for sids in route_shape_ids.values() for sid in sids}
    raw_shapes = defaultdict(list)
    with zf.open("shapes.txt") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, "utf-8")):
            sid = row["shape_id"]
            if sid in needed_shapes:
                raw_shapes[sid].append(
                    (
                        int(row["shape_pt_sequence"]),
                        float(row["shape_pt_lat"]),
                        float(row["shape_pt_lon"]),
                    )
                )

    simplified_shapes = {}
    for rid, sids in route_shape_ids.items():
        eps = 0.00022 if routes[rid]["mode"] == "Bus" else 0.00012
        lines = []
        for sid in sids:
            pts_sorted = [
                (lat, lng) for _, lat, lng in sorted(raw_shapes[sid], key=lambda x: x[0])
            ]
            if len(pts_sorted) < 2:
                continue
            simp = rdp_simplify(pts_sorted, eps)
            lines.append([(round(lat, 5), round(lng, 5)) for lat, lng in simp])
        simplified_shapes[rid] = lines

    # 5. Active stops across all trips of listed routes
    stops_raw = {}
    for s in read_csv("stops.txt"):
        if s["stop_lat"] and s["stop_lon"]:
            stops_raw[s["stop_id"]] = {
                "stop_id": s["stop_id"],
                "stop_name": s["stop_name"],
                "lat": float(s["stop_lat"]),
                "lng": float(s["stop_lon"]),
                "parent_station": s.get("parent_station", ""),
            }

    stop_routes = defaultdict(set)
    with zf.open("stop_times.txt") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, "utf-8")):
            tid = row["trip_id"]
            if tid in trip_info:
                stop_routes[row["stop_id"]].add(trip_info[tid][0])

    active_stops = []
    for sid, rids in stop_routes.items():
        if sid not in stops_raw:
            continue
        s = stops_raw[sid]
        active_stops.append(
            {
                "stop_id": sid,
                "stop_name": s["stop_name"],
                "parent_station": s["parent_station"],
                "lat": s["lat"],
                "lng": s["lng"],
                "modes": {routes[rid]["mode"] for rid in rids},
                "route_ids": rids,
                "route_labels": sorted({routes[rid]["label"] for rid in rids}),
            }
        )

    # 6. Consolidated Rail, Silver Line, and Ferry stations (deduplicated by parent_station)
    non_bus_modes = {"Subway", "Silver Line", "Commuter Rail", "Ferry"}
    station_groups = defaultdict(lambda: {"route_ids": set(), "modes": set(), "stops": []})
    for s in active_stops:
        nb_rids = {rid for rid in s["route_ids"] if routes[rid]["mode"] in non_bus_modes}
        if not nb_rids:
            continue
        key = s["parent_station"] or s["stop_id"]
        g = station_groups[key]
        g["route_ids"].update(nb_rids)
        for rid in nb_rids:
            g["modes"].add(routes[rid]["mode"])
        g["stops"].append(s)

    stations = []
    for key, g in station_groups.items():
        if key in stops_raw:
            base = stops_raw[key]
            lat, lng, name = base["lat"], base["lng"], base["stop_name"]
        else:
            lat = sum(x["lat"] for x in g["stops"]) / len(g["stops"])
            lng = sum(x["lng"] for x in g["stops"]) / len(g["stops"])
            name = g["stops"][0]["stop_name"]
        rids_sorted = sorted(g["route_ids"], key=lambda rid: routes[rid]["sort_order"])
        stations.append(
            {
                "id": key,
                "name": name,
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "modes": sorted(g["modes"]),
                "routes": [routes[rid]["long_name"] or routes[rid]["label"] for rid in rids_sorted],
                "color": routes[rids_sorted[0]]["display_color"],
            }
        )
    stations.sort(key=lambda x: x["name"])

    routes_list = [
        {**routes[rid], "lines": simplified_shapes[rid]}
        for rid in sorted(routes, key=lambda x: routes[x]["sort_order"])
        if simplified_shapes[rid]
    ]
    return routes, routes_list, active_stops, stations


def filter_venues(
    venues,
    active_stops,
    stations,
    radius_miles: float,
    area_radius_miles: float = DEFAULT_AREA_RADIUS_MILES,
):
    mbta_min_lat = min(s["lat"] for s in active_stops) - (radius_miles / 55.0)
    mbta_max_lat = max(s["lat"] for s in active_stops) + (radius_miles / 55.0)
    mbta_min_lng = min(s["lng"] for s in active_stops) - (radius_miles / 40.0)
    mbta_max_lng = max(s["lng"] for s in active_stops) + (radius_miles / 40.0)

    matched = []
    for v in venues:
        dist_boston = haversine_miles(BOSTON_CENTER[0], BOSTON_CENTER[1], v["lat"], v["lng"])
        in_area = dist_boston <= area_radius_miles
        in_mbta_bbox = (
            mbta_min_lat <= v["lat"] <= mbta_max_lat
            and mbta_min_lng <= v["lng"] <= mbta_max_lng
        )
        if not in_area and not in_mbta_bbox:
            continue

        best_dist = 9999.0
        best_stop = None
        best_by_mode = {}
        for s in active_stops:
            d = haversine_miles(v["lat"], v["lng"], s["lat"], s["lng"])
            if d < best_dist:
                best_dist = d
                best_stop = s
            for mode in s["modes"]:
                if mode not in best_by_mode or d < best_by_mode[mode][0]:
                    best_by_mode[mode] = (d, s)

        mbta_accessible = best_dist <= radius_miles and best_stop is not None
        if not in_area and not mbta_accessible:
            continue
        if best_stop is None:
            continue

        nearest_rail = None
        for st in stations:
            d = haversine_miles(v["lat"], v["lng"], st["lat"], st["lng"])
            if nearest_rail is None or d < nearest_rail[0]:
                nearest_rail = (d, st)

        rec = dict(v)
        rec["dist_boston"] = round(dist_boston, 2)
        rec["mbta_accessible"] = mbta_accessible
        rec["nearest_dist"] = round(best_dist, 2)
        rec["nearest_stop"] = best_stop["stop_name"]
        rec["nearest_modes"] = sorted(best_stop["modes"])
        rec["nearest_routes"] = best_stop["route_labels"]
        rec["all_modes_within_2mi"] = sorted(
            [m for m, (d, _) in best_by_mode.items() if d <= radius_miles]
        )
        rec["nearest_by_mode"] = {
            m: {
                "dist": round(d, 2),
                "stop": st_obj["stop_name"],
                "routes": st_obj["route_labels"][:10],
            }
            for m, (d, st_obj) in sorted(best_by_mode.items())
        }
        if nearest_rail and nearest_rail[0] <= 40.0:
            rec["nearest_rail_name"] = nearest_rail[1]["name"]
            rec["nearest_rail_dist"] = round(nearest_rail[0], 2)
            rec["nearest_rail_modes"] = nearest_rail[1]["modes"]
            rec["nearest_rail_routes"] = nearest_rail[1]["routes"][:4]
        else:
            rec["nearest_rail_name"] = ""
            rec["nearest_rail_dist"] = None
            rec["nearest_rail_modes"] = []
            rec["nearest_rail_routes"] = []
        matched.append(rec)
    matched.sort(key=lambda x: (x["dist_boston"], x["nearest_dist"]))
    return matched


def el(tag: str, text=None, **attrib):
    node = ET.Element(f"{{{KML_NS}}}{tag}", attrib)
    if text is not None:
        node.text = str(text)
    return node


def write_kml_files(routes_dict, bundle, radius_miles: float):
    LAYERS_DIR.mkdir(parents=True, exist_ok=True)
    all_venues = bundle["venues"]
    mbta_venues = [v for v in all_venues if v.get("mbta_accessible", v["nearest_dist"] <= radius_miles)]
    other_venues = [v for v in all_venues if not v.get("mbta_accessible", v["nearest_dist"] <= radius_miles)]
    routes_list = bundle["routes"]
    stations = bundle["stations"]

    def build_styles(doc):
        st_v = el("Style", id="venue-pin")
        ist = el("IconStyle")
        ist.append(el("color", "ffd18802"))
        ist.append(el("scale", "1.1"))
        icon = el("Icon")
        icon.append(
            el("href", "https://www.gstatic.com/mapspro/images/stock/503-wht-blank_maps.png")
        )
        ist.append(icon)
        st_v.append(ist)
        doc.append(st_v)

        st_v2 = el("Style", id="venue-pin-other")
        ist2 = el("IconStyle")
        ist2.append(el("color", "ff8b7464"))
        ist2.append(el("scale", "1.05"))
        icon2 = el("Icon")
        icon2.append(
            el("href", "https://www.gstatic.com/mapspro/images/stock/503-wht-blank_maps.png")
        )
        ist2.append(icon2)
        st_v2.append(ist2)
        doc.append(st_v2)

        for col in sorted({s["color"] for s in stations}):
            st = el("Style", id=f"station-{col}")
            ist = el("IconStyle")
            ist.append(el("color", hex_to_kml_color(col, "ff")))
            ist.append(el("scale", "0.6"))
            icon = el("Icon")
            icon.append(
                el("href", "https://maps.google.com/mapfiles/kml/shapes/placemark_circle.png")
            )
            ist.append(icon)
            st.append(ist)
            lst = el("LabelStyle")
            lst.append(el("scale", "0"))
            st.append(lst)
            doc.append(st)

        widths = {"Subway": "4.5", "Commuter Rail": "3.5", "Silver Line": "3.5", "Ferry": "3.0", "Bus": "1.8"}
        alphas = {"Subway": "ff", "Commuter Rail": "e6", "Silver Line": "f0", "Ferry": "e6", "Bus": "b3"}
        seen = set()
        for r in routes_dict.values():
            key = (r["mode"], r["display_color"])
            if key in seen:
                continue
            seen.add(key)
            st = el("Style", id=f"line-{r['mode'].replace(' ', '')}-{r['display_color']}")
            ls = el("LineStyle")
            ls.append(el("color", hex_to_kml_color(r["display_color"], alphas[r["mode"]])))
            ls.append(el("width", widths[r["mode"]]))
            st.append(ls)
            doc.append(st)

    def make_venue_folder(venues_subset, folder_name: str, style_id: str):
        folder = el("Folder")
        folder.append(el("name", folder_name))
        for v in venues_subset:
            pm = el("Placemark")
            pm.append(el("name", v["name"]))
            pm.append(el("styleUrl", f"#{style_id}"))
            f = v["fields"]
            addr = f.get("Venue Address", "")
            city = f.get("Business City", "")
            owner = f.get("League Owner", "")
            email = f.get("PCOM Email", "")
            phone = f.get("PCOM Phone", "")
            lid = f.get("League ID", "")
            approved = f.get("League Approval Date", "")
            status = next((val for k, val in f.items() if "League Status" in k), "")

            desc_lines = [
                f"<b>Nearest MBTA Stop:</b> {html_lib.escape(v['nearest_stop'])} ({v['nearest_dist']:.2f} mi)",
                f"<b>Modes at Nearest Stop:</b> {html_lib.escape(', '.join(v['nearest_modes']))}",
                f"<b>Routes at Nearest Stop:</b> {html_lib.escape(', '.join(v['nearest_routes'][:10]))}",
            ]
            if v["nearest_rail_name"]:
                desc_lines.append(
                    f"<b>Nearest Rail/Ferry Station:</b> {html_lib.escape(v['nearest_rail_name'])} "
                    f"({v['nearest_rail_dist']:.2f} mi — {html_lib.escape(', '.join(v['nearest_rail_routes']))})"
                )
            if v["all_modes_within_2mi"]:
                desc_lines.append(
                    f"<b>Modes Within {radius_miles:g} mi:</b> {html_lib.escape(', '.join(v['all_modes_within_2mi']))}"
                )
            desc_lines.append("<hr>")
            for lbl, val in [
                ("Venue Address", addr),
                ("City", city),
                ("League Owner", owner),
                ("Email", email),
                ("Phone", phone),
                ("League ID", lid),
                ("Approval Date", approved),
            ]:
                if val:
                    desc_lines.append(f"<b>{lbl}:</b> {html_lib.escape(val)}")
            pm.append(el("description", "<br>".join(desc_lines)))

            ext = el("ExtendedData")
            for k, val in [
                ("Venue Address", addr),
                ("Business City", city),
                ("Distance from Boston (mi)", f"{v.get('dist_boston', 0):.2f}"),
                ("Nearest MBTA Stop", v["nearest_stop"]),
                ("Distance to MBTA (mi)", f"{v['nearest_dist']:.2f}"),
                ("Nearest MBTA Routes", ", ".join(v["nearest_routes"][:10])),
                ("Nearest Rail/Ferry Station", v["nearest_rail_name"]),
                (
                    "Distance to Rail/Ferry (mi)",
                    "" if v["nearest_rail_dist"] is None else f"{v['nearest_rail_dist']:.2f}",
                ),
                ("League Owner", owner),
                ("PCOM Email", email),
                ("PCOM Phone", phone),
                ("League ID", lid),
                ("League Approval Date", approved),
                ("League Status", status),
            ]:
                dnode = el("Data", name=k)
                dnode.append(el("value", val))
                ext.append(dnode)
            pm.append(ext)

            pt = el("Point")
            pt.append(el("coordinates", f"{v['lng']},{v['lat']},0"))
            pm.append(pt)
            folder.append(pm)
        return folder

    def make_route_folder(mode: str, folder_title: str):
        folder = el("Folder")
        folder.append(el("name", folder_title))
        for r in routes_list:
            if r["mode"] != mode:
                continue
            pm = el("Placemark")
            pm.append(el("name", r["full_name"]))
            pm.append(el("styleUrl", f"#line-{mode.replace(' ', '')}-{r['display_color']}"))
            pm.append(el("description", f"MBTA {mode} — {r['full_name']} ({r['desc']})"))
            mg = el("MultiGeometry")
            for line in r["lines"]:
                ls = el("LineString")
                ls.append(el("tessellate", "1"))
                ls.append(el("coordinates", " ".join(f"{lng},{lat},0" for lat, lng in line)))
                mg.append(ls)
            pm.append(mg)
            folder.append(pm)
        return folder

    def make_stations_folder():
        folder = el("Folder")
        folder.append(el("name", "MBTA Rail, Silver Line & Ferry Stations"))
        for st in stations:
            pm = el("Placemark")
            pm.append(el("name", st["name"]))
            pm.append(el("styleUrl", f"#station-{st['color']}"))
            pm.append(
                el(
                    "description",
                    f"<b>Modes:</b> {', '.join(st['modes'])}<br><b>Routes:</b> {', '.join(st['routes'])}",
                )
            )
            pt = el("Point")
            pt.append(el("coordinates", f"{st['lng']},{st['lat']},0"))
            pm.append(pt)
            folder.append(pm)
        return folder

    def write_kml(path: Path, doc_name: str, folders):
        kml = el("kml")
        doc = el("Document")
        doc.append(el("name", doc_name))
        doc.append(
            el(
                "description",
                "Greater Boston-area Pokemon Leagues (both MBTA-accessible and unrestricted regional venues), "
                "overlaid with all MBTA routes (Subway, Silver Line, Commuter Rail, Ferry, Bus).",
            )
        )
        build_styles(doc)
        for folder in folders:
            doc.append(folder)
        kml.append(doc)
        ET.ElementTree(kml).write(path, encoding="utf-8", xml_declaration=True)

    combined_kml = REPO_ROOT / "boston_mbta_pokemon_leagues.kml"
    combined_kmz = REPO_ROOT / "boston_mbta_pokemon_leagues.kmz"

    mbta_folder_title = f"Pokemon Leagues (Within {radius_miles:g} mi of MBTA)"
    other_folder_title = f"Pokemon Leagues (Greater Boston, >{radius_miles:g} mi from MBTA)"

    combined_folders = [
        make_venue_folder(mbta_venues, mbta_folder_title, "venue-pin"),
    ]
    if other_venues:
        combined_folders.append(make_venue_folder(other_venues, other_folder_title, "venue-pin-other"))
    combined_folders.extend([
        make_route_folder("Subway", "MBTA Subway & Light Rail"),
        make_route_folder("Silver Line", "MBTA Silver Line"),
        make_route_folder("Commuter Rail", "MBTA Commuter Rail"),
        make_route_folder("Ferry", "MBTA Ferry"),
        make_route_folder("Bus", "MBTA Bus Routes"),
        make_stations_folder(),
    ])

    write_kml(
        combined_kml,
        "Boston Area Pokemon Leagues & Events Map (with MBTA Overlay)",
        combined_folders,
    )
    with zipfile.ZipFile(combined_kmz, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out_zf:
        out_zf.write(combined_kml, arcname="doc.kml")

    layer_specs = [
        ("01_pokemon_leagues_within_2mi_mbta.kml", mbta_folder_title, make_venue_folder(mbta_venues, mbta_folder_title, "venue-pin")),
        ("02_mbta_subway_light_rail.kml", "MBTA Subway & Light Rail", make_route_folder("Subway", "MBTA Subway & Light Rail")),
        ("03_mbta_silver_line.kml", "MBTA Silver Line", make_route_folder("Silver Line", "MBTA Silver Line")),
        ("04_mbta_commuter_rail.kml", "MBTA Commuter Rail", make_route_folder("Commuter Rail", "MBTA Commuter Rail")),
        ("05_mbta_ferry.kml", "MBTA Ferry", make_route_folder("Ferry", "MBTA Ferry")),
        ("06_mbta_bus_routes.kml", "MBTA Bus Routes", make_route_folder("Bus", "MBTA Bus Routes")),
        ("07_mbta_rail_and_ferry_stations.kml", "MBTA Rail, Silver Line & Ferry Stations", make_stations_folder()),
        ("08_pokemon_leagues_greater_boston_beyond_2mi.kml", other_folder_title, make_venue_folder(other_venues, other_folder_title, "venue-pin-other")),
    ]
    for fname, title, folder in layer_specs:
        write_kml(LAYERS_DIR / fname, title, [folder])


def download_pokedata_events_csv(dest: Path, url: str = DEFAULT_EVENTS_URL) -> None:
    print(f"Downloading upcoming events from {url} ...")
    form_data = {
        "past": "false",
        "country": "US",
        "city": "",
        "shop": "",
        "league": "",
        "states": json.dumps(POKEDATA_STATES, separators=(",", ":")),
        "postcode": "",
        "cups": "true",
        "challenges": "true",
        "vcups": "true",
        "vchallenges": "true",
        "prereleases": "true",
        "premier": "false",
        "go": "true",
        "gocup": "true",
        "mss": "false",
        "ftcg": "true",
        "fvg": "true",
        "fgo": "true",
        "latitude": "",
        "longitude": "",
        "radius": "",
        "unit": "miles",
    }
    encoded = urllib.parse.urlencode(form_data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
    print(f"  Saved {dest.stat().st_size:,} bytes -> {dest}")


POKEDATA_TYPE_MAP = {
    "league cup": ("tcg", "cup"),
    "league challenge": ("tcg", "challenge"),
    "pre release": ("tcg", "prerelease"),
    "prerelease": ("tcg", "prerelease"),
    "nonpremier tcg": ("tcg", "league"),
    "league cup vg": ("vgc", "cup"),
    "league challenge vg": ("vgc", "challenge"),
    "premier challenge": ("vgc", "challenge"),
    "midseason showdown": ("vgc", "cup"),
    "nonpremier vg": ("vgc", "league"),
    "go cup": ("go", "cup"),
    "go challenge": ("go", "challenge"),
    "nonpremier go": ("go", "league"),
}


def classify_pokedata_type(raw_type: str):
    key = " ".join((raw_type or "").strip().lower().split())
    if key in POKEDATA_TYPE_MAP:
        return POKEDATA_TYPE_MAP[key]
    if not key:
        return None
    if "go" in key.split():
        game = "go"
    elif "vg" in key.split() or "vgc" in key.split():
        game = "vgc"
    else:
        game = "tcg"
    if "release" in key:
        cat = "prerelease"
    elif "cup" in key or "midseason" in key:
        cat = "cup"
    elif "challenge" in key or "premier" in key:
        cat = "challenge"
    else:
        cat = "league"
    return (game, cat)


def normalize_pokedata_datetime(date_str: str, when_str: str, has_pokemon_url: bool):
    """
    pokedata.ovh stores sanctioned tournament timestamps (`pokemon_url` present) in local
    store time, while recurring league session timestamps (`pokemon_url` empty) are in UTC.
    Normalize both to America/New_York `(YYYY-MM-DD, HH:MM)`.
    """
    raw_when = (when_str or "").strip()
    raw_date = (date_str or "").strip()[:10]
    if raw_when:
        try:
            parsed = dt.datetime.strptime(raw_when[:19], "%Y-%m-%d %H:%M:%S")
            if not has_pokemon_url and ZoneInfo is not None:
                local_dt = parsed.replace(tzinfo=dt.timezone.utc).astimezone(
                    ZoneInfo("America/New_York")
                )
                return local_dt.strftime("%Y-%m-%d"), local_dt.strftime("%H:%M")
            return parsed.strftime("%Y-%m-%d"), parsed.strftime("%H:%M")
        except ValueError:
            pass
    return raw_date, ""


def clean_league_id(raw_val) -> str:
    s = str(raw_val or "").strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s


def _norm_tokens(s: str) -> set[str]:
    stop = {"the", "and", "of", "games", "gaming", "cards", "comics", "collectibles", "llc", "inc", "tcg"}
    toks = set(re.findall(r"[a-z0-9]+", (s or "").lower()))
    return {t for t in toks if len(t) >= 3 and t not in stop}


def attach_pokedata_events(venues, events_csv_path: Path):
    """Parse pokedata.ovh CSV and attach matching upcoming events to each venue."""
    by_league_id = {}
    for v in venues:
        v["events"] = []
        lid = clean_league_id((v.get("fields") or {}).get("League ID", ""))
        if lid:
            by_league_id[lid] = v

    raw_text = events_csv_path.read_text(encoding="utf-8-sig")
    if not raw_text.lstrip().startswith("type;"):
        raise RuntimeError(
            f"Unexpected pokedata.ovh CSV header in {events_csv_path}: {raw_text[:120]!r}"
        )

    reader = csv.DictReader(io.StringIO(raw_text), delimiter=";")
    seen_per_venue = defaultdict(set)
    by_game = Counter()
    by_cat = Counter()
    total_matched = 0

    for row in reader:
        classified = classify_pokedata_type(row.get("type", ""))
        if not classified:
            continue
        game, cat = classified
        lid = clean_league_id(row.get("league", ""))
        venue = by_league_id.get(lid)

        # Fallback: coordinate + store name / street-number match if league ID differed
        if venue is None:
            try:
                elat = float(row.get("latitude") or "")
                elng = float(row.get("longitude") or "")
            except ValueError:
                elat = elng = None
            if elat is not None and elng is not None:
                row_toks = _norm_tokens(row.get("shop", ""))
                row_num = (re.match(r"\s*(\d+)", row.get("street_adress", "") or "") or [None, ""])[1]
                for cand in venues:
                    if haversine_miles(cand["lat"], cand["lng"], elat, elng) <= 0.12:
                        cand_toks = _norm_tokens(cand.get("name", ""))
                        cand_addr = (cand.get("fields") or {}).get("Venue Address", "")
                        cand_num = (re.match(r"\s*(\d+)", cand_addr) or [None, ""])[1]
                        if (row_toks and (row_toks & cand_toks)) or (row_num and row_num == cand_num):
                            venue = cand
                            break

        if venue is None:
            continue

        p_url = (row.get("pokemon_url") or "").strip()
        date_ymd, time_hm = normalize_pokedata_datetime(
            row.get("date", ""), row.get("when", ""), bool(p_url)
        )
        if not date_ymd:
            continue

        name = (row.get("name") or "").strip()
        guid = (row.get("guid") or "").strip()
        dedupe_key = guid or f"{game}|{cat}|{date_ymd}|{time_hm}|{name}|{p_url}"
        if dedupe_key in seen_per_venue[venue["id"]]:
            continue
        seen_per_venue[venue["id"]].add(dedupe_key)

        ev = {"g": game, "c": cat, "d": date_ymd}
        if time_hm:
            ev["t"] = time_hm
        if name:
            ev["n"] = name
        if p_url:
            ev["u"] = p_url
        venue["events"].append(ev)
        by_game[game] += 1
        by_cat[cat] += 1
        total_matched += 1

    cat_rank = {"prerelease": 0, "cup": 1, "challenge": 2, "league": 3}
    venues_with_events = 0
    for v in venues:
        v["events"].sort(key=lambda e: (e["d"], e.get("t", "99:99"), cat_rank.get(e["c"], 9), e.get("n", "")))
        if v["events"]:
            venues_with_events += 1

    return {
        "source": "pokedata.ovh",
        "fetched_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_events": total_matched,
        "venues_with_events": venues_with_events,
        "by_game": dict(by_game),
        "by_category": dict(by_cat),
    }


def load_existing_bundle():
    index_path = REPO_ROOT / "index.html"
    if not index_path.exists():
        raise FileNotFoundError(f"Cannot run --events-only: {index_path} does not exist.")
    text = index_path.read_text(encoding="utf-8")
    m = re.search(r"const MAP_DATA = (\{.*?\});\n", text, re.S)
    if not m:
        raise RuntimeError(f"Could not locate MAP_DATA JSON inside {index_path}.")
    return json.loads(m.group(1))


def write_html_files(bundle):
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Missing HTML template: {TEMPLATE_PATH}")
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if "__MAP_DATA_JSON__" not in template:
        raise RuntimeError("Template is missing __MAP_DATA_JSON__ placeholder.")

    # Dynamically update layer counts in sidebar labels
    mode_counts = defaultdict(int)
    for r in bundle["routes"]:
        mode_counts[r["mode"]] += 1

    rendered = template
    rendered = re.sub(r"Subway \(\d+\)", f"Subway ({mode_counts['Subway']})", rendered)
    rendered = re.sub(r"Commuter Rail \(\d+\)", f"Commuter Rail ({mode_counts['Commuter Rail']})", rendered)
    rendered = re.sub(r"Silver Line \(\d+\)", f"Silver Line ({mode_counts['Silver Line']})", rendered)
    rendered = re.sub(r"Ferry \(\d+\)", f"Ferry ({mode_counts['Ferry']})", rendered)
    rendered = re.sub(r"Bus Routes \(\d+\)", f"Bus Routes ({mode_counts['Bus']})", rendered)
    rendered = re.sub(r"Rail Stations \(\d+\)", f"Rail Stations ({len(bundle['stations'])})", rendered)
    rendered = re.sub(r"all \d+ MBTA routes", f"all {len(bundle['routes'])} MBTA routes", rendered)

    payload = json.dumps(bundle, separators=(",", ":"))
    rendered = rendered.replace("__MAP_DATA_JSON__", payload)

    for out_name in ("index.html", "boston_mbta_pokemon_leagues.html"):
        (REPO_ROOT / out_name).write_text(rendered, encoding="utf-8")


def validate_outputs():
    ns = {"kml": KML_NS}
    print("\nValidating generated outputs...")

    def check_kml(label: str, data: bytes):
        assert len(data) < 5 * 1024 * 1024, f"{label} exceeds Google My Maps 5 MB limit"
        root = ET.fromstring(data)
        folders = root.findall(".//kml:Folder", ns)
        pms = root.findall(".//kml:Placemark", ns)
        assert len(folders) <= 10, f"{label} has {len(folders)} folders (>10)"
        assert len(pms) <= 2000, f"{label} has {len(pms)} placemarks (>2000)"
        for c in root.findall(".//kml:LineString/kml:coordinates", ns):
            assert len(c.text.strip().split()) >= 2, f"Empty LineString in {label}"
        print(f"  OK | {label:48s} | {len(data):>9,} B | {len(pms):>3} placemarks")

    kmz_path = REPO_ROOT / "boston_mbta_pokemon_leagues.kmz"
    with zipfile.ZipFile(kmz_path) as zf:
        assert zf.namelist() == ["doc.kml"]
        check_kml("boston_mbta_pokemon_leagues.kmz (doc.kml)", zf.read("doc.kml"))

    check_kml(
        "boston_mbta_pokemon_leagues.kml",
        (REPO_ROOT / "boston_mbta_pokemon_leagues.kml").read_bytes(),
    )
    for p in sorted(LAYERS_DIR.glob("*.kml")):
        check_kml(f"layers/{p.name}", p.read_bytes())

    for html_name in ("index.html", "boston_mbta_pokemon_leagues.html"):
        text = (REPO_ROOT / html_name).read_text(encoding="utf-8")
        assert "cartocdn.com" not in text, f"{html_name} references deprecated CARTO tiles!"
        m = re.search(r"const MAP_DATA = (\{.*?\});\n", text, re.S)
        assert m, f"MAP_DATA not found in {html_name}"
        d = json.loads(m.group(1))
        ev_total = sum(len(v.get("events", [])) for v in d["venues"])
        ev_stores = sum(1 for v in d["venues"] if v.get("events"))
        print(
            f"  OK | {html_name:48s} | {len(text):>9,} B | "
            f"{len(d['venues'])} venues ({ev_stores} w/ {ev_total} events) | "
            f"{len(d['routes'])} routes | {len(d['stations'])} stations"
        )


def main():
    parser = argparse.ArgumentParser(description="Update Boston Area Pokemon Leagues & Events Map and KML/KMZ files.")
    parser.add_argument("--mid", default=DEFAULT_MID, help=f"Google My Maps ID (default: {DEFAULT_MID})")
    parser.add_argument("--map-url", default=None, help="Full Google My Maps URL (overrides --mid)")
    parser.add_argument("--radius-miles", type=float, default=2.0, help="MBTA-accessible threshold in miles from an MBTA stop (default: 2.0)")
    parser.add_argument("--area-miles", type=float, default=DEFAULT_AREA_RADIUS_MILES, help=f"Greater Boston area radius in miles from downtown Boston (default: {DEFAULT_AREA_RADIUS_MILES:g})")
    parser.add_argument("--gtfs-url", default=DEFAULT_GTFS_URL, help=f"MBTA GTFS zip URL (default: {DEFAULT_GTFS_URL})")
    parser.add_argument("--events-url", default=DEFAULT_EVENTS_URL, help=f"pokedata.ovh CSV endpoint (default: {DEFAULT_EVENTS_URL})")
    parser.add_argument("--viewer-html", default=None, help="Optional local path to Google My Maps viewer HTML")
    parser.add_argument("--gtfs-zip", default=None, help="Optional local path to MBTA_GTFS.zip")
    parser.add_argument("--events-csv", default=None, help="Optional local path to pokedata.ovh events CSV")
    parser.add_argument("--skip-events", action="store_true", help="Skip fetching upcoming events from pokedata.ovh")
    parser.add_argument("--events-only", action="store_true", help="Only refresh upcoming events in existing HTML outputs")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        if args.events_only:
            bundle = load_existing_bundle()
            if args.events_csv:
                events_path = Path(args.events_csv)
            else:
                events_path = tmp / "pokedata_events.csv"
                download_pokedata_events_csv(events_path, args.events_url)
            events_meta = attach_pokedata_events(bundle["venues"], events_path)
            bundle["events_meta"] = events_meta
            print(
                f"Attached {events_meta['total_events']} upcoming events across "
                f"{events_meta['venues_with_events']}/{len(bundle['venues'])} venues "
                f"(games={events_meta['by_game']}, types={events_meta['by_category']})"
            )
            write_html_files(bundle)
            validate_outputs()
            print("\nEvents update complete! Review changes with `git status` and `git diff --stat`.")
            return

        mid = extract_mid(args.map_url, args.mid)
        viewer_url = f"https://www.google.com/maps/d/u/0/viewer?mid={mid}"

        if args.viewer_html:
            viewer_path = Path(args.viewer_html)
        else:
            viewer_path = tmp / "viewer.html"
            download_file(viewer_url, viewer_path)

        if args.gtfs_zip:
            gtfs_path = Path(args.gtfs_zip)
        else:
            gtfs_path = tmp / "MBTA_GTFS.zip"
            download_file(args.gtfs_url, gtfs_path)

        map_title, venues = parse_google_mymaps_viewer(viewer_path)
        print(f"Loaded {len(venues)} geocoded venues from Google My Map: {map_title!r}")

        routes_dict, routes_list, active_stops, stations = load_mbta_gtfs(gtfs_path)
        print(
            f"Loaded {len(routes_list)} active MBTA routes, "
            f"{len(active_stops)} active stops, {len(stations)} rail/ferry stations"
        )

        matched_venues = filter_venues(venues, active_stops, stations, args.radius_miles, args.area_miles)
        mbta_count = sum(1 for v in matched_venues if v["mbta_accessible"])
        print(
            f"Matched {len(matched_venues)} Greater Boston venues "
            f"(within {args.area_miles:g} mi of Boston; {mbta_count} within {args.radius_miles:g} mi of MBTA)"
        )

        events_meta = None
        if not args.skip_events:
            if args.events_csv:
                events_path = Path(args.events_csv)
                events_meta = attach_pokedata_events(matched_venues, events_path)
            else:
                events_path = tmp / "pokedata_events.csv"
                try:
                    download_pokedata_events_csv(events_path, args.events_url)
                    events_meta = attach_pokedata_events(matched_venues, events_path)
                except Exception as exc:
                    print(f"Warning: could not fetch pokedata.ovh events ({exc}); continuing without events.")
                    for v in matched_venues:
                        v["events"] = []
        else:
            for v in matched_venues:
                v["events"] = []

        if events_meta:
            print(
                f"Attached {events_meta['total_events']} upcoming events across "
                f"{events_meta['venues_with_events']}/{len(matched_venues)} venues "
                f"(games={events_meta['by_game']}, types={events_meta['by_category']})"
            )

        bundle = {
            "venues": matched_venues,
            "routes": routes_list,
            "stations": stations,
            "events_meta": events_meta,
        }

        write_kml_files(routes_dict, bundle, args.radius_miles)
        write_html_files(bundle)
        validate_outputs()

    print("\nUpdate complete! Review changes with `git status` and `git diff --stat`, then commit and push to `main`.")


if __name__ == "__main__":
    main()
