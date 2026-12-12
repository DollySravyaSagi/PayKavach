# PayKavach

Real-time UPI scam prevention, money-trail tracing, targeted lien freezing, and scam-ring attribution.

## Repository Layout

```text
paykavach/
├── data/            # Reference dataset guide, Kaggle downloader, synthetic UPI generator
├── ml/              # Feature engineering, LightGBM/MLP/IsolationForest/GNN training
├── graph/           # Neo4j loader, haircut trace engine, Louvain ring attribution
├── api/             # FastAPI Risk API (/score, /trace, /rings) + audit log
├── demo/            # Mock banks + UPI switch sandbox, theft script, scenario control panel
├── dashboard/       # React analyst console (freeze map, scam rings, maker-checker)
├── app/             # Android demo app (call-state, screen-share, QR/collect UI)
├── deploy/          # docker-compose.yml, nginx.conf, certs/
└── tests/           # pytest unit & integration tests
```

## Quick Start (Dataset Generation)

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Generate 200,000 synthetic UPI payments (~2.5% scams + mule chains + ring identifiers)
python data/generator.py --payments 200000 --seed 42

# Run dataset verification tests
pytest tests/test_generator.py -v
```
