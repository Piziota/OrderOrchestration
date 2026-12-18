"""Mazed client: the AI voice agent that phones raw material suppliers.

Call flow (what the AI says and asks, in order):
  1. Introduce: buyer for a manufacturer, sourcing for a customer order.
  2. Requirement: material, exact spec (e.g. "8 mm diameter, tensile strength
     1000 kg"), quantity, needed-by date.
  3. Feasibility: "Can you make or supply this to that spec?"
     - No  -> ask for the closest spec they can do, thank them, end the call.
     - Yes -> continue.
  4. Price (unit and/or total, EUR)
  5. Delivery time (days) and earliest delivery date
  6. Payment terms (e.g. 50% advance, 50% 30 days after delivery)
  7. Minimum order quantity
  8. How long the quote is valid; anything else (certificates, shipping)
  9. Read the answers back to confirm. Never commit to buying.

The answers come back as a CallResult (see RESULT_FIELDS and
docs/DATA_CONTRACTS.md). In Mazed, set these up as the agent's post-call
data extraction fields with the same names.

MOCK_MAZED=true does not call anyone: it builds a fake CallResult and hands
it to the same handler the real webhook uses.

Real mode: TODO(mazed-stream) the Mazed API docs are not public. Fill in
`start_call` and `parse_webhook` from the docs the Mazed team gives you
(endpoint, auth header, agent id, how variables are passed, webhook payload).
Keep the safety check: never dial a number that is not in ALLOWED_CALL_NUMBERS.
"""

from __future__ import annotations

import random
import re
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, timedelta

import httpx

from ..config import settings

# System prompt / instructions for the Mazed agent. {placeholders} are the
# per-call variables; pass them as Mazed dynamic variables if Mazed supports
# them, otherwise send the filled-in text as the call prompt.
CALL_SCRIPT = """You are a polite, efficient purchasing assistant calling {supplier}
on behalf of a manufacturing company. Speak in {language}. Keep it short.

The requirement:
- Material: {material}
- Specification: {spec}
- Quantity: {qty} {unit}
- Needed by: {needed_by}

Steps:
1. Say who you are and that you are sourcing material for a customer order.
2. Describe the requirement above clearly, including the exact specification.
3. Ask: "Can you supply this to that specification?"
   If NO: ask what the closest specification is that they can supply, thank
   them, and end the call.
4. If YES, ask one question at a time and wait for the answer:
   a. What is the price? Get unit price and total price in EUR.
   b. What is your delivery time? Get number of days and earliest date.
   c. What are your payment terms? (for example 50% advance, 50% after delivery)
   d. Is there a minimum order quantity?
   e. How long is this quote valid?
   f. Anything else we should know (certificates, shipping included)?
5. Read the key answers back to confirm them.
6. Do not commit to buying. Say we will confirm by email. Thank them, end the call.
If you reach voicemail, leave no message and end the call."""

# Fields the call must produce. Use the same names for Mazed's post-call
# extraction. Types: can_supply bool; prices number (EUR); lead_time_days int;
# delivery_date ISO date; the rest short text.
RESULT_FIELDS = ["can_supply", "unit_price_eur", "total_price_eur", "delivery_date",
                 "lead_time_days", "payment_terms", "min_order_qty", "quote_valid_until",
                 "alternative_spec", "notes", "summary", "transcript"]


class CallNotAllowed(Exception):
    pass


def call_variables(job: dict) -> dict:
    return {"supplier": job["supplier"]["name"], "material": job["material_name"],
            "spec": job.get("spec") or "standard", "qty": job["qty"], "unit": job["unit"],
            "needed_by": job["needed_by"], "language": settings.call_language}


def script_for(job: dict) -> str:
    return CALL_SCRIPT.format(**call_variables(job))


async def start_call(job: dict) -> dict | None:
    """Start a call. Mock mode returns the CallResult dict immediately;
    real mode returns None and the result arrives at POST /webhooks/mazed."""
    if settings.mock_mazed:
        return mock_result(job)

    phone = job["supplier"]["phone"]
    if phone not in settings.allowed_call_numbers:
        raise CallNotAllowed(f"{phone} is not in ALLOWED_CALL_NUMBERS")

    # TODO(mazed-stream): replace with the real Mazed request from their docs.
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{settings.mazed_base_url}/calls",
            headers={"Authorization": f"Bearer {settings.mazed_api_key}"},
            json={
                "agent_id": settings.mazed_agent_id,
                "to": phone,
                "variables": call_variables(job),
                "prompt": script_for(job),
                "metadata": {"call_id": job["id"]},
                "webhook_url": f"{settings.public_api_url}/webhooks/mazed",
            },
        )
        r.raise_for_status()
    return None


def _num(value):
    """String prices with one ambiguous grouping separator need clarification."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        raw = value.strip().removeprefix("€").removesuffix("EUR").removesuffix("€").strip()
        if re.fullmatch(r"[0-9]{1,3}(?:[.][0-9]{3})+,[0-9]{1,4}", raw):
            raw = raw.replace(".", "")
        elif re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+[.][0-9]{1,4}", raw):
            raw = raw.replace(",", "")
        elif not re.fullmatch(r"[0-9]+(?:[.,](?:[0-9]{1,2}|[0-9]{4}))?", raw):
            raise ValueError("Invalid or ambiguous EUR amount")
        value = raw.replace(",", ".")
    if isinstance(value, bool):
        raise ValueError("Invalid price")
    if not isinstance(value, (str, int, float)):
        raise ValueError("Invalid price type")
    amount = Decimal(str(value))
    if not amount.is_finite() or not 0 < amount < Decimal("1e12"):
        raise ValueError("Invalid price")
    return float(amount)


def prices(unit, total, qty):
    quantity = Decimal(str(qty))
    cents = Decimal("0.01")
    if unit is None and total is None:
        return None, None
    if total is not None:
        total = Decimal(str(total))
        if total != total.quantize(cents):
            raise ValueError("Total must be in cents")
    if unit is not None:
        calculated = (Decimal(str(unit)) * quantity).quantize(cents, rounding=ROUND_HALF_UP)
        if total is not None and total != calculated:
            raise ValueError("Unit and total prices disagree")
        total = calculated
    if total <= 0:
        raise ValueError("Invalid total")
    return float(unit if unit is not None else total / quantity), float(total)


def parse_webhook(payload: dict) -> dict:
    """Map Mazed's webhook payload to our CallResult shape.
    TODO(mazed-stream): adjust the keys once the real payload is known
    (extracted fields may sit under e.g. data.extracted / analysis)."""
    data = payload.get("data", payload)
    fields = data.get("extracted") or data.get("analysis") or data.get("variables") or data
    out = {
        "call_id": (data.get("metadata") or {}).get("call_id") or data.get("call_id"),
        "status": data.get("status"),
        **{k: fields.get(k) for k in RESULT_FIELDS},
    }
    out["transcript"] = out["transcript"] or data.get("transcript")
    out["summary"] = out["summary"] or data.get("summary")
    if out["status"] not in ("completed", "no_answer", "failed"):
        raise ValueError("Expected a terminal call status")
    if not isinstance(out["call_id"], str) or not out["call_id"].strip():
        raise ValueError("Missing call ID")
    if out["status"] != "completed":
        return out
    if not isinstance(out["can_supply"], bool):
        answer = str(out["can_supply"]).strip().lower()
        if answer not in {"yes", "true", "y", "1", "no", "false", "n", "0"}:
            raise ValueError("Supplier availability unclear")
        out["can_supply"] = answer in {"yes", "true", "y", "1"}
    if fields.get("currency", "EUR") not in ("EUR", "€"):
        raise ValueError("Only EUR quotations are supported")
    for k in ("unit_price_eur", "total_price_eur"):
        out[k] = _num(out[k])
    if out["can_supply"] and out["unit_price_eur"] is None and out["total_price_eur"] is None:
        raise ValueError("No price")
    for k in ("delivery_date", "quote_valid_until"):
        if out[k] is not None:
            out[k] = date.fromisoformat(out[k]).isoformat()
    if out["lead_time_days"] is not None:
        if not re.fullmatch(r"[0-9]{1,5}", str(out["lead_time_days"])):
            raise ValueError("Invalid lead time")
        out["lead_time_days"] = int(out["lead_time_days"])
    for k in RESULT_FIELDS:
        if k not in {"can_supply", "lead_time_days", "unit_price_eur", "total_price_eur"}:
            if out[k] is not None and not isinstance(out[k], str):
                raise ValueError("Invalid text field")
    return out


def mock_result(job: dict) -> dict:
    rng = random.Random(job["id"])
    roll = rng.random()
    if roll < 0.08:
        return {"call_id": job["id"], "status": "no_answer"}
    if roll < 0.18:
        return {"call_id": job["id"], "status": "completed", "can_supply": False,
                "alternative_spec": "Closest we stock is one grade lower",
                "summary": f"{job['supplier']['name']} cannot supply to this spec."}
    lead = rng.choice([5, 7, 10, 14, 15, 21])
    base = {"kg": 2.8, "m": 6.5, "pcs": 0.12}.get(job["unit"], 3.0)
    unit = round(base * rng.uniform(0.85, 1.25), 2)
    return {
        "call_id": job["id"],
        "status": "completed",
        "can_supply": True,
        "unit_price_eur": unit,
        "total_price_eur": prices(unit, None, job["qty"])[1],
        "delivery_date": (date.today() + timedelta(days=lead)).isoformat(),
        "lead_time_days": lead,
        "payment_terms": rng.choice(["Net 30", "50% advance, 50% 30 days after delivery",
                                     "On delivery", "Net 14"]),
        "min_order_qty": rng.choice(["None", "100 units", "500 kg"]),
        "quote_valid_until": (date.today() + timedelta(days=30)).isoformat(),
        "notes": rng.choice(["3.1 material certificate included", "Shipping included",
                             "Shipping extra", None]),
        "summary": f"{job['supplier']['name']} can supply to spec; quote confirmed on the call.",
        "transcript": None,
    }
