# Deploy iSigma on Hostinger

iSigma is a Python application (FastAPI + a headless Chromium browser). It runs on a **Hostinger VPS**, not
on Hostinger's Web / WordPress / Cloud hosting: those plans run PHP only and cannot keep a Python server
and a browser running.

| Hostinger product | Can it run iSigma? |
|---|---|
| **VPS (KVM 2 or bigger: 2 vCPU, 8 GB RAM)** | **Yes**: recommended |
| KVM 1 (1 vCPU, 4 GB) | Works for a few sites; browser checks are slower |
| Web, WordPress, Cloud hosting | No. Install only the **iSigma Connector plugin** there (step 7) |

The result: `https://isigma.yourdomain.com` with a free HTTPS certificate, protected by your admin token,
restarting by itself after a reboot.

---

## 1. Create the VPS

hPanel → **VPS** → choose a plan → OS template **Ubuntu 24.04 with Docker** (under *Applications*), or
plain Ubuntu 24.04. Set a strong root password, or add your SSH key. Note the VPS **IP address**.

## 2. Point a subdomain at the VPS

hPanel → **Domains → DNS / Nameservers** for your domain → add a record:

| Type | Name | Points to | TTL |
|---|---|---|---|
| A | `isigma` | your VPS IP | 300 |

After a few minutes, `isigma.yourdomain.com` reaches the VPS.

## 3. Upload the zip

From your PC (PowerShell or Git Bash):

```bash
scp isigma-hostinger-*.zip root@YOUR_VPS_IP:/opt/
```

Or use hPanel → VPS → **Browser terminal** together with an SFTP client such as FileZilla (host = VPS IP,
user `root`, port 22).

## 4. Install (first time)

In the VPS terminal (`ssh root@YOUR_VPS_IP` or the hPanel browser terminal):

```bash
# Docker (skip if you chose the "Ubuntu with Docker" template)
curl -fsSL https://get.docker.com | sh

apt-get install -y unzip
cd /opt && unzip isigma-hostinger-*.zip -d isigma && cd isigma

cp .env.example .env
nano .env
```

In `.env`, set at least:

```
DOMAIN=isigma.yourdomain.com
ISIGMA_PUBLIC_URL=https://isigma.yourdomain.com
ISIGMA_ADMIN_TOKEN=<paste the output of:  openssl rand -hex 24>
ALLOWED_ORIGINS=https://isigma.yourdomain.com
```

Optional settings: `ANTHROPIC_API_KEY` (Claude), `WPSCAN_API_TOKEN`, `GOOGLE_SAFE_BROWSING_KEY`, and `SMTP_*`
for emailed reports. Save with `Ctrl+O`, `Enter`, `Ctrl+X`.

Then open the firewall and start:

```bash
ufw allow 22 && ufw allow 80 && ufw allow 443 && ufw --force enable
docker compose -f deploy/docker-compose.hostinger.yml up -d --build
```

The first build takes 5–10 minutes (it downloads Chromium). Check that it runs:

```bash
docker compose -f deploy/docker-compose.hostinger.yml ps
docker compose -f deploy/docker-compose.hostinger.yml logs -f isigma     # Ctrl+C to stop watching
```

If hPanel → VPS → **Firewall** has rules enabled, allow ports 80 and 443 there too.

## 5. Open it

Go to `https://isigma.yourdomain.com` and sign in with your `ISIGMA_ADMIN_TOKEN`. Add your sites with
**+ Add a site**.

If the container stops immediately with *"ISIGMA_ADMIN_TOKEN must be set"*, the token is missing or
shorter than 24 characters. This is deliberate: the dashboard can change real websites.

## 6. Move your existing sites and history (optional)

Your local `data/` folder holds your sites, Connector keys, fix history and screenshots. It is **not in the
zip**, because it contains secret keys. To keep everything:

1. Stop iSigma on your PC.
2. Zip the `data` folder.
3. Upload it to the VPS and replace the server's data folder:

```bash
cd /opt/isigma && docker compose -f deploy/docker-compose.hostinger.yml down
unzip /opt/data.zip -d /opt/isigma/        # creates /opt/isigma/data
docker compose -f deploy/docker-compose.hostinger.yml up -d
```

Otherwise start fresh: add the site and paste its Connector key again (WP Admin → Settings → iSigma Connector).

## 7. Connect your WordPress sites (Hostinger hosting or anywhere)

In iSigma: site → **Connect WordPress** → **Download isigma-connector.zip**. In WordPress: Plugins → Add New →
Upload → *Replace current with uploaded*. Copy the key from Settings → iSigma Connector into iSigma, and tick
**Allow iSigma to apply fixes** when you want the agent to fix things.

With `ISIGMA_PUBLIC_URL` set, the wp-admin widget links to your online iSigma.

## 8. Update to a new version later

```bash
cd /opt/isigma
cp .env /opt/isigma.env.bak                      # keep your settings
unzip -o /opt/isigma-hostinger-NEW.zip -d /opt/isigma
docker compose -f deploy/docker-compose.hostinger.yml up -d --build
```

`data/` and `.env` are kept, because the zip never contains them.

## 9. Backups

The only state is the `data/` folder. On the VPS, a daily copy:

```bash
crontab -e
# add this line:
0 3 * * * tar czf /opt/isigma-backup-$(date +\%u).tgz -C /opt/isigma data
```

This keeps 7 rotating daily backups. Hostinger's VPS snapshots (hPanel → VPS → Snapshots) also work.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Browser shows a certificate error | DNS is not pointing at the VPS yet, or ports 80/443 are closed. Run `docker compose -f deploy/docker-compose.hostinger.yml logs caddy` |
| "Sign in required" every time | The token in the browser differs from `ISIGMA_ADMIN_TOKEN`. Sign in again |
| Health checks very slow | Upgrade to KVM 2, or set `ISIGMA_MAX_CRAWL_PAGES=6` in `.env` |
| "Cannot reach the site" when connecting WordPress | A security plugin or Hostinger's firewall blocks `/wp-json`. Allow the VPS IP |
| Read-only database check for a Hostinger-hosted site fails | hPanel → Databases → **Remote MySQL**: allow the VPS IP |
