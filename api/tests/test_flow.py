"""End-to-end test of the whole flow in mock mode. This is the "mock run" gate
in TASKS.md: it must pass before any real tool is switched on.

Run:  cd api && pytest -q
"""

import os

os.environ.setdefault("MOCK_GROK", "true")
os.environ.setdefault("MOCK_MAZED", "true")
os.environ.setdefault("MOCK_CHAIN", "true")
os.environ["SUPABASE_URL"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.store import store  # noqa: E402

client = TestClient(app)


def new_order(customer: str, buyer: str) -> dict:
    r = client.post("/orders", json={"customer": customer, "product": "Bracket assemblies",
                                     "quantity": 500, "due_date": "2027-02-15",
                                     "buyer_id": buyer})
    assert r.status_code == 200, r.text
    return r.json()


def test_full_flow_order_to_paid():
    store.reset()
    order = new_order("BMW", "buyer-a")
    assert order["status"] == "awaiting_pick"
    assert len(order["materials"]) == 3

    comp = client.get(f"/orders/{order['id']}/comparison").json()
    selections = []
    for m in comp["materials"]:
        assert m["quotes"], "every material should have at least one quote"
        selections.append({"material_id": m["material_id"],
                           "quote_id": m["recommended_quote_id"]})

    r = client.post(f"/orders/{order['id']}/selections", json={"selections": selections})
    assert r.status_code == 200, r.text
    assert all(po["tx_hash"].startswith("0x") for po in r.json())

    assert client.post(f"/orders/{order['id']}/status", json={"status": "shipped"}).status_code == 200
    final = client.post(f"/orders/{order['id']}/status", json={"status": "delivered"}).json()
    assert final["status"] == "paid"


def test_overlap_and_quote_reuse():
    store.reset()
    new_order("BMW", "buyer-a")
    second = new_order("Audi", "buyer-b")

    overlaps = client.get("/overlaps").json()
    assert overlaps, "two open orders with the same materials should overlap"
    assert set(overlaps[0]["buyer_ids"]) == {"buyer-a", "buyer-b"}

    comp = client.get(f"/orders/{second['id']}/comparison").json()
    reused = [q for m in comp["materials"] for q in m["quotes"] if q["reused"]]
    assert reused, "second order should reuse fresh quotes instead of calling again"

    r = client.post(f"/overlaps/{overlaps[0]['id']}/combine")
    assert r.json()["combined"] is True


def test_notes_and_activity_feed():
    store.reset()
    client.post("/notes", json={"author": "buyer-a", "body": "Always 5 days late",
                                "supplier": "Donau Metall GmbH"})
    new_order("BMW", "buyer-a")
    feed = client.get("/activity").json()
    kinds = {a["actor_type"] for a in feed}
    assert kinds == {"human", "agent"}
    board = client.get("/team/board").json()
    assert any(b["orders"] for b in board)
