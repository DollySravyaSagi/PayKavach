# PayKavach Dataset Reference & Synthetic Generator Guide

No public dataset contains real Indian UPI transactions paired with on-device call-state or screen-share signals. PayKavach therefore combines **public financial-crime benchmarks** with a **calibrated synthetic UPI generator** (`data/generator.py`).

---

## 1. Reference Datasets (from the PayKavach Guide)

| Dataset | Source | Role in PayKavach | Key Patterns / Columns Borrowed |
| :--- | :--- | :--- | :--- |
| **IBM Transactions for AML (`HI-Small`)** | Kaggle: `ealtman2019/ibm-transactions-for-anti-money-laundering-aml` | Mule detection (`GraphSAGE`) & money-trail tracing | `Timestamp`, `From Bank`, `Account`, `To Bank`, `Account.1`, `Amount Paid`, `Payment Format`, `Is Laundering` (~0.1% laundering). Typologies: **fan-out**, **fan-in**, **scatter-gather**, and **2–4 hop layering chains**. |
| **PaySim** | Kaggle: `ealaxi/paysim1` | Transaction risk model (`S_txn`) | `step`, `type` (`PAYMENT`, `TRANSFER`, `CASH_OUT`), `amount`, `oldbalanceOrg`, `newbalanceOrig`, `oldbalanceDest`, `newbalanceDest`, `isFraud`. Pattern: rapid `TRANSFER` → `CASH_OUT` balance drain & amount spikes vs user history. |
| **SAML-D** *(Optional)* | IEEE ICEBE 2023 | Second AML typology benchmark | 28 laundering typologies (11 normal, 17 suspicious) to validate trace & ring heuristics. |
| **IEEE-CIS Fraud Detection** *(Optional)* | Kaggle: `ieee-fraud-detection` | Device & identity risk features | `DeviceInfo`, IP/device reuse across fraudulent accounts → modeled in `identifiers.csv`. |
| **Elliptic / Elliptic2** *(Optional)* | Kaggle: `ellipticco/elliptic-data-set` | GNN pre-training / subgraph classification | Graph node/subgraph classification benchmarks for illicit flow detection. |

### Downloading Core Public Benchmarks (Optional)
If you have `~/.kaggle/kaggle.json` (or `C:\Users\<user>\.kaggle\kaggle.json`) configured:

```bash
kaggle datasets download -d ealtman2019/ibm-transactions-for-anti-money-laundering-aml -p data/raw --unzip
kaggle datasets download -d ealaxi/paysim1 -p data/raw --unzip
```

---

## 2. How `data/generator.py` Mirrors These Datasets for UPI

`data/generator.py` generates **4 linked CSV tables** in `data/processed/` using fictional Indian banks (`Kaveri Bank`, `Godavari Bank`, `Krishna Bank`) and fictional `@kavdemo` VPAs:

1. **`users.csv`** (~2,500 accounts by default)
   - User profile: `user_id`, `vpa`, `bank`, `age_band`, `language` (`ta`, `en`, `hi`), `usual_hour_start`, `usual_hour_end`, `median_amount`, `opening_balance`, `trusted_contact_vpa`, `account_age_days`, `is_mule`, `is_cashout`.
2. **`payments.csv`** (~200,000 payments over 30 days, ~2.5% scams)
   - Columns: `utr` (`KAV...`), `ts`, `payer_vpa`, `payee_vpa`, `amount`, `ptype` (`pay`, `collect`, `qr`), `new_payee`, `scam_label`, `scam_type`, `chain_id`, `hop_num`.
   - Scam types calibrated to FY24 Indian figures (13.42 lakh incidents / ₹1,087 Cr):
     - `qr_trap`: QR scan where money leaves instead of being received.
     - `fake_kyc`: `collect` request during an unsaved call.
     - `screen_share`: payment made while remote-access/overlay is active.
     - `digital_arrest`: high-value transfer to a new/mule account under coercion.
     - `known_mule`: payment directly to a previously reported `@kavdemo` handle.
   - **Mule chains (IBM AML + PaySim style)**: each initial theft triggers a 2–4 hop `fan-out` / `scatter-gather` chain across `L1 -> L2 -> L3 -> cashout` within minutes-to-hours so `haircut_trace` has realistic mixed clean+dirty balances to trace.
3. **`context.csv`** (1 row per `utr`)
   - Device & behavioural signals: `on_call`, `caller_saved`, `caller_reported`, `screen_share_app`, `accessibility_overlay`, `rooted`, `typing_hesitation_ms`, `pin_retries`, `app_switches`.
4. **`identifiers.csv`** (per mule/ring account)
   - `entity_id`, `phone_hash`, `imei`, `device_id`, `ip_addr`, `kyc_hash`, `ring_id`.
   - Deliberately shares `imei`, `ip_addr`, and `kyc_hash` within each ring (with a central operator hub and leaf mules) so Louvain + betweenness centrality in `graph/rings.py` can recover the ground-truth rings.
