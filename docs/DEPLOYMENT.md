# Deployment

> **Hostinger:** step-by-step guide with HTTPS in [DEPLOY_HOSTINGER.md](DEPLOY_HOSTINGER.md) (needs a Hostinger VPS).

For 24/7 monitoring and incident response, iSigma has to run somewhere that does not sleep.

## Option A: a small VPS (recommended), with Docker

```bash
git clone <your repo> isigma && cd isigma
cp .env.example .env            # set ISIGMA_ADMIN_TOKEN, and optionally ANTHROPIC_API_KEY etc.
docker compose -f deploy/docker-compose.yml up -d --build    # http://SERVER_IP:8000
```

Put it behind HTTPS (Caddy example):

```
isigma.yourdomain.com {
    reverse_proxy localhost:8000
}
```

`data/` is a volume: it holds the SQLite database (with connector keys) and screenshots. Back it up.

## Option B: without Docker

```bash
./start.sh            # Linux/macOS
```

Run it under systemd or pm2 so it restarts on reboot.

## Option C: Render / Railway

- Build: `pip install -r backend/requirements.txt && python -m playwright install --with-deps chromium`
- Start: `python -m uvicorn isigma.main:app --app-dir backend --host 0.0.0.0 --port $PORT`
- Add a persistent disk mounted at `/app/data` and set `ISIGMA_DATA_DIR=/app/data`.
- Free tiers sleep when idle, which stops the monitor. Use a paid instance for 24/7.

## Security checklist

- Set `ISIGMA_ADMIN_TOKEN`; the dashboard asks for it once per browser.
- Serve over HTTPS only.
- Restrict `ALLOWED_ORIGINS` if the dashboard is hosted on a different domain.
- The free health check endpoint (`POST /api/check`) is public by design (lead magnet). Put a rate
  limit in front of it (Caddy/Nginx/Cloudflare) if you expose it.
