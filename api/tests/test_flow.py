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


def new_order(customer: str, buyer: str, approve: bool = True) -> dict:
    """Create an order; by default also approve it like a buyer would."""
    r = client.post("/orders", json={"customer": customer, "product": "Bracket assemblies",
                                     "quantity": 500, "due_date": "2027-02-15",
                                     "buyer_id": buyer})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sourcing"
    r = client.post(f"/orders/{r.json()['id']}/source")
    assert r.status_code == 200, r.text
    order = r.json()
    assert order["status"] == "awaiting_approval"
    if not approve:
        return order
    r = client.post(f"/orders/{order['id']}/approve?buyer={buyer}")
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
    feed = client.get("/activity?limit=1000").json()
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

    feed = [a["action"] for a in client.get("/activity?limit=1000").json()]
    assert any(a.startswith("History: ordered steel sheet 2mm before") for a in feed)


def test_grok_responses_parsing():
    from app.integrations.grok import _extract_text, _parse_json
    reply = {"output": [{"type": "web_search_call"},
                        {"type": "message", "content": [
                            {"type": "output_text", "text": "Here you go:\n```json\n{\"suppliers\": []}\n```"}]}]}
    assert _parse_json(_extract_text(reply)) == {"suppliers": []}
    assert _parse_json(_extract_text({"output_text": '{"a": 1}'})) == {"a": 1}


def test_calls_carry_spec_and_respect_call_limit(monkeypatch):
    from app.config import settings
    store.reset()
    monkeypatch.setattr(settings, "max_calls_per_material", 4)
    order = new_order("BMW", "buyer-a")
    assert all(m["spec"] for m in order["materials"])
    for m in order["materials"]:
        calls = [c for c in order["calls"] if c["material_id"] == m["id"]]
        assert len(calls) == 4
        assert all(c["spec"] == m["spec"] for c in calls)
    feed = [a["action"] for a in client.get("/activity?limit=1000").json()]
    assert any(a.startswith("Listed 10 suppliers, calling the first 4") for a in feed)


def test_cannot_supply_quotes_are_never_recommended_or_orderable():
    store.reset()
    order = new_order("BMW", "buyer-a")
    comp = client.get(f"/orders/{order['id']}/comparison").json()
    refused = [(m, q) for m in comp["materials"] for q in m["quotes"] if not q["can_supply"]]
    assert refused, "mock should produce at least one 'cannot supply' answer across 30 calls"
    for m, q in refused:
        assert m["recommended_quote_id"] != q["id"]
    m, q = refused[0]
    r = client.post(f"/orders/{order['id']}/selections",
                    json={"selections": [{"material_id": m["material_id"], "quote_id": q["id"]}]})
    assert r.status_code == 400


def test_mazed_webhook_parsing_total_price_only():
    from app.integrations.mazed import parse_webhook
    res = parse_webhook({"data": {"metadata": {"call_id": "call-1"}, "status": "completed",
                                  "extracted": {"can_supply": "yes", "total_price_eur": "1,500 EUR",
                                                "lead_time_days": 15,
                                                "payment_terms": "50% advance, 50% 30 days after delivery"}}})
    assert res["call_id"] == "call-1" and res["can_supply"] is True
    assert res["total_price_eur"] == 1500.0 and res["unit_price_eur"] is None


def test_nothing_is_called_before_approval():
    store.reset()
    order = new_order("BMW", "buyer-a", approve=False)
    assert order["calls"] == []
    plan = client.get(f"/orders/{order['id']}/plan").json()
    for m in plan["materials"]:
        assert m["spec"] and m["search_brief"]
        assert len(m["suppliers"]) == 10
        assert all(s["phone"] for s in m["suppliers"])
    # comparison and selections are not possible yet
    assert client.post(f"/orders/{order['id']}/selections", json={"selections": []}).status_code == 409


def test_buyer_edits_change_the_calls():
    from app.config import settings
    store.reset()
    order = new_order("BMW", "buyer-a", approve=False)
    plan = client.get(f"/orders/{order['id']}/plan").json()
    steel = next(m for m in plan["materials"] if m["canonical_name"] == "steel sheet 2mm")
    chosen = list(reversed(steel["suppliers"][:3]))  # keep 3, reverse the call order
    chosen.append({"name": "Buyer Added GmbH", "phone": "+431999"})
    r = client.put(f"/orders/{order['id']}/plan?buyer=buyer-a", json={"materials": [
        {"material_id": steel["id"], "spec": "DC04 instead of DC01, 2 mm", "suppliers": chosen}]})
    assert r.status_code == 200, r.text

    approved = client.post(f"/orders/{order['id']}/approve?buyer=buyer-a").json()
    calls = [c for c in approved["calls"] if c["material_id"] == steel["id"]]
    assert [c["supplier"]["name"] for c in calls] == [s["name"] for s in chosen][:settings.max_calls_per_material]
    assert all(c["spec"] == "DC04 instead of DC01, 2 mm" for c in calls)

    feed = client.get("/activity?limit=1000").json()
    assert any(a["actor_type"] == "human" and a["action"].startswith("Approved") for a in feed)
    # approving twice or editing after approval is refused
    assert client.post(f"/orders/{order['id']}/approve").status_code == 409
    assert client.put(f"/orders/{order['id']}/plan", json={"materials": []}).status_code == 409


def test_dispatch_refuses_unapproved_order():
    import asyncio
    import pytest
    from app.agents import pipeline
    store.reset()
    order = new_order("BMW", "buyer-a", approve=False)
    job = {"id": "call-x", "order_id": order["id"], "supplier": {"name": "X", "phone": "1"},
           "material_name": "Steel"}
    with pytest.raises(PermissionError):
        asyncio.run(pipeline.dispatch_call(job, asyncio.Semaphore(1)))


def test_agent_failure_marks_order_failed(monkeypatch):
    from app.integrations import grok

    async def boom(order):
        raise grok.GrokError("Grok API 400: model not found")

    store.reset()
    monkeypatch.setattr(grok, "plan_materials", boom)
    r = client.post("/orders", json={"customer": "X", "product": "Y", "quantity": 1,
                                     "due_date": "2027-01-01", "buyer_id": "buyer-a"})
    assert r.status_code == 200
    assert r.json()["status"] == "failed"
    feed = client.get("/activity?limit=50").json()
    assert any("model not found" in a["action"] for a in feed)


def test_one_failed_search_does_not_fail_the_order(monkeypatch):
    from app.integrations import grok
    real = grok.find_suppliers

    async def flaky(material, location, known, n):
        if material["canonical_name"] == "m8 bolt zinc":
            import httpx
            raise httpx.ReadTimeout("")
        return await real(material, location, known, n)

    store.reset()
    monkeypatch.setattr(grok, "find_suppliers", flaky)
    order = new_order("BMW", "buyer-a", approve=False)
    assert order["status"] == "awaiting_approval"
    plan = client.get(f"/orders/{order['id']}/plan").json()
    bolts = next(m for m in plan["materials"] if m["canonical_name"] == "m8 bolt zinc")
    assert bolts["suppliers"] == []
    feed = [a["action"] for a in client.get("/activity?limit=100").json()]
    assert any("Search failed (ReadTimeout)" in a for a in feed)


def test_per_material_sourcing_is_idempotent():
    store.reset()
    r = client.post("/orders", json={"customer": "X", "product": "Brackets", "quantity": 10,
                                     "due_date": "2027-01-01", "buyer_id": "buyer-a"}).json()
    mats = r["materials"]
    for m in mats:
        first = client.post(f"/orders/{r['id']}/materials/{m['id']}/source").json()
        again = client.post(f"/orders/{r['id']}/materials/{m['id']}/source").json()
        assert first["sourcing_status"] == again["sourcing_status"] == "done"
        assert first["suppliers"] == again["suppliers"]
    assert client.get(f"/orders/{r['id']}").json()["status"] == "awaiting_approval"
