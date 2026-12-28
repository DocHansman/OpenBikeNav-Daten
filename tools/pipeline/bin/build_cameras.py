#!/usr/bin/env python3
"""
build_cameras.py -- extracts stationary speed cameras from a region's OSM
extract into the TSV format the app reads
(app/src/main/java/com/motoroute/data/cameras/SpeedCameraRepository.kt).

Two OSM sources, both flattened to the same row (see 1.Doku/Blitzer.md for
what each field means and why the app trusts it the way it does):

  - plain `highway=speed_camera` nodes - by far the common case.
  - `enforcement=maxspeed` relations, whose `role=device` member node is the
    physical camera; the relation itself often carries the `maxspeed` the
    plain node tag does not.

Uses pyosmium (the `osmium` Python package), the same tool
`tools/pipeline/bin/apply_scores.py` already uses and the same one the
"Werkzeuge" step in `.github/workflows/opencurv-data.yml` already installs -
no extra dependency, and no shelling out to the osmium-tool CLI.

The file is read twice: once to collect enforcement relations
(rare, cheap), once for nodes. Both source kinds need a *node's* own
coordinate, and pyosmium hands that over for free on every node it sees - no
separate location index is needed the way a way's geometry would need one.

Output: `<out>.cameras.tsv`, UTF-8, one line per camera, latitude first:

    lat<TAB>lon<TAB>direction<TAB>maxspeed<TAB>name

`direction` is the direction of TRAVEL the camera watches, in degrees, 0 =
north. It is empty when the camera watches both directions or when the data
does not say reliably; the app then warns both ways. The header line carries
`direction=travel`, because lists built before that held OSM's raw tag.

OSM's own `direction` tag cannot be used as it stands: the wiki defines it as
the way the camera FACES, and in Germany it is 180 degrees off the direction
of travel in about 95 % of the cases that can be checked. In the Netherlands
most mappers enter the direction of travel. So, in this order:

  1. a relation's `from` and `to` nodes: travel runs from -> to;
  2. the tag, if the road next to the camera confirms it: the camera stands
     on the right-hand side of the direction it watches (left in Britain
     and Ireland), or beside a one-way
     carriageway;
  3. a one-way carriageway clearly nearer than the opposite one.

The numbers behind these rules are in 1.Doku/Blitzer.md of the app repository.

`maxspeed` is numeric km/h (mph values are converted; anything else
unparseable is left empty). `name` is whatever `name` tag the node or its
relation carries, tab/newline-stripped - empty if none.

The roads are cut out with the osmium-tool CLI first; reading every way of an
extract with its locations in Python takes many times as long.

Usage:
    build_cameras.py <in.osm.pbf> <out.cameras.tsv> <region-id>
"""

import math
import os
import re
import subprocess
import sys
import tempfile

import osmium

_MPH_RE = re.compile(r"^(\d+)\s*mph$")
_KMH_RE = re.compile(r"^(\d+)(\s*km/?h)?$")

_COMPASS_DEGREES = {
    "N": 0, "NNE": 22, "NE": 45, "ENE": 67,
    "E": 90, "ESE": 112, "SE": 135, "SSE": 157,
    "S": 180, "SSW": 202, "SW": 225, "WSW": 247,
    "W": 270, "WNW": 292, "NW": 315, "NNW": 337,
}

_ROADS = ",".join(
    [c + s for c in ("motorway", "trunk", "primary", "secondary", "tertiary") for s in ("", "_link")]
    + ["unclassified", "residential", "living_street"])

# Country codes, the part of a region id before the first "-".
# Mappers there enter the direction of travel instead of the way the camera faces.
_TAG_IS_TRAVEL = {"nl"}

# There the camera stands on the left-hand side of the direction it watches.
_DRIVES_ON_LEFT = {"gb", "ie"}

_METERS_PER_DEG = 111320.0
_CELL_DEG = 0.002

# A relation's end further away says little about the road at the camera (average speed sections).
_RELATION_MAX_M = 500.0
_RELATION_MIN_M = 10.0
_ROAD_MAX_M = 60.0
# A camera on the centre line stands on neither side; one further off may belong to another road.
_SIDE_MIN_M = 1.5
_SIDE_MAX_M = 15.0
_ONEWAY_MAX_M = 20.0
_ONEWAY_MARGIN_M = 10.0


def _offset(origin, point):
    """East and north metres from [origin] to [point], both (lat, lon)."""
    return ((point[1] - origin[1]) * _METERS_PER_DEG * math.cos(math.radians(origin[0])),
            (point[0] - origin[0]) * _METERS_PER_DEG)


def distance(a, b):
    return math.hypot(*_offset(a, b))


def bearing(a, b):
    east, north = _offset(a, b)
    return math.degrees(math.atan2(east, north)) % 360


def turn(a, b):
    """Angle between two bearings, 0..180."""
    return abs((b - a + 180) % 360 - 180)


class Road:
    """The point of one way nearest to a camera."""

    def __init__(self, meters, bearing_deg, camera_on_right, oneway, roundabout):
        self.meters = meters
        self.bearing = bearing_deg
        self.camera_on_right = camera_on_right
        self.oneway = oneway
        self.roundabout = roundabout


def nearest_on_way(camera, points, tags):
    """The [Road] of a way for [camera], or None for a way without length."""
    best = None
    for a, b in zip(points, points[1:]):
        (ax, ay), (bx, by) = _offset(camera, a), _offset(camera, b)
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        if length2 == 0:
            continue
        t = max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
        meters = math.hypot(ax + t * dx, ay + t * dy)
        if best is None or meters < best[0]:
            best = (meters, bearing(a, b), dy * -ax - dx * -ay > 0)
    if best is None:
        return None
    roundabout = tags.get("junction") in ("roundabout", "circular")
    oneway = tags.get("oneway")
    if oneway == "-1":
        best = (best[0], (best[1] + 180) % 360, not best[2])
    one = oneway in ("yes", "-1") or tags.get("highway") == "motorway" and oneway != "no"
    return Road(best[0], best[1], best[2], one, roundabout)


def along_road(direction, roads):
    """[direction] turned onto the road at the camera, which may bend between a relation's ends."""
    if roads and roads[0].meters <= _ONEWAY_MAX_M:
        for candidate in (roads[0].bearing, (roads[0].bearing + 180) % 360):
            if turn(candidate, direction) <= 45:
                return candidate
    return direction


def from_relations(ends):
    """
    Directions of travel from the relations' `from` to their `to` nodes.

    [ends] holds one (from positions, to positions) pair per relation. The camera
    itself is no substitute for a missing end: it often stands before `from`,
    looking after the traffic, and the bearing then comes out backwards.
    """
    return [bearing(start, stop) for starts, stops in ends for start in starts for stop in stops
            if _RELATION_MIN_M < distance(start, stop) <= _RELATION_MAX_M]


def from_road(roads, on_left=False):
    """(direction of travel the camera's place suggests, whether that is enough without a tag)."""
    if not roads or roads[0].roundabout:
        return None, False
    road = roads[0]
    if road.oneway:
        if road.meters > _ONEWAY_MAX_M:
            return None, False
        others = [r.meters for r in roads[1:] if not r.oneway or turn(r.bearing, road.bearing) > 120]
        return road.bearing, not others or min(others) - road.meters >= _ONEWAY_MARGIN_M
    if not _SIDE_MIN_M <= road.meters <= _SIDE_MAX_M:
        return None, False
    return (road.bearing if road.camera_on_right != on_left else (road.bearing + 180) % 360), False


def travel_direction(tag, ends, roads, tag_is_travel, on_left=False):
    """
    The one direction of travel a camera watches, or None for both or unknown.

    [tag] is OSM's raw `direction`, [roads] the [Road]s around, nearest first.
    """
    directions = [along_road(d, roads) for d in from_relations(ends)]
    if directions:
        if any(turn(directions[0], d) > 60 for d in directions):
            return None
        return directions[0]

    suggested, certain = from_road(roads, on_left)
    if suggested is None:
        return None
    if tag:
        facing = parse_direction(tag)
        if facing is None:  # "both", "90;270", "forward": more than one, or not a bearing
            return None
        travel = facing if tag_is_travel else (facing + 180) % 360
        return suggested if turn(travel, suggested) <= 45 else None
    return suggested if certain else None


def parse_maxspeed(raw):
    """'50', '50 km/h', '30 mph' -> km/h int. Anything else (e.g. 'none', 'walk') -> None."""
    if not raw:
        return None
    raw = raw.strip().lower()
    m = _MPH_RE.match(raw)
    if m:
        return round(int(m.group(1)) * 1.60934)
    m = _KMH_RE.match(raw)
    if m:
        return int(m.group(1))
    return None


def parse_direction(raw):
    """A bearing in degrees, or the 8/16-point compass OSM also allows for `direction`."""
    if not raw:
        return None
    raw = raw.strip()
    if raw.upper() in _COMPASS_DEGREES:
        return _COMPASS_DEGREES[raw.upper()]
    try:
        return int(round(float(raw) % 360))
    except ValueError:
        return None


def clean_name(raw):
    if not raw:
        return ""
    return raw.replace("\t", " ").replace("\n", " ").replace("\r", " ").strip()


class RelationCollector(osmium.SimpleHandler):
    """Pass 1: node id -> the enforcement relations it is the `device` member of."""

    def __init__(self):
        super().__init__()
        self.device_tags = {}
        self.ends = {}
        self.end_nodes = set()

    def relation(self, r):
        kinds = {k.strip() for k in r.tags.get("enforcement", "").split(";")}
        if not kinds & {"maxspeed", "average_speed"}:
            return
        device_ids = [m.ref for m in r.members if m.type == "n" and m.role == "device"]
        if not device_ids:
            return
        starts = [m.ref for m in r.members if m.type == "n" and m.role == "from"]
        stops = [m.ref for m in r.members if m.type == "n" and m.role == "to"]
        self.end_nodes.update(starts, stops)
        for nid in device_ids:
            self.ends.setdefault(nid, []).append((starts, stops))
            # Only these make a camera of a node that is not tagged as one.
            if r.tags.get("enforcement") == "maxspeed":
                self.device_tags[nid] = dict(r.tags)


class CameraCollector(osmium.SimpleHandler):
    """Pass 2: the camera nodes - plain highway=speed_camera, or a relation's device node."""

    def __init__(self, relations):
        super().__init__()
        self.relations = relations
        self.cameras = {}
        self.positions = {}

    def node(self, n):
        if n.id in self.relations.end_nodes:
            self.positions[n.id] = (n.location.lat, n.location.lon)
        relation_tags = self.relations.device_tags.get(n.id)
        if n.tags.get("highway") != "speed_camera" and relation_tags is None:
            return
        # The node's own tags win over the relation's - a node that is both a
        # plain speed_camera AND a relation's device may disagree, and the
        # node is the more specific source for its own attributes.
        merged = dict(relation_tags or {})
        merged.update(dict(n.tags))
        self.cameras[n.id] = ((n.location.lat, n.location.lon), merged)


def roads_near(src, positions):
    """Per camera id the [Road]s within _ROAD_MAX_M, nearest first."""
    cells = {}
    for nid, (lat, lon) in positions.items():
        y, x = int(lat / _CELL_DEG), int(lon / _CELL_DEG)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                cells.setdefault((y + dy, x + dx), []).append(nid)

    found = {nid: [] for nid in positions}
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(src))) as tmp:
        cut = os.path.join(tmp, "roads.osm.pbf")
        subprocess.run(["osmium", "tags-filter", "--no-progress", "-o", cut, src, "w/highway=" + _ROADS],
                       check=True)
        for way in osmium.FileProcessor(cut).with_locations():
            if not way.is_way():
                continue
            points = [(n.lat, n.lon) for n in way.nodes if n.location.valid()]
            near = set()
            for a, b in zip(points, points[1:]):
                steps = 1 + int(max(abs(a[0] - b[0]), abs(a[1] - b[1])) / _CELL_DEG)
                for i in range(steps + 1):
                    near.update(cells.get((int((a[0] + (b[0] - a[0]) * i / steps) / _CELL_DEG),
                                           int((a[1] + (b[1] - a[1]) * i / steps) / _CELL_DEG)), ()))
            for nid in near:
                road = nearest_on_way(positions[nid], points, way.tags)
                if road is not None and road.meters <= _ROAD_MAX_M:
                    found[nid].append(road)
    for roads in found.values():
        roads.sort(key=lambda r: r.meters)
    return found


def main(argv):
    if len(argv) < 4:
        print(__doc__)
        return 1
    src, dst, region = argv[1:4]
    country = region.split("-", 1)[0]

    relations = RelationCollector()
    relations.apply_file(src)
    collector = CameraCollector(relations)
    collector.apply_file(src)

    roads = roads_near(src, {nid: point for nid, (point, _) in collector.cameras.items()})

    rows = []
    for nid, (point, tags) in collector.cameras.items():
        ends = [([collector.positions[i] for i in side if i in collector.positions] for side in pair)
                for pair in relations.ends.get(nid, [])]
        rows.append((
            point[0], point[1],
            travel_direction(tags.get("direction"), [tuple(e) for e in ends], roads[nid],
                             country in _TAG_IS_TRAVEL, country in _DRIVES_ON_LEFT),
            parse_maxspeed(tags.get("maxspeed")),
            clean_name(tags.get("name")),
        ))
    rows.sort(key=lambda row: (row[0], row[1]))

    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(
            "# source: OpenStreetMap contributors via Geofabrik, "
            "generated by tools/pipeline/bin/build_cameras.py, license ODbL, direction=travel\n",
        )
        for lat, lon, direction, maxspeed, name in rows:
            fh.write("%.7f\t%.7f\t%s\t%s\t%s\n" % (
                lat, lon,
                "" if direction is None else round(direction) % 360,
                "" if maxspeed is None else maxspeed,
                name,
            ))

    with_direction = sum(1 for r in rows if r[2] is not None)
    with_maxspeed = sum(1 for r in rows if r[3] is not None)
    print(
        "build_cameras: %s -> %s  (%d cameras, %d with direction, %d with maxspeed)"
        % (src, dst, len(rows), with_direction, with_maxspeed),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
