"""End-to-end test of the whole flow in mock mode. This is the "mock run" gate
in TASKS.md: it must pass before any real tool is switched on.

Run:  cd api && pytest -q
"""

import os
import pytest

for switch in ("MOCK_GROK", "MOCK_MAZED", "MOCK_CHAIN"):
    os.environ[switch] = "true"
os.environ["SUPABASE_URL"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.store import store  # noqa: E402

from app.config import settings

TOKEN = "a" * 40
settings.buyer_tokens = f"buyer-a:{TOKEN},buyer-b:{'b' * 40}"
client = TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})


@pytest.fixture(autouse=True)
def stable_mock_quotes(monkeypatch):
    # Stable supplier outcomes across runs, without making job IDs predictable.
    from app.integrations import mazed
    original = mazed.mock_result

    def result(job):
        sample = original({**job, "id": job["supplier"]["phone"]})
        return {**sample, "call_id": job["id"]}

    monkeypatch.setattr(mazed, "mock_result", result)


def new_order(customer: str, buyer: str, approve=True) -> dict:
    headers = {"Authorization": "Bearer " + buyer[-1] * 40}
    r = client.post("/orders", headers=headers, json={"customer": customer, "product": "Bracket assemblies",
                                     "quantity": 500, "due_date": "2027-02-15",
                                     "buyer_id": buyer})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sourcing"
    r = client.post(f"/orders/{r.json()['id']}/source", headers=headers)
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["status"] == "awaiting_approval" and not draft["calls"]
    if not approve:
        return draft
    r = client.post(f"/orders/{draft['id']}/approve", headers=headers)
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

    for index, po in enumerate(r.json()):
        for status in ("shipped", "delivered"):
            final = client.post(f"/orders/{order['id']}/status",
                                json={"status": status, "purchase_order_id": po["id"]}).json()
        if index < len(r.json()) - 1:
            assert final["status"] != "paid"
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


def test_cannot_supply_quotes_are_never_recommended_or_orderable(monkeypatch):
    from app.integrations import mazed
    original = mazed.mock_result

    def refuse_first(job):
        if job["supplier"]["phone"].endswith("0"):
            return {"call_id": job["id"], "status": "completed", "can_supply": False}
        return original(job)

    monkeypatch.setattr(mazed, "mock_result", refuse_first)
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
                                  "extracted": {"can_supply": "yes", "total_price_eur": "1,500.00 EUR",
                                                "lead_time_days": 15,
                                                "payment_terms": "50% advance, 50% 30 days after delivery"}}})
    assert res["call_id"] == "call-1" and res["can_supply"] is True
    assert res["total_price_eur"] == 1500.0 and res["unit_price_eur"] is None


@pytest.mark.parametrize("price,expected", [
    ("2,50 EUR", 2.5), ("€1.250,50", 1250.5), ("1,250.50", 1250.5), (1.234, 1.234)
])
def test_local_prices(price, expected):
    from app.integrations.mazed import _num
    assert _num(price) == expected


@pytest.mark.parametrize("price", ["1,500", "1.500", "1,23,4", -1, 0, "NaN", "6 USD"])
def test_invalid_prices(price):
    from app.integrations.mazed import _num
    with pytest.raises(ValueError):
        _num(price)


def test_access_and_approval():
    store.reset()
    assert TestClient(app).get("/orders").status_code == 401
    body = {"customer": "A", "product": "brackets", "quantity": 10,
            "due_date": "2027-01-10", "buyer_id": "buyer-b"}
    assert client.post("/orders", json=body).status_code == 403
    body["buyer_id"] = "buyer-a"
    draft = client.post("/orders", json=body).json()
    path = "/orders/" + draft["id"]
    other = {"Authorization": "Bearer " + "b" * 40}
    assert client.post(path + "/source", headers=other).status_code == 403
    assert client.post(path + "/source").status_code == 200
    assert client.post(path + "/approve", headers=other).status_code == 403
    assert not store.tables["call_jobs"]
    assert client.post(path + "/approve").status_code == 200
    assert client.post(path + "/approve").status_code == 409
    assert client.post(path + "/status", json={"purchase_order_id": "missing",
                                               "status": "delivered"}).status_code == 400
    assert client.get(path).json()["status"] == "awaiting_pick"


def test_invalid_batch_cannot_create_partial_orders():
    store.reset()
    first = new_order("A", "buyer-a")
    second = new_order("B", "buyer-a")
    path = "/orders/" + first["id"]
    picks = [{"material_id": m["id"], "quote_id": m["recommended_quote_id"]}
             for m in first["materials"]]
    for invalid in [[], picks[:-1], picks + picks[:1],
                    picks[:-1] + [dict(picks[-1], quote_id=second["materials"][-1]["recommended_quote_id"])]]:
        assert client.post(path + "/selections", json={"selections": invalid}).status_code == 400
        assert not store.tables["purchase_orders"]
    po = place_recommended(first["id"])[0]
    assert client.post(path + "/selections", json={"selections": picks}).status_code == 409
    body = {"purchase_order_id": po["id"], "status": "delivered"}
    assert client.post(path + "/status", json=body).status_code == 400
    body["status"] = "shipped"
    assert client.post(path + "/status", json=body).status_code == 200
    assert client.post(path + "/status", json=body).status_code == 400


def test_webhook_queue_and_timeout(monkeypatch):
    from app.integrations import mazed

    async def accepted(job):
        return None

    store.reset()
    monkeypatch.setattr(mazed, "start_call", accepted)
    monkeypatch.setattr(settings, "max_calls_per_material", 1)
    monkeypatch.setattr(settings, "mazed_max_concurrent_calls", 2)
    order = new_order("A", "buyer-a")
    jobs = store.tables["call_jobs"]
    assert [j["status"] for j in jobs] == ["pending", "pending", "queued"]
    url = "/webhooks/mazed"
    headers = {"x-webhook-secret": "test-key"}
    data = {"call_id": jobs[0]["id"], "status": "completed", "can_supply": True,
            "unit_price_eur": "2,50 EUR"}
    monkeypatch.setattr(settings, "mazed_webhook_secret", "")
    assert client.post(url, json=data, headers=headers).status_code == 401
    monkeypatch.setattr(settings, "mazed_webhook_secret", "test-key")
    assert client.post(url, json=data).status_code == 401
    for changes in [{"status": "ringing"}, {"can_supply": None}, {"total_price_eur": 999999}]:
        assert client.post(url, json={**data, **changes}, headers=headers).status_code == 422
    for _ in range(2):
        assert client.post(url, json=data, headers=headers).status_code == 200
    assert len(store.tables["quotes"]) == 1
    assert [j["status"] for j in jobs] == ["completed", "pending", "pending"]
    for job in jobs[1:]:
        job["started_at"] = "2020-01-01T00:00:00+00:00"
    assert client.post("/calls/tick").status_code == 200
    assert jobs[1]["status"] == jobs[2]["status"] == "no_answer"
    assert client.get("/orders/" + order["id"]).json()["status"] == "awaiting_pick"


def test_expired_or_changed_requirements_are_not_reused():
    store.reset()
    new_order("A", "buyer-a")
    for q in store.tables["quotes"]:
        q["quote_valid_until"] = "2020-01-01"
    assert len(new_order("B", "buyer-b")["calls"]) == 30
    for m in store.tables["materials"]:
        m["spec"] = "Different grade"
    assert len(new_order("C", "buyer-b")["calls"]) == 30


def test_expiration_blocks_selection_and_other_buyer_cannot_purchase():
    store.reset()
    order = new_order("A", "buyer-a")
    path = "/orders/" + order["id"] + "/selections"
    picks = [{"material_id": m["id"], "quote_id": m["recommended_quote_id"]}
             for m in order["materials"]]
    other = {"Authorization": "Bearer " + "b" * 40}
    assert client.post(path, headers=other, json={"selections": picks}).status_code == 403
    q = next(q for q in store.tables["quotes"] if q["id"] == picks[-1]["quote_id"])
    q["quote_valid_until"] = "2020-01-01"
    assert client.post(path, json={"selections": picks}).status_code == 400
    assert not store.tables["purchase_orders"]


def test_team_phone_guard(monkeypatch):
    import asyncio
    from app.integrations import mazed
    monkeypatch.setattr(settings, "mock_mazed", False)
    monkeypatch.setattr(settings, "allowed_call_numbers", [])
    with pytest.raises(mazed.CallNotAllowed):
        asyncio.run(mazed.start_call({"supplier": {"phone": "not-allowed"}}))


def test_outgoing_mazed_request_uses_team_number_and_job_metadata(monkeypatch):
    import asyncio
    import httpx
    from app.integrations import mazed

    seen = {}

    class FakeClient:
        def __init__(self, timeout):
            assert timeout > 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, headers, json):
            seen.update(json)
            assert url == "https://provider.invalid/calls"
            assert headers["Authorization"] == "Bearer test"
            return httpx.Response(202, request=httpx.Request("POST", url))

    monkeypatch.setattr(mazed.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "mock_mazed", False)
    monkeypatch.setattr(settings, "allowed_call_numbers", ["+12025550123"])
    monkeypatch.setattr(settings, "mazed_api_key", "test")
    monkeypatch.setattr(settings, "mazed_base_url", "https://provider.invalid")
    monkeypatch.setattr(settings, "public_api_url", "https://demo.invalid")
    job = {"id": "call-test", "supplier": {"name": "Demo", "phone": "+12025550123"},
           "material_name": "steel", "spec": "DC01", "qty": 10, "unit": "kg",
           "needed_by": "2027-02-01"}
    assert asyncio.run(mazed.start_call(job)) is None
    assert seen["to"] == "+12025550123"
    assert seen["metadata"] == {"call_id": "call-test"}
    assert seen["variables"]["spec"] == "DC01"
    assert seen["webhook_url"] == "https://demo.invalid/webhooks/mazed"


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
        asyncio.run(pipeline.dispatch_call(job))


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


def test_supplier_directory_reuses_distinct_companies(monkeypatch):
    from app.integrations import grok
    store.reset()
    new_order("A", "buyer-a", approve=False)
    contacts = client.get("/suppliers").json()
    assert len(contacts) == 10 and all(len(c["materials"]) == 3 for c in contacts)
    assert all(c["verification_status"] == "mock" for c in contacts)
    assert TestClient(app).get("/suppliers").status_code == 401

    async def unexpected(*args):
        raise AssertionError("Should use saved directory")

    monkeypatch.setattr(grok, "find_suppliers", unexpected)
    new_order("B", "buyer-b", approve=False)
    assert len(store.tables["supplier_materials"]) == 30
    assert not store.tables["call_jobs"]


def test_directory_contact_checks_and_isolation(monkeypatch):
    import asyncio
    from app import directory
    store.reset()
    monkeypatch.setattr(settings, "mock_grok", False)

    async def fixture_page(url):
        return '<a href="tel:+43-1-1234567">Office</a><script>+4315555555</script>'

    monkeypatch.setattr(directory, "fetch_page", fixture_page)
    m = {"canonical_name": "steel", "spec": "DC01"}
    contact = {"name": "Steel", "phone": "+4311234567", "source_url": "https://steel.example/contact"}
    leads = [contact, contact, dict(contact, source_url="file:///example"),
             dict(contact, name="Other", phone="+4315555555", verification_status="phone_matched")]
    saved = asyncio.run(directory.save(leads, m, "Vienna"))
    assert [r["verification_status"] for r in saved] == ["phone_matched", "unconfirmed"]
    assert len(asyncio.run(directory.cached(m, "Vienna"))) == 1
    assert not asyncio.run(directory.cached(m, "Linz"))
    assert not asyncio.run(directory.cached(dict(m, spec="DC04"), "Vienna"))
    monkeypatch.setattr(settings, "mock_grok", True)
    assert not asyncio.run(directory.cached(m, "Vienna"))


def test_directory_rejects_nonpublic_addresses():
    import asyncio
    from app.directory import fetch_page
    assert asyncio.run(fetch_page("https://127.0.0.1/contact")) == ""
    assert asyncio.run(fetch_page("https://169.254.169.254/")) == ""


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


def test_club_orders_into_one_parcel():
    store.reset()
    a = new_order("BMW", "buyer-a")
    b = new_order("Audi", "buyer-b")

    view = client.get("/shipping").json()
    assert {l["buyer_id"] for l in view["lines"]} == {"buyer-a", "buyer-b"}
    assert all(l["supplier"] and l["stage"] in ("quoted", "candidate", "ordered") for l in view["lines"])
    assert view["clubs"], "same product from the same supplier in two orders should be clubbable"
    club = view["clubs"][0]
    assert set(club["order_ids"]) == {a["id"], b["id"]} and club["same_product"]

    bad = client.post("/shipments", json={"material_ids": club["material_ids"][:1]})
    assert bad.status_code == 400

    r = client.post("/shipments", json={"material_ids": club["material_ids"]})
    assert r.status_code == 200, r.text
    ship = r.json()
    assert ship["supplier"] == club["supplier"] and ship["status"] == "planned"
    assert set(ship["buyer_ids"]) == {"buyer-a", "buyer-b"}

    again = client.post("/shipments", json={"material_ids": club["material_ids"]})
    assert again.status_code == 400, "a line can only be in one parcel"

    after = client.get("/shipping").json()
    assert after["shipments"][0]["id"] == ship["id"]
    assert all(l["shipment_id"] == ship["id"] for l in after["lines"] if l["material_id"] in club["material_ids"])
    feed = client.get("/activity?limit=1000").json()
    assert any("one parcel" in x["action"] for x in feed)
