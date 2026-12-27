# OrbitSplit 🛰️

**Split-bill escrow for groups and small merchants (UMKM), settled on Stellar.**

In Indonesia, *patungan* (splitting a bill) usually ends with one person
fronting the money and chasing everyone else over chat. OrbitSplit flips it:
the bill is split into exact shares, each payer sends their share to an
escrow account with a bill memo, payments are verified against Horizon, and
the escrow releases the full total to the merchant only once the bill is
fully funded. Nobody fronts, nobody chases, the merchant gets one clean
payment with an auditable trail.

Built for **Stellar Hacks: Full Orbit** (Dec 2026).

## How it works

1. **Create a bill** — title + total XLM. Shares are split exact to the
   stroop (`split_shares`, remainder distributed deterministically).
2. **Pay shares** — each payer sends a Stellar payment to the escrow
   account with memo `ORBIT-<bill-id>`.
3. **Verify** — the app reads escrow payments from Horizon and matches
   memo + payer + amount; the progress bar reflects on-chain truth, not
   local state.
4. **Release** — when fully funded, escrow pays the merchant the total in
   one transaction (memo `ORBIT-<bill-id>-REL`).

## Proof on Stellar testnet

Demo bill `ORBIT-56779685` — "Nasi Padang lunch — Warung Sederhana", 30 XLM,
3-way split, fully funded and released:

| Step | Transaction |
|---|---|
| Ani pays 10 XLM | [`1659fd2a…`](https://stellar.expert/explorer/testnet/tx/1659fd2aabaef371fc2541aa3ed5bfd01df8dba7f0f671a2ceb0ecc610924e25) |
| Budi pays 10 XLM | [`c5496f87…`](https://stellar.expert/explorer/testnet/tx/c5496f879f5184f61ec26771e2e9e2194e65bf58592ce73b26792fee598beca1) |
| Citra pays 10 XLM | [`8d333466…`](https://stellar.expert/explorer/testnet/tx/8d333466a1bf8d220f7ac5d3e52c208919a4e6bd1eef8be78e42fc0f164c0f3a) |
| Escrow → merchant 30 XLM | [`5106f750…`](https://stellar.expert/explorer/testnet/tx/5106f750ab871c5171be5bc9835e58a37acf020f3318b28a3b065e6412dfb07b) |

Escrow account: `GD44X3Z7NW45WXNIUEC35SFBLUE3HQRXDUBAP2AVP3RQZMIDAELBFAFY`
Merchant account: `GDU3TDW3PPBYTBY4W2DOMRBA53BCU3LJIUMYONLFAV32M22QNFKTMB6V`

![OrbitSplit demo](screenshot.png)

## How to run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
# open http://127.0.0.1:8791
```

One command after setup: `.venv/bin/python app.py`. No environment
variables, no secrets in the repo. On first run the app generates throwaway
**testnet** demo accounts (escrow, merchant, 3 payers), funds them via
friendbot, and stores their secrets at `~/.stellar-full-orbit-keys.json`
(mode 600, outside the repo). Then: create a bill → Pay share ×3 →
Release escrow → merchant. Every step links to the testnet explorer.

Tests: `.venv/bin/python -m pytest -q` (split-math exactness).

## Honest status / limitations

- **Demo signing model:** payer/escrow keys are server-side testnet keys so
  judges can run the full flow in one click. A production version would use
  wallet signing (Freighter/Varial) per payer and a Soroban escrow contract
  with refund-on-timeout; that contract is **not** in this submission.
- Asset is native XLM on testnet; stablecoin (USDC) support is a trustline
  + asset parameter away but not wired up.
- Bill state is a local JSON file; payment verification itself is read
  live from Horizon on every page load.
- No mainnet, no real funds, anywhere.

## Who it's for

Groups splitting meals/rent/trips, and small merchants (warung, UMKM) who
want one guaranteed full payment instead of partial transfers and chat
screenshots. Stellar fits: ~5s finality, sub-cent fees, memo-based
reconciliation any merchant can audit.
