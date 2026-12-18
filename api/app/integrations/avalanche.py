"""Avalanche Fuji client for contracts/OrderEscrow.sol.

MOCK_CHAIN=true returns fake transaction hashes.

Real mode: TODO(avalanche-stream) deploy the contract (see contracts/README.md),
set ESCROW_CONTRACT_ADDRESS, and implement the three calls below with web3.py
(add `web3` to requirements.txt). Use a TEST wallet with Fuji test AVAX only.
"""

from __future__ import annotations

import hashlib

from ..config import settings


def _fake_hash(*parts: str) -> str:
    return "0x" + hashlib.sha256("|".join(parts).encode()).hexdigest()


async def create_order(po: dict) -> dict:
    """Write the purchase order and lock the escrow. Returns tx hash + chain id."""
    if settings.mock_chain:
        return {"tx_hash": _fake_hash("create", po["id"]), "chain_order_id": abs(hash(po["id"])) % 10**6}
    raise NotImplementedError("TODO(avalanche-stream): call OrderEscrow.createOrder")


async def update_status(chain_order_id: int, status: str) -> str:
    if settings.mock_chain:
        return _fake_hash("status", str(chain_order_id), status)
    raise NotImplementedError("TODO(avalanche-stream): call OrderEscrow.markShipped / confirmDelivery")


def explorer_url(tx_hash: str) -> str:
    return f"https://testnet.snowtrace.io/tx/{tx_hash}"
