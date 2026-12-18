"""All settings come from environment variables. See .env.example at the repo root.

Every external tool has a MOCK_* switch. With all switches on (the default) the
whole flow runs offline with fake data, which is how tests and local
development work.
"""

import os


def _flag(name: str, default: bool = True) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    # Mock switches: true = fake data, no network
    mock_grok: bool = _flag("MOCK_GROK")
    mock_mazed: bool = _flag("MOCK_MAZED")
    mock_chain: bool = _flag("MOCK_CHAIN")

    # Grok (xAI)
    xai_api_key: str = os.getenv("XAI_API_KEY", "").strip()  # pasted keys often carry spaces/newlines
    xai_base_url: str = os.getenv("XAI_BASE_URL", "https://api.grok.com/v1")
    grok_model: str = os.getenv("GROK_MODEL", "grok-4.7")

    # Mazed
    mazed_api_key: str = os.getenv("MAZED_API_KEY", "").strip()
    mazed_base_url: str = os.getenv("MAZED_BASE_URL", "")
    mazed_agent_id: str = os.getenv("MAZED_AGENT_ID", "")
    mazed_webhook_secret: str = os.getenv("MAZED_WEBHOOK_SECRET", "")

    # Supabase (empty = in-memory store, fine for local dev and tests only)
    supabase_url: str = os.getenv("SUPABASE_URL", "")
    # Vercel's Supabase integration sets SUPABASE_URL and SUPABASE_SECRET_KEY automatically.
    supabase_service_key: str = (os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_SECRET_KEY")
                                 or os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""))

    directory_url = os.getenv("SUPPLIER_SUPABASE_URL", "").strip()
    directory_key = os.getenv("SUPPLIER_SUPABASE_SERVICE_KEY", "").strip()

    # Avalanche Fuji
    avax_rpc_url: str = os.getenv("AVAX_RPC_URL", "https://api.avax-test.network/ext/bc/C/rpc")
    avax_private_key: str = os.getenv("AVAX_PRIVATE_KEY", "")  # TEST WALLET ONLY
    escrow_contract_address: str = os.getenv("ESCROW_CONTRACT_ADDRESS", "")

    # Comma separated buyer-id:opaque-token entries, server side only.
    buyer_tokens: str = os.getenv("BUYER_TOKENS", "")

    # App
    public_api_url: str = os.getenv("PUBLIC_API_URL", "http://localhost:8000")
    web_origin: str = os.getenv("WEB_ORIGIN", "*")
    quote_reuse_days: int = int(os.getenv("QUOTE_REUSE_DAYS", "7"))
    # How many suppliers each material agent lists, and how many of them Mazed calls.
    # Known suppliers from history count first. For a live demo keep calls low (2-3).
    suppliers_per_material: int = int(os.getenv("SUPPLIERS_PER_MATERIAL", "10"))
    max_calls_per_material: int = int(os.getenv("MAX_CALLS_PER_MATERIAL", "10"))
    mazed_max_concurrent_calls: int = int(os.getenv("MAZED_MAX_CONCURRENT_CALLS", "1"))  # one by one
    call_language: str = os.getenv("CALL_LANGUAGE", "English")
    # Safety: only these numbers may ever be called. Comma separated, E.164.
    allowed_call_numbers: list[str] = [
        n.strip() for n in os.getenv("ALLOWED_CALL_NUMBERS", "").split(",") if n.strip()
    ]


settings = Settings()
