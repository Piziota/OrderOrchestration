# contracts

`OrderEscrow.sol` holds one purchase order per material and its payment, on the **Avalanche Fuji testnet**.

| Function | Who calls it | What happens |
| --- | --- | --- |
| `createOrder(supplier, offchainId)` + AVAX | Backend (order agent) | Stores the order, locks the AVAX |
| `markShipped(id)` | Backend (demo "shipped" button) | Status Ordered → Shipped |
| `confirmDelivery(id)` | Backend (demo "delivered" button) | Status Shipped → Delivered, AVAX sent to supplier |
| `cancel(id)` | Backend | Refund before shipping |

## Deploy (quickest path: Remix, no install)

1. Create a **new test wallet** in MetaMask. Never use a wallet that holds real funds.
2. Add the Fuji network: RPC `https://api.avax-test.network/ext/bc/C/rpc`, chain id `43113`, symbol `AVAX`, explorer `https://testnet.snowtrace.io`.
3. Get test AVAX from the Avalanche Fuji faucet.
4. Open https://remix.ethereum.org, paste `OrderEscrow.sol`, compile with 0.8.24.
5. Deploy with "Injected Provider - MetaMask" on Fuji.
6. Put the contract address in `ESCROW_CONTRACT_ADDRESS` and the test wallet's private key in `AVAX_PRIVATE_KEY` (backend env vars only, never in git).
7. The ABI is already in `contracts/OrderEscrow.abi.json` (compiled with solc 0.8.24). Implement `api/app/integrations/avalanche.py` (task AVA-3 in TASKS.md).

## Demo amounts

Real EUR amounts would need far more test AVAX than the faucet gives. The backend should lock a symbolic amount per order (for example 0.01 AVAX) and keep the EUR amount off-chain in `purchase_orders.amount_eur`.
