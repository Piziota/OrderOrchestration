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


def place_recommended(order_id: str) -> list[dict]:
    comp = client.get(f"/orders/{order_id}/comparison").json()
    sel = [{"material_id": m["material_id"], "quote_id": m["recommended_quote_id"]}
           for m in comp["materials"]]
    r = client.post(f"/orders/{order_id}/selections", json={"selections": sel})
    assert r.status_code == 200, r.text
    return r.json()


def test_master_agent_briefs_each_material_agent():
    store.reset()
    order = new_order("BMW", "buyer-a")
    assert all(m["search_brief"] for m in order["materials"])


def test_material_agents_use_supplier_history():
    store.reset()
    first = new_order("BMW", "buyer-a")
    pos = place_recommended(first["id"])
    steel_supplier = next(p["supplier"] for p in pos if p["material_canonical"] == "steel sheet 2mm")

    # Expire quotes so the second order must call again and use history, not quote reuse.
    for q in store.tables["quotes"]:
        q["quoted_at"] = "2020-01-01T00:00:00+00:00"

    second = new_order("Audi", "buyer-b")
    steel = next(m for m in second["materials"] if m["canonical_name"] == "steel sheet 2mm")
    calls = [c for c in second["calls"] if c["material_id"] == steel["id"]]
    assert calls[0]["supplier"]["name"] == steel_supplier, "known supplier is called first"
    assert calls[0]["supplier"]["previous_orders"] == 1
    assert all(c["supplier"]["previous_orders"] == 0 for c in calls[1:]), "rest are new suppliers"

    feed = [a["action"] for a in client.get("/activity").json()]
    assert any(a.startswith("History: ordered steel sheet 2mm before") for a in feed)


def test_grok_responses_parsing():
    from app.integrations.grok import _extract_text, _parse_json
    reply = {"output": [{"type": "web_search_call"},
                        {"type": "message", "content": [
                            {"type": "output_text", "text": "Here you go:\n```json\n{\"suppliers\": []}\n```"}]}]}
    assert _parse_json(_extract_text(reply)) == {"suppliers": []}
    assert _parse_json(_extract_text({"output_text": '{"a": 1}'})) == {"a": 1}
