"""Mazed client: start a supplier call, receive the result by webhook.

MOCK_MAZED=true does not call anyone. It builds a fake CallResult right away
and hands it to the same handler the real webhook uses, so the rest of the
flow cannot tell the difference.

Real mode: TODO(mazed-stream) fill in `start_call` from the Mazed API docs
(endpoint, auth header, agent id, how to pass the script variables and the
webhook URL). Keep the safety check: never dial a number that is not in
ALLOWED_CALL_NUMBERS.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import httpx

from ..config import settings

CALL_SCRIPT = """You are calling {supplier} on behalf of a manufacturing buyer.
We are sourcing {qty} {unit} of {material}, needed by {needed_by}.
Ask, one at a time, and confirm each answer:
1. Unit price and total price in EUR
2. Earliest delivery date
3. Lead time in days
4. Payment terms (advance, net 30, on delivery)
5. Minimum order quantity
Be polite and brief. Do not commit to buying. Thank them and end the call."""

# Shape we expect Mazed to post back (map their payload to this in the webhook):
RESULT_FIELDS = ["unit_price_eur", "delivery_date", "lead_time_days",
                 "payment_terms", "min_order_qty", "summary", "transcript"]


class CallNotAllowed(Exception):
    pass


def script_for(job: dict) -> str:
    return CALL_SCRIPT.format(supplier=job["supplier"]["name"], qty=job["qty"],
                              unit=job["unit"], material=job["material_name"],
                              needed_by=job["needed_by"])


async def start_call(job: dict) -> dict | None:
    """Start a call. Mock mode returns the CallResult dict immediately;
    real mode returns None and the result arrives at POST /webhooks/mazed."""
    if settings.mock_mazed:
        return mock_result(job)

    phone = job["supplier"]["phone"]
    if phone not in settings.allowed_call_numbers:
        raise CallNotAllowed(f"{phone} is not in ALLOWED_CALL_NUMBERS")

    # TODO(mazed-stream): replace with the real Mazed request.
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{settings.mazed_base_url}/calls",
            headers={"Authorization": f"Bearer {settings.mazed_api_key}"},
            json={
                "agent_id": settings.mazed_agent_id,
                "to": phone,
                "prompt": script_for(job),
                "metadata": {"call_id": job["id"]},
                "webhook_url": f"{settings.public_api_url}/webhooks/mazed",
            },
        )
        r.raise_for_status()
    return None


def parse_webhook(payload: dict) -> dict:
    """Map Mazed's webhook payload to our CallResult shape.
    TODO(mazed-stream): adjust the keys once the real payload is known."""
    data = payload.get("data", payload)
    return {
        "call_id": data.get("metadata", {}).get("call_id") or data.get("call_id"),
        "status": data.get("status", "completed"),
        **{k: data.get(k) for k in RESULT_FIELDS},
    }


def mock_result(job: dict) -> dict:
    rng = random.Random(job["id"])
    if rng.random() < 0.1:
        return {"call_id": job["id"], "status": "no_answer"}
    lead = rng.choice([5, 7, 10, 14, 21])
    base = {"kg": 2.8, "m": 6.5, "pcs": 0.12}.get(job["unit"], 3.0)
    return {
        "call_id": job["id"],
        "status": "completed",
        "unit_price_eur": round(base * rng.uniform(0.85, 1.25), 2),
        "delivery_date": (date.today() + timedelta(days=lead)).isoformat(),
        "lead_time_days": lead,
        "payment_terms": rng.choice(["Net 30", "50% advance", "On delivery", "Net 14"]),
        "min_order_qty": rng.choice(["None", "100 units", "500 kg"]),
        "summary": f"Mock call with {job['supplier']['name']}: quoted and confirmed.",
        "transcript": None,
    }
