# Equation Traffic Light (*The Devil's Plan* Finale Game)

2-player real-time online deduction game playable across any devices via a shareable URL.

## Run Locally
```bash
python3 server.py
```
Then open `http://localhost:8765`.

## Deploy Publicly (for Non-Googler Friends)

Because rooms are stored in memory, run with **1 instance** so both players hit the same server.

### Option 1: Render (Free, Git-based)
1. Push this folder to a personal GitHub repository.
2. In [Render](https://render.com), click **New + -> Blueprint** (or **Web Service**) and connect the repo.
3. Render detects `render.yaml` / `Dockerfile` and gives you a public `https://....onrender.com` URL.

### Option 2: Google Cloud Run (Personal `@gmail.com` GCP Project)
```bash
gcloud run deploy equation-traffic-light \
  --source . \
  --allow-unauthenticated \
  --max-instances 1 \
  --port 8080 \
  --region us-central1
```

### Option 3: Fly.io
```bash
fly launch --no-deploy
fly scale count 1
fly deploy
```
