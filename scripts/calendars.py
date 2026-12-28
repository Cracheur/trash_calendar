"""Publish one stable, rolling iCalendar feed per collection area."""
import csv
import hashlib
import io
import json
import re
import sys
import unicodedata
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import xml.etree.ElementTree as ET

SOURCE = "https://data.public.lu/fr/datasets/r/c3805ec5-7836-49a4-9983-effaf81910d0"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Calendars"
MANUAL = ROOT / "Manual"
try:
    TODAY = datetime.now(ZoneInfo("Europe/Luxembourg")).date()
except ZoneInfoNotFoundError:
    TODAY = date.today()
START = TODAY - timedelta(days=14)
END = TODAY + timedelta(days=89)
ALL = "Toutes les rues"
TYPES = json.loads((MANUAL / "types.json").read_text(encoding="utf-8"))
LEGACY = dict(rest="Restmüll", bio="Grüne Tonne", papier="Papier", glas="Glas", valorlux="Valorlux")


def normalize(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


ALIASES = {}
for identifier, spec in TYPES.items():
    if not re.fullmatch(r"[a-z0-9_-]{1,32}", identifier):
        raise ValueError(f"Bad type id: {identifier}")
    if not re.fullmatch(r"#[a-fA-F0-9]{6}", spec["color"]):
        raise ValueError(f"Bad color for {identifier}")
    name = spec["name"]
    if not name.strip() or len(name.encode()) > 67 or any(c in name for c in "\r\n;,\\"):
        raise ValueError(f"Bad iCalendar summary for {identifier}")
    for value in [identifier, name, *spec["aliases"]]:
        if ALIASES.setdefault(normalize(value), identifier) != identifier:
            raise ValueError(f"Duplicate alias: {value}")


def key(*parts):
    return hashlib.sha256("\t".join(parts).encode()).hexdigest()[:16]


def read_csv(data, *, manual=False):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";", strict=True)
    if next(reader) != ["Date", "Type de collecte", "Commune", "Localité", "Rue"]:
        raise ValueError("Unexpected CSV header")
    for row in reader:
        if not row:
            continue
        day, kind, city, place, street = map(str.strip, row)
        day = datetime.strptime(day, "%d/%m/%Y").date()
        if not city or not street:
            raise ValueError(f"Missing address on line {reader.line_num}")
        identifier = ALIASES.get(normalize(kind))
        if manual and not identifier:
            raise ValueError(f"Register {kind!r} in Manual/types.json before uploading")
        if identifier and START <= day <= END:
            yield city, place, street, day, identifier


def schedules():
    if len(sys.argv) > 1:
        data = Path(sys.argv[1]).read_bytes()
    else:
        with urllib.request.urlopen(SOURCE, timeout=60) as response:
            data = response.read()
    rows = list(read_csv(data))
    if len(rows) < 10000 or len({r[0] for r in rows}) < 80 or max(r[3] for r in rows) < END - timedelta(days=7):
        raise ValueError("Official export incomplete or outdated")


    by_city = defaultdict(lambda: defaultdict(set))
    for city, place, street, day, kind in rows:
        by_city[city][place, street].add((day, kind))

    # The municipal plan is authoritative for all five types in its covered years.
    plan = ET.parse(MANUAL / "Dudelange.xml").getroot()
    years = set(map(int, plan.attrib["years"].split()))
    if TODAY.year in years:
        routes = {}
        for route in plan.iter("route"):
            routes[route.get("id")] = {
                (date.fromisoformat(p.get("date")), kind)
                for p in route.iter("pickup") for kind in p.get("types").split()
            }
        addresses = {}
        for street in plan.iter("street"):
            events = routes[street.get("route")]
            addresses["Dudelange", street.get("name")] = {e for e in events if START <= e[0] <= END}
        if len(addresses) != 180 or len(routes) != 5:
            raise ValueError("Check Dudelange street plan")
        if END.year not in years:
            print("::warning::Renew Dudelange plan for next year")
        # Supplement municipal routes with newly configured collection types.
        for (place, street), entries in by_city["Dudelange"].items():
            extras = {event for event in entries if event[1] not in LEGACY}
            if not extras:
                continue
            if street == ALL:
                for events in addresses.values():
                    events.update(extras)
                continue
            clean = normalize(street.replace("’", "'"))
            matches = [addr for addr in addresses if normalize(addr[1].replace("’", "'")) == clean]
            if len(matches) == 1:
                addresses[matches[0]].update(extras)
            else:
                print(f"::warning::Check Dudelange street spelling: {street}")
        by_city["Dudelange"] = addresses
    for path in sorted(MANUAL.glob("*.csv")):
        for city, place, street, day, kind in read_csv(path.read_bytes(), manual=True):
            by_city[city][place, street].add((day, kind))
    return by_city


def publish_feed(folder, feed, events):
    path = folder / (feed + ".ics")
    if path.exists():
        previous = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DTSTART;VALUE=DATE:"):
                day = datetime.strptime(line.split(":")[1], "%Y%m%d").date()
            if line.startswith("SUMMARY:") and START <= day <= END:
                previous_id = ALIASES.get(normalize(line[8:]))
            if line.startswith("X-TRASHY:"):
                previous_id = line.split(":")[-1]
            if line == "END:VEVENT" and START <= day <= END and previous_id in TYPES:
                previous.add((day, previous_id))
        # Keep recent history and protect against a disappearing collection type.
        active = {kind for day, kind in events if day >= TODAY}
        events.update((day, kind) for day, kind in previous if day < TODAY or kind not in active)
    if not events:
        raise ValueError(f"Empty feed {path}")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Trashy//LU//DE"]
    for day, kind in sorted(events):
        stamp = day.strftime("%Y%m%d")
        spec = TYPES[kind]
        uid = key(feed, stamp, LEGACY.get(kind, kind))
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@trashy.lu", f"DTSTAMP:{TODAY:%Y%m%d}T000000Z",
                      f"DTSTART;VALUE=DATE:{stamp}", f"SUMMARY:{spec['name']}"])
        # Legacy ADY's labels resolve to the same bin ID in Trashy; retain the
        # separate cleaning event in the calendar without a duplicate LED bin.
        if kind not in {"adys_glas", "adys_rest"}:
            lines.append(f"X-TRASHY:{spec['color'][1:]}:{kind}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    content = "\n".join(lines) + "\n"
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if [s for s in old.splitlines() if not s.startswith("DTSTAMP:")] == [
                s for s in lines if not s.startswith("DTSTAMP:")]:
            return
    path.write_bytes(content.replace("\n", "\r\n").encode())


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main():
    cities = []
    for city, areas in sorted(schedules().items()):
        folder = OUT / key(city)
        folder.mkdir(parents=True, exist_ok=True)
        streets = []
        detailed = {place for place, street in areas if street != ALL}
        for (place, street), entries in sorted(areas.items()):
            if street == ALL and (place in detailed or (not place and len(areas) > 1)):
                continue
            events = entries | areas.get(("", ALL), set()) | areas.get((place, ALL), set())
            feed = key(city, place, street)
            publish_feed(folder, feed, events)
            # Keep the existing household cleaning schedule separate from the public town feed.
            if city == "Bettembourg" and (place, street) == ("", ALL):
                personal = set(events)
                for entry in json.loads((MANUAL / "household_cleaning.json").read_text(encoding="utf-8")):
                    day = date.fromisoformat(entry["date"])
                    kind = entry["type"]
                    if kind not in {"adys_glas", "adys_rest"}:
                        raise ValueError("Invalid household cleaning type")
                    if day >= START:
                        personal.add((day, kind))
                # Include the entire known public Valorlux schedule in the
                # combined feed, while the municipality feed remains rolling.
                with (MANUAL / "Bettembourg.csv").open(encoding="utf-8-sig", newline="") as stream:
                    for row in csv.DictReader(stream, delimiter=";"):
                        if (row["Commune"], row["Localité"], row["Rue"], row["Type de collecte"]) != (
                                "Bettembourg", "", ALL, "Valorlux"):
                            continue
                        day = datetime.strptime(row["Date"], "%d/%m/%Y").date()
                        if day >= START:
                            personal.add((day, "valorlux"))
                publish_feed(folder, "household", personal)
            label = place if street == ALL else " · ".join(filter(None, [place, street]))
            streets.append({"label": label, "id": feed})
        item = {"name": city, "id": folder.name}
        if len(streets) == 1 and not streets[0]["label"]:
            item["feed"] = streets[0]["id"]
        else:
            write_json(folder / "streets.json", streets)
            item["field"] = "Straße" if detailed else "Ortschaft"
        cities.append(item)
    write_json(OUT / "cities.json", cities)
    print(f"{len(cities)} municipalities, {len(list(OUT.glob('*/*.ics')))} calendars")


if __name__ == "__main__":
    main()
