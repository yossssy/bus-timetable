import csv
import io
import unittest
import zipfile
from datetime import datetime

from api.realtime import JST, load_index, pb, predictions

NOW = int(datetime(2026, 12, 9, 9, 55, tzinfo=JST).timestamp())


def schedule():
    data = io.BytesIO()
    files = {
        "routes": [("route_id", "route_short_name"), ("a", "泉３０"), ("b", "泉３０－２"), ("x", "泉３１")],
        "trips": [("route_id", "trip_id"), ("a", "a"), ("b", "b"), ("x", "x")],
        "stops": [("stop_id", "stop_name"), ("k", "片山二丁目"), ("o", "大泉学園駅北口")],
        "stop_times": [
            ("trip_id", "stop_sequence", "stop_id", "departure_time"),
            ("a", 8, "k", "10:00:00"), ("a", 19, "o", "10:19:00"),
            ("b", 1, "o", "10:01:00"), ("b", 12, "k", "10:15:00"),
            ("x", 3, "k", "09:58:00"), ("x", 4, "o", "10:05:00"),
        ],
    }
    with zipfile.ZipFile(data, "w") as z:
        for name, rows in files.items():
            content = io.StringIO()
            csv.writer(content).writerows(rows)
            z.writestr(name + ".txt", content.getvalue())
    return load_index(data.getvalue())


def feed(stamp=NOW):
    msg = pb.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = stamp
    return msg


def add(msg, trip, stop, sequence, delay=None, prediction=None):
    e = msg.entity.add(id=str(len(msg.entity)))
    e.trip_update.trip.trip_id = trip
    e.trip_update.trip.start_date = "20261209"
    s = e.trip_update.stop_time_update.add(stop_id=stop, stop_sequence=sequence)
    if delay is not None:
        s.departure.delay = delay
    if prediction is not None:
        s.departure.time = prediction
    return e.trip_update, s


class RealtimeTest(unittest.TestCase):
    def result(self, msg):
        return predictions(msg.SerializeToString(), schedule(), NOW)["directions"]

    def test_both_directions_and_departure_time_precedence(self):
        msg = feed()
        add(msg, "a", "k", 8, 180, NOW + 480)
        add(msg, "b", "o", 1, -60)
        self.assertEqual(self.result(msg)["katayama"]["delaySeconds"], 180)
        self.assertEqual(self.result(msg)["oizumi"]["delaySeconds"], -60)

    def test_stale_wrong_stops_wrong_routes_and_arrival_only(self):
        msg = feed(NOW - 91)
        add(msg, "a", "k", 8, 0)
        self.assertEqual(self.result(msg), {})
        msg = feed()
        add(msg, "a", "o", 19, 60)
        add(msg, "a", "k", 19, 60)
        add(msg, "x", "k", 3, 60)
        _, s = add(msg, "a", "k", 8)
        s.arrival.delay = 120
        self.assertEqual(self.result(msg), {})

    def test_cancelled_skipped_and_stale_trip_timestamp(self):
        msg = feed()
        t, _ = add(msg, "a", "k", 8, 0)
        t.trip.schedule_relationship = pb.TripDescriptor.CANCELED
        _, s = add(msg, "a", "k", 8, 0)
        s.schedule_relationship = pb.TripUpdate.StopTimeUpdate.SKIPPED
        t, _ = add(msg, "b", "o", 1, 0)
        t.timestamp = NOW - 91
        self.assertEqual(self.result(msg), {})
