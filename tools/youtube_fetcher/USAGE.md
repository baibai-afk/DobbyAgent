# YouTube Fetcher — Usage Guide

Headless YouTube search + MP4 download service, designed to run in a pod on
AKS. Built on yt-dlp's Python API — the container needs only ffmpeg, no
Chromium, no GUI libraries, small image, ~1s startup.

## Flow at a glance

```
search term + target length ──► POST /v1/search ──► video_id ──► POST /v1/download
                                                                  └─► GET /v1/files/{id} to fetch the mp4
```

## 1. Run locally (dev / verification)

Fastest way: double-click **`start.bat`** in the project root — it picks the
right Python, creates the download dir, offers to export `cookies.txt` if there
is none yet (and keeps going with the fresh file, no restart), and starts the
server. It prints the URL and never opens a browser, so it is safe to run from
a script or a scheduled task.
To route through a proxy, set it first:
`set YTF_PROXY=http://127.0.0.1:7890` (use your proxy tool's actual port).

If a later start complains `[Errno 10048] ... bind on address ('0.0.0.0', 8080)`,
an earlier run is still holding the port (closing its window does not always
kill the python child). Double-click **`stop.bat`** — or just answer `Y` when
`start.bat` asks whether to take the port back.

Requirements: Python 3.11+ and Node.js 18+. Node is required, not optional —
yt-dlp uses it to solve YouTube's n-sig challenge; without it the API returns
no format URLs and every download fails.

Manual way:

```bash
cd <project root>                      # the folder containing start.bat
pip install -e ".[dev]"

ytf                                    # same as: uvicorn youtube_fetcher.api:app --port 8080
curl localhost:8080/healthz            # expect {"status":"ok","ffmpeg":true,...}
```

> `/healthz` also checks that ffmpeg is available and the download dir is
> writable. `status: degraded` means the container config is broken — look
> there first.

The default download dir is `/data/downloads` (override with env var):

```bash
YTF_DOWNLOAD_DIR=./downloads ytf
```

## 2. API usage

### Search (optionally by target length)

```bash
curl -s -X POST localhost:8080/v1/search \
  -H 'content-type: application/json' \
  -d '{"query":"big buck bunny trailer","length_s":33,"limit":3}'
```

- `length_s`: target duration in seconds; only videos within ±10% of the
  target are kept (33s → matches 30–36s). Entries whose duration the search
  results omit are probed individually (capped by
  `YTF_DURATION_PROBE_LIMIT`, default 25).
- Omit `length_s` for a plain search returning the top `limit` results.

Response:

```json
{
  "query": "big buck bunny trailer",
  "length_s": 33,
  "count": 1,
  "results": [
    {"video_id": "YE7VzlLtp-4", "title": "Big Buck Bunny", "duration_s": 33}
  ]
}
```

### Download one

```bash
curl -s -X POST localhost:8080/v1/download \
  -H 'content-type: application/json' -d '{"video_id":"YE7VzlLtp-4"}'
```

`video_id` also accepts any YouTube URL form (`youtu.be/...`, `watch?v=...`,
`/shorts/...`).

The response includes `filename`, `size_bytes`, `download_url`. Invalid id /
missing video → **422**; transient network issues / rate limits → **503**
with `retryable: true` (safe to retry).

### Batch download

```bash
curl -s -X POST localhost:8080/v1/download/batch \
  -H 'content-type: application/json' \
  -d '{"video_ids":["YE7VzlLtp-4","aqz-KE-bpKQ"]}'
```

Up to 25 at a time through the worker pool; **per-item failures are
isolated** — each result carries its own `ok` / `error` / `retryable`.

### Pause, resume, cancel

```bash
curl -X POST localhost:8080/v1/download/YE7VzlLtp-4/pause    # stop, keep the bytes
curl -X POST localhost:8080/v1/download/YE7VzlLtp-4/resume   # continue it
curl -X POST localhost:8080/v1/download/YE7VzlLtp-4/cancel   # abort, delete partials
```

- `pause` / `cancel` return at once and act at yt-dlp's next progress callback
  (about once a second). While paused, `GET /v1/progress/{id}` reports
  `"status": "paused"` and the partial bytes stay on disk in a hidden
  `.ytf-part-*` folder; `resume` reuses them where YouTube allows it.
- Cancelling deletes that folder, so the next download starts over.
- A `POST /v1/download` that ends up paused or cancelled answers **200** with
  `{"status": "paused"}` / `{"status": "cancelled"}` — a deliberate stop is not
  an error.
- Wrong state gets **409** (e.g. pausing when nothing runs), a malformed id
  gets **422**.
- The web UI shows Pause / Resume / Cancel buttons on every progress row.

### Fetch / manage mp4 files

```bash
curl -OJ localhost:8080/v1/files/YE7VzlLtp-4   # stream the .mp4 out
curl localhost:8080/v1/files                   # list downloaded files
curl -X DELETE localhost:8080/v1/files/YE7VzlLtp-4   # needs YTF_ALLOW_DELETE=1
```

### With an API token

When `YTF_API_TOKEN` is set, every endpoint except `/healthz` requires:

```
Authorization: Bearer <token>
```

## 3. Web UI (browser on the client — the pod stays headless)

The service ships a single-page UI. Start the server and open:

```
http://localhost:8080/            # local
kubectl -n media port-forward svc/youtube-fetcher 8080:80
# then open http://localhost:8080/ in a browser
```

Features:

- **Health badge**: reads `/healthz` on load; flags missing ffmpeg or a
  non-writable download dir in red
- **Search panel**: query + target length (±10%) + result count, results
  table shows title / duration / channel
- **Download**: single or checkbox multi-select batch, results streamed into
  the log pane with timing
- **File management**: list downloaded mp4s (size / modified), one-click
  fetch or delete
- **Token**: if `YTF_API_TOKEN` is set, paste it in the Connection card and
  the UI attaches the Bearer header automatically

Note this does **not** violate the "no browser" constraint — the pod contains
no browser or GUI libs. The UI is one static HTML file (~9KB, zero JS
dependencies) served by FastAPI; the browser runs on the user's machine. The
pod stays headless; image size and startup time are unchanged.

## 4. Calling from your own program (Python example)

```python
import requests, time

BASE = "http://youtube-fetcher.media.svc.cluster.local"   # in-cluster Service name
HDRS = {"Authorization": "Bearer <token>"}                # omit if no YTF_API_TOKEN

# 1) find a video by search term + target length
r = requests.post(f"{BASE}/v1/search", json={"query": "k8s intro", "length_s": 600}, headers=HDRS).json()
vid = r["results"][0]["video_id"]

# 2) download (retry on 503)
for _ in range(3):
    r = requests.post(f"{BASE}/v1/download", json={"video_id": vid}, headers=HDRS)
    if r.status_code == 200:
        break
    if r.status_code == 503 and r.json()["detail"]["retryable"]:
        time.sleep(5); continue
    raise RuntimeError(r.json()["detail"]["error"])

# 3) fetch the file — or read /data/downloads/{vid}.mp4 directly from a shared PVC
with open("out.mp4", "wb") as f:
    f.write(requests.get(f"{BASE}{r.json()['download_url']}", headers=HDRS).content)
```

> If your job shares the same PVC, reading `/data/downloads/{video_id}.mp4`
> directly is faster than going over HTTP. Files never expire automatically —
> call DELETE after consuming, or attach a cleanup CronJob.

## 5. Docker / AKS deployment

```bash
# Build and push to ACR
az acr build -r <registry> -t youtube-fetcher:0.1.0 .

# Deploy (ConfigMap + PVC + Deployment + Service in one manifest)
kubectl create namespace media
kubectl create secret generic youtube-fetcher-secrets -n media \
  --from-literal=YTF_API_TOKEN=<your-token>
kubectl apply -f deploy/aks.yaml
```

The manifest already sets: non-root UID 10001, read-only root filesystem,
liveness/readiness probes, `Recreate` strategy (for a RWO Azure Disk), and
CPU limits for ffmpeg recoding (2 cores / 3Gi).

**Common tuning (via ConfigMap — no image rebuild needed):**

| Var | Default | Purpose |
|---|---|---|
| `YTF_MAX_HEIGHT` | 1080 | Resolution cap; 720 saves a lot of CPU/bandwidth |
| `YTF_CONCURRENT_DOWNLOADS` | 2 | Worker threads per pod (all download paths go through this pool) |
| `YTF_DOWNLOAD_TIMEOUT` | 1800 | Per-video timeout (s); timed-out jobs return 503, retryable |
| `YTF_MAX_FILESIZE_MB` | 2048 | Per-file size cap, protects the volume |
| `YTF_SLEEP_REQUESTS` | 0.75 | Request delay; datacenter IPs get throttled fast — don't lower it |

## 6. Troubleshooting

**`ProxyError('')` / "Unable to download API page"** — yt-dlp silently honors
`HTTP_PROXY` / `HTTPS_PROXY` env vars, and a stale or dead proxy in the
environment kills every request. Fixes:
1. Set the proxy explicitly via `YTF_PROXY=http://127.0.0.1:7897` (or whatever
   your proxy tool listens on — Windows system proxy is visible in
   Settings → Network → Proxy, or Clash/V2Ray tray icon);
2. Or unset the stray env vars before starting (`set HTTP_PROXY=` in CMD).
`start.bat` already clears stray proxy vars when `YTF_PROXY` is unset.

**Error contains "Sign in to confirm you're not a bot"** ← most common on AKS.
YouTube rate-guards datacenter IP ranges. Fixes, in order of preference:
1. Log into YouTube with a throwaway account, export a Netscape-format
   `cookies.txt`, mount it as a Secret and set `YTF_COOKIE_FILE`;
2. Or give the pod an egress proxy via `YTF_PROXY`;
3. Or deploy a BgUtil PO-token provider and set `YTF_POT_BASE_URL`.

**Constant 503s / 429s**: lower concurrency (`YTF_CONCURRENT_DOWNLOADS=1`),
raise the request delay, or change the egress IP.

**Everything suddenly fails**: likely a YouTube interface change with an
outdated yt-dlp. Compare `yt_dlp_version` from `/healthz` against the latest
release; keep a weekly CI job bumping the version and rebuilding the image.

**MP4 won't play**: check `ffmpeg: true` in `/healthz`; don't override
`YTF_FORMAT` (the default prefers H.264/AAC).

## 7. Tests

```bash
python -m pytest tests -q    # all passed (fully offline, no network)
```

## Note

Bulk-downloading YouTube videos may violate YouTube's ToS or third-party
copyright. Use it only for content you own, CC-licensed material, or where
you have the rights-holder's permission.
