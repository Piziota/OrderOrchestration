# Mazed voice agent ("Sophie")

The Mazed canvas project is in `mazed/mazed-calls.json`. Import it in Mazed with ⋯ → **Import project into canvas**.

## Flow

```
Phone call placed ─▶ API call: get_supplier_call ─▶ Agent (Sophie) ─▶ API call: finish_supplier_call ─▶ End
```

1. **Start of call.** Mazed calls `GET {SUPABASE_URL}/rest/v1/rpc/get_supplier_call?p_phone=@{session.to_number}` and saves the result. Sophie reads it as CALL DATA.
   - The dialled number is matched to a `call_jobs` row (digits only, open jobs first).
   - It returns `found`, `call_id`, `our_company`, `supplier_company`, `product`, `product_category`, `specs`, `quantity`, `unit`, `needed_by`, `delivery_address`, `notes`, `already_known` and `to_ask`.
   - `to_ask` lists only what our saved quotes for this supplier and material are still missing.
   - Unknown number: `{"found": false}`. Sophie then only asks for an email address.
2. **End of call.** Mazed calls `POST {SUPABASE_URL}/rest/v1/rpc/finish_supplier_call` with `p_session_id`, `p_phone`, `p_duration`, `p_transcript`, `p_summary`. The row goes into `mazed_calls`, linked to the call job.

Both functions are in `supabase/schema.sql`. They are `security definer` and the only thing the publishable key may call; `mazed_calls` itself is closed to `anon`.

## Setup in Mazed

In **both** API call blocks:
- URL: our Supabase project (`https://vhjxobeaptelvvjszssh.supabase.co/...`, already in the file).
- Auth: API key, header `apikey`, value: the project's `sb_publishable_…` key. The file has a placeholder; never commit the real key and never use an `sb_secret_` key here.

Then **Deploy**.

## Testing

A call only finds data when an approved order has a call job whose supplier phone is the dialled number. Use a team phone from `ALLOWED_CALL_NUMBERS` as a supplier on the approval screen. Never call real suppliers.

## Open work

- TODO(mazed-stream): turn `mazed_calls` transcripts into `quotes` (Grok extraction) and move orders past `calling`.
- TODO(mazed-stream): trigger the outbound Mazed call from the backend for each approved call job.
