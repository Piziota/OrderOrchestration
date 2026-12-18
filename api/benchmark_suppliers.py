"""Run from api/. Does not write records, create orders or dial numbers."""
import asyncio
import json
import time

from app.config import settings
from app.directory import discover
from app.integrations import grok

CASES = [
    ("DC01 cold rolled sheet 2 mm", "kg"), ("304 stainless tube 25 mm", "m"),
    ("316L stainless plate 4 mm", "kg"), ("6082 T6 aluminium bar 30 mm", "m"),
    ("S235JR angle 40x40 mm", "m"), ("M8x30 class 8.8 hex bolts", "pcs"),
    ("M10 DIN 934 nuts", "pcs"), ("6204-2RS bearings", "pcs"),
    ("EPDM sheet 3 mm", "m"), ("POM-C rod 20 mm", "m"),
    ("PTFE sheet 2 mm", "m"), ("polycarbonate glazing 6 mm", "m"),
    ("Cu-ETP copper busbar 20x3 mm", "m"), ("CW614N brass rod 12 mm", "m"),
    ("galvanized DX51D sheet 1 mm", "kg"), ("NBR O-ring 20x2 mm", "pcs"),
    ("HDPE pipe 32 mm PN16", "m"), ("DIN 125 M8 washers", "pcs"),
    ("aluminium profile 40x40 mm", "m"), ("industrial cable H07RN-F 3G2.5", "m"),
]


async def main():
    if not settings.mock_grok and not settings.xai_api_key:
        raise SystemExit("Set XAI_API_KEY to run the live benchmark")
    for spec, unit in CASES:
        started = time.monotonic()
        m = dict(name=spec, canonical_name=spec.lower(), spec=spec, qty=100, unit=unit)
        try:
            raw = await grok.find_suppliers(m, "Vienna, Austria", [], 10)
            rows, links = await discover(raw, m, "Vienna, Austria")
            result = dict(candidates=len(rows), matched=sum(r["verification_status"] == "phone_matched"
                          for r in rows), sources=[l["product_url"] for l in links])
        except Exception as exc:
            result = dict(error=type(exc).__name__)
        print(json.dumps(dict(spec=spec, mock=settings.mock_grok,
                              seconds=round(time.monotonic()-started, 2), **result)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
