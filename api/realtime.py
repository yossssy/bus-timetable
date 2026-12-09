"""Optional same-scope Seibu Bus GTFS-RT endpoint. Save no raw feeds."""
import csv
import io
import json
import os
import time
import unicodedata
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler
from threading import Lock
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from google.transit import gtfs_realtime_pb2 as pb

JST = ZoneInfo("Asia/Tokyo")
TRIP_URL = "https://api.odpt.org/api/v4/gtfs/realtime/SeibuBus_trip_update"
STATIC_URL = "https://api.odpt.org/api/v4/files/SeibuBus/data/SeibuBus-GTFS.zip"
STOPS = {"katayama": "片山二丁目", "oizumi": "大泉学園駅北口"}
ROUTES = {"泉30", "泉30-2"}
FRESH = 90
_static_cache = (0, None)
_live_cache = (0, None)
_lock = Lock()


def normalize(value):
    return "".join(unicodedata.normalize("NFKC", value or "").split()).replace("−", "-").replace("‐", "-")


def table(zip_file, name):
    with zip_file.open(name + ".txt") as stream:
        yield from csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""))


def load_index(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as feed:
        routes = {row["route_id"]: normalize(row["route_short_name"]) for row in table(feed, "routes")}
        trips = {row["trip_id"]: routes.get(row["route_id"]) for row in table(feed, "trips")
                 if routes.get(row["route_id"]) in ROUTES}
        stop_names = {row["stop_id"]: normalize(row["stop_name"]) for row in table(feed, "stops")}
        stop_directions = {sid: direction for sid, name in stop_names.items()
                           for direction, desired in STOPS.items()
                           if name == normalize(desired) or name.startswith(normalize(desired) + "(")}
        by_trip = defaultdict(list)
        for row in table(feed, "stop_times"):
            direction = stop_directions.get(row["stop_id"])
            if row["trip_id"] in trips and direction:
                by_trip[row["trip_id"]].append((int(row["stop_sequence"]), row["stop_id"],
                                               row["departure_time"], direction))
    index = {}
    for tid, rows in by_trip.items():
        ordered = sorted(rows)
        if len(ordered) == 2 and ordered[0][3] != ordered[1][3] and ordered[0][2]:
            seq, sid, t, direction = ordered[0]
            hours, minutes, seconds = map(int, t.split(":"))
            index[tid] = (trips[tid], direction, sid, seq, hours * 3600 + minutes * 60 + seconds)
    return index


def clear(generated_at=0):
    return {"updatedAt": generated_at, "directions": {}}


def predictions(raw, index, now):
    message = pb.FeedMessage.FromString(raw)
    stamp = message.header.timestamp
    if (not message.IsInitialized() or not 0 < stamp <= now + 15 or now - stamp > FRESH
            or message.header.incrementality != pb.FeedHeader.FULL_DATASET):
        return clear()
    out = clear(stamp)
    for entity in message.entity:
        if entity.is_deleted or not entity.HasField("trip_update"):
            continue
        update = entity.trip_update
        known = index.get(update.trip.trip_id)
        if not known or update.trip.schedule_relationship != pb.TripDescriptor.SCHEDULED:
            continue
        if update.HasField("timestamp") and not now - FRESH <= update.timestamp <= now + 15:
            continue
        route, direction, stop_id, sequence, seconds = known
        for stop in update.stop_time_update:
            has_seq, has_id = stop.HasField("stop_sequence"), stop.HasField("stop_id")
            if ((not has_seq and not has_id) or (has_seq and stop.stop_sequence != sequence)
                    or (has_id and stop.stop_id != stop_id)
                    or stop.schedule_relationship != pb.TripUpdate.StopTimeUpdate.SCHEDULED
                    or not stop.HasField("departure")):
                continue
            dep = stop.departure
            if dep.HasField("uncertainty") and dep.uncertainty < 0:
                continue
            if update.trip.start_date:
                try:
                    start = datetime.strptime(update.trip.start_date, "%Y%m%d").replace(tzinfo=JST)
                except ValueError:
                    continue
                scheduled = int((start + timedelta(seconds=seconds)).timestamp())
            elif dep.HasField("time") and dep.HasField("delay"):
                scheduled = dep.time - dep.delay
                service = datetime.fromtimestamp(scheduled, JST)
                if (service.hour * 3600 + service.minute * 60 + service.second) != seconds % 86400:
                    continue
            elif dep.HasField("time"):
                # Near-term absolute prediction: nearest JST service-day start.
                start = datetime.fromtimestamp(dep.time, JST).replace(hour=0, minute=0, second=0)
                choices = [int((start + timedelta(days=d, seconds=seconds)).timestamp()) for d in (-2, -1, 0, 1)]
                scheduled = min(choices, key=lambda t: abs(t - dep.time))
            else:
                continue
            if not dep.HasField("time") and not dep.HasField("delay"):
                continue
            expected = dep.time if dep.HasField("time") else scheduled + dep.delay
            if not now <= expected <= now + 5400 or abs(expected - scheduled) > 7200:
                continue
            row = {"route": route, "scheduled": scheduled, "expected": expected, "delaySeconds": expected - scheduled}
            current = out["directions"].get(direction)
            if current is None or (expected, scheduled, route) < (current["expected"], current["scheduled"], current["route"]):
                out["directions"][direction] = row
    return out


def fetch(url, key, cap):
    try:
        with urlopen(url + "?" + urlencode({"acl:consumerKey": key}), timeout=5) as response:
            data = response.read(cap + 1)
            if len(data) > cap:
                raise ValueError("Feed exceeds download limit")
            return data
    except Exception:
        # Do not include a credential-bearing URL in logs or client errors.
        raise RuntimeError("ODPT feed unavailable") from None


def get_live():
    global _static_cache, _live_cache
    key = os.environ.get("ODPT_CONSUMER_KEY")
    if not key:
        return clear()
    with _lock:
        now = int(time.time())
        if now - _live_cache[0] < 15:
            return _live_cache[1]
        result = clear()
        try:
            if now - _static_cache[0] >= 3600:
                _static_cache = (now, load_index(fetch(STATIC_URL, key, 30_000_000)))
            raw = fetch(TRIP_URL, key, 8_000_000)
            result = predictions(raw, _static_cache[1], int(time.time()))
        except Exception:
            # UI keeps the official link and its existing scheduled countdown.
            pass
        _live_cache = (now, result)
        return result


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(get_live()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "public, max-age=10, s-maxage=15")
        self.send_header("Access-Control-Allow-Origin", "https://yossssy.github.io")
        self.end_headers()
        self.wfile.write(body)
