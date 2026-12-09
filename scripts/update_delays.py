"""Collect the public official stop pages; never infer a missing delay."""
import json
import re
import unicodedata
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

STOPS = {
    "katayama": ("00111009", "000000002394"),
    "oizumi": ("00110253", "000000000620"),
}

class BusCards(HTMLParser):
    def __init__(self):
        super().__init__()
        self.card = None
        self.cards = []
        self.in_time = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "button":
            self.card = {"text": [], "times": []}
        if self.card is not None and tag == "time" and attrs.get("datetime"):
            self.card["times"].append(attrs["datetime"])

    def handle_data(self, text):
        if self.card is not None:
            self.card["text"].append(text)

    def handle_endtag(self, tag):
        if tag == "button" and self.card is not None:
            self.cards.append(self.card)
            self.card = None

def parse_trips(html):
    parser = BusCards()
    parser.feed(html)
    trips = []
    for card in parser.cards:
        text = unicodedata.normalize("NFKC", "".join(card["text"]))
        route = re.search(r"[<〈《＜]泉30(?:([-−ー‐–]2))?[>〉》＞]", text)
        if not route or not card["times"] or "定刻" not in text:
            continue
        # The first <time> is explicitly labelled 定刻; predictions follow it.
        scheduled = datetime.fromisoformat(card["times"][0])
        if scheduled.tzinfo is None:
            continue
        delay = re.search(r"約\s*(?:(\d+)\s*時間)?\s*(\d+)\s*分遅れ", text)
        if delay:
            minutes = int(delay.group(1) or 0) * 60 + int(delay.group(2))
        elif "遅れなし" in text:
            minutes = 0
        else:
            continue
        if minutes >= 1440:
            continue
        trips.append({
            "route": "泉30-2" if route.group(1) else "泉30",
            "scheduledAt": scheduled.isoformat(),
            "delayMinutes": minutes,
        })
    if "バス位置情報" not in html:
        raise ValueError("Official stop page was not returned")
    return trips

def main():
    directions = {}
    for direction, (stop, pole) in STOPS.items():
        url = ("https://transfer-cloud.navitime.biz/seibubus/approachings"
               f"?departure-busstop={stop}&pole={pole}")
        try:
            request = Request(url, headers={"User-Agent": "bus-timetable/1.0"})
            with urlopen(request, timeout=30) as response:
                html = response.read().decode("utf-8")
            directions[direction] = {
                "updatedAt": datetime.now(timezone.utc).isoformat(),
                "trips": parse_trips(html),
            }
            print(direction, len(directions[direction]["trips"]), "official trips")
        except Exception as exc:
            print(direction, "unavailable:", str(exc))
            directions[direction] = {"updatedAt": None, "trips": []}
    Path("realtime.json").write_text(
        json.dumps({"directions": directions}, ensure_ascii=False),
        encoding="utf-8",
    )

if __name__ == "__main__":
    main()
