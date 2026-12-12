# Permanent Deployment Guide (Hackathon Submission)

PayKavach supports **two permanent deployment options** so judges and friends can access the Dashboard, Control Panel, Risk API, and Android app from anywhere over HTTPS.

---

## Option A: Free/Student PaaS (Render / Railway / Fly.io) — Easiest

The root [`Dockerfile`](../Dockerfile) + [`start.sh`](../start.sh) automatically:
1. Generates the synthetic UPI dataset (`100,000` payments) and trains all ML models during build.
2. Runs `demo.mock_bank` internally on `127.0.0.1:9000` and exposes `api.main` (Dashboard, Control Panel, Risk API, Trace, Rings, 1930 Mock) on `$PORT`.

### Steps (e.g. Render.com)
1. Push this repo to GitHub (`.gitignore` excludes local `data/processed/*.csv` and `ml/models/*.pkl` — the container builds fresh ones).
2. On **Render** → **New +** → **Web Service** → connect your GitHub repo.
3. Choose **Docker** runtime (it detects the root `Dockerfile` automatically) and deploy.
4. You get a permanent HTTPS URL like `https://paykavach.onrender.com`:
   - Analyst Dashboard: `https://paykavach.onrender.com/`
   - Scenario Control Panel: `https://paykavach.onrender.com/control`
   - Swagger API Docs: `https://paykavach.onrender.com/docs`

---

## Option B: Cloud VM (AWS / GCP / Azure Student Credits) with Neo4j

Use `deploy/docker-compose.yml` on a 4 vCPU / 16 GB Linux VM with Docker installed:

```bash
git clone <your-repo-url> paykavach
cd paykavach
docker compose -f deploy/docker-compose.yml up -d --build

# Load the synthetic graph into Neo4j
docker compose -f deploy/docker-compose.yml exec api python graph/load_neo4j.py
```

Open port `80` (or `443` with Certbot/Nginx) in your VM firewall.

---

## Building the Submission Android APK

Once you have your permanent URL (e.g., `https://paykavach.onrender.com`):

1. Open `app/app/build.gradle.kts` and replace `"http://10.0.2.2:8000"` in:
   ```kotlin
   buildConfigField("String", "API_BASE_URL", "\"https://paykavach.onrender.com\"")
   ```
2. In Android Studio: **Build → Build Bundle(s) / APK(s) → Build APK(s)** (or `./gradlew assembleRelease` with your keystore).
3. Share `app-debug.apk` (or `app-release.apk`) with your friends and judges — it connects straight to your permanent server out of the box.
