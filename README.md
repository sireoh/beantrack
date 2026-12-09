# BeanTrack

TV show and movie tracker: FastAPI backend (`backend/`) and SvelteKit frontend (`frontend/`).
See each folder's README for development. This file covers running it with Docker.

## Docker

Two images, published as tags of one GHCR package:

| Image | What it is |
|---|---|
| `ghcr.io/sireoh/beantrack:backend` (`backend-<version>`) | FastAPI + SQLite, migrations on start, daily backup to B2 when configured |
| `ghcr.io/sireoh/beantrack:frontend` (`frontend-<version>`) | nginx serving the pre-built static site and proxying `/api` to the backend |

The browser only talks to the frontend container: the site calls the relative `/api`, and nginx
forwards it to the backend. So the same images work on any host; only `.env` changes.

All configuration is in the root `.env` (copy `.env.example`); compose passes it to the
containers. Nothing is baked into the images.

### Build and push the images

From the repo root, run the PowerShell update script:

```powershell
.\update_docker.ps1
```

The script logs the current and new version, prompts whether to run
`npm run build:docker` for the frontend, builds and pushes the backend and frontend images, and updates
`VERSION` only after both pushes succeed.

By default it applies a patch bump. You can choose another bump with `-Bump`:

```powershell
.\update_docker.ps1 -Bump minor
.\update_docker.ps1 -Bump major
.\update_docker.ps1 -Bump patch
.\update_docker.ps1 -Bump none
```

Log in to GHCR once with a GitHub personal access token that has the `write:packages` scope
before running the script (paste the token at the password prompt):

```powershell
docker login ghcr.io -u sireoh
```

The script pushes each versioned image and its floating tag:

```text
ghcr.io/sireoh/beantrack:backend-<version>
ghcr.io/sireoh/beantrack:backend
ghcr.io/sireoh/beantrack:frontend-<version>
ghcr.io/sireoh/beantrack:frontend
```

### Run

```bash
cp .env.example .env
```

Fill in `.env`, then:

```bash
docker compose pull
```

```bash
docker compose up -d
```

The site is on `FRONTEND_PUBLISH` (default http://localhost:8080). To run from local source
instead of GHCR: `docker compose up -d --build`. Logs: `docker compose logs -f backend`.

The server only needs `docker-compose.yml` and `.env`, not the source code.

### Behind your reverse proxy (https://beantrack.vincefung.cc)

Both containers publish a port on the host: the site on `FRONTEND_PUBLISH` (default 8080) and
the API on `BACKEND_PUBLISH` (default 8000). Point your proxy at the site port; the site's own
nginx already forwards `/api` to the backend, so the API port is optional for the proxy. Then set:

```
FRONTEND_URL=https://beantrack.vincefung.cc/
DISCORD_REDIRECT_URI=https://beantrack.vincefung.cc/api/auth/callback
CORS_ORIGINS=["https://beantrack.vincefung.cc"]
COOKIE_SECURE=true
```

Register the same redirect URI in the Discord developer portal. TLS is your proxy's job.

Sessions record the visitor's IP from `X-Forwarded-For`, trusted only from the addresses in
`FORWARDED_ALLOW_IPS`. The default (private ranges) covers the Docker network and a proxy on
your LAN; if your proxy reaches the server from a public address, add that address too.

### Discover and the installable app

- Set `TMDB_BEARER_TOKEN` to enable the Discover carousels on the home page and the
  `/discover/tv` and `/discover/movies` pages. Pages are cached in SQLite for
  `DISCOVER_CACHE_HOURS`; admins can clear the cache in Settings.
- The site is a PWA: "Add to Home Screen" (iOS) or "Install app" (Android / desktop Chrome). The
  service worker only caches the app shell, never `/api`. Replace the placeholder icons in
  `frontend/static/icons/` (192, 512, maskable 512 with the artwork inside the middle 80%, and
  the 180×180 `apple-touch-icon.png`) and rebuild the frontend.

### Data and backups

- The database is on the `DATA_VOLUME` volume (`/app/data` in the container), so it survives
  image updates. A host path also works; make it owned by uid 10001 first.
- With the `B2_*` values set, the API uploads one snapshot a day at `DAILY_BACKUP_TIME` in
  `DAILY_BACKUP_TIMEZONE` (an IANA name such as `America/Vancouver`; defaults to `UTC`) to
  `manual-backups/…-daily.db.gz`, and keeps the newest `DAILY_BACKUP_KEEP`. That costs about
  2 B2 Class C calls a day, far under the free tier's 2,500. Run a single uvicorn worker (the
  default) so it only runs once.
- Manual backups and restores (Settings → Admin) use the same B2 key. Daily backups show up in
  the same list and restore the same way; manual ones are never pruned.
- Leave the `B2_*` values empty to run without backups.

### Pulling a private package on the server

GHCR packages start private. Either make it public (GitHub → your profile → Packages →
beantrack → Package settings → Change visibility), or log in on the server with a token that
has `read:packages`:

```bash
docker login ghcr.io -u sireoh
```
