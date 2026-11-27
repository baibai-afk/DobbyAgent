# YouTube Fetcher

Headless YouTube **search → MP4 download** service for cluster workloads.
No browser, no Selenium, no GUI libraries — just yt-dlp over plain HTTP behind
a small FastAPI service you can drop into a pod on AKS.

```
GET    /                   bundled single-page web UI (search / download / files)
POST   /v1/search          {"query": "lofi beats", "length_s": 300, "limit": 10}
POST   /v1/download        {"video_id": "dR81Vq7VQ9U"}     -> always an .mp4
POST   /v1/download/batch  {"video_ids": [...]}             -> up to 25 in parallel
POST   /v1/download/{id}/pause | /resume | /cancel   control a running download
GET    /v1/files           list stored MP4s
GET    /v1/files/{id}      stream one MP4 (video/mp4)
DELETE /v1/files/{id}      needs YTF_ALLOW_DELETE=1
GET    /healthz            AKS probe
```

**Length matching** (`length_s`): results are kept only if duration is within 10% of the
requested length; undated results are probed up to `YTF_DURATION_PROBE_LIMIT`.

## Why it fits a pod

- **No browser** — searching uses yt-dlp's YouTube extractor (HTTP + its own JS
  challenge solver), so the image has no Chromium and starts in ~1s.
- **MP4 is guaranteed, not hoped for** — format string prefers H.264/AAC, then
  `merge_output_format=mp4`, then remux, then a final `recodevideo=mp4` pass.
  Worst case (VP9/Opus-only upload) costs CPU but still yields a playable MP4.
- **ffmpeg is discovered explicitly** — `YTF_FFMPEG` → `PATH` → bundled
  `imageio-ffmpeg`. Without this yt-dlp silently fails to merge inside minimal
  images; `/healthz` reports `ffmpeg: false` instead of downloads failing late.
- **Non-blocking failures** — batch downloads isolate per-item errors and mark
  transient ones `retryable: true`.
  Single download errors return `{"detail": {"error": str, "retryable": bool}}`
  with **503** when a retry may help and **422** when it cannot.

## Quick start

Windows: double-click **`start.bat`**. It picks a Python that has the deps
installed, offers to export `cookies.txt` if there is none yet (calls
`make-cookies.bat` and then carries on in the same run — no restart), and
starts the server. It never launches a browser — it just prints the URL.
Set `YTF_PROXY` first if you need an outbound proxy.

Prerequisites: **Python 3.11+** and **Node.js 18+**. Node is not optional —
yt-dlp needs a JavaScript runtime to solve YouTube's n-sig challenge, and
without it the API returns no format URLs at all ("No video formats found").

If `YTF_PROXY` is unset, `start.bat` uses a local proxy already listening on
`127.0.0.1:7897` or `7890` (the usual Clash / V2Ray ports), so a plain
double-click works on a machine that already has one running.

Manual:

```bash
pip install -e ".[dev]"
ytf  # or: uvicorn youtube_fetcher.api:app --port 8080
curl -s localhost:8080/healthz
```

Three helper scripts make the usual failure modes easy to diagnose and fix:

| Script | What it does |
|---|---|
| `check.bat` | 30-second health check to run right after switching proxy nodes. Runs `check_youtube.py`, which tests three layers in order: proxy reachability (also prints the egress IP and country), list readability (is `cookies.txt` still signed in), and the player endpoint (is this node's IP flagged as a bot). The failing layer tells you what to fix: switch node, re-run `make-cookies.bat`, or switch node again. Pass a keyword to change the sample (`check.bat valorant`). |
| `make-cookies.bat` | Asks which browser to use (**Edge or Chrome**), opens a **separate** profile of it, lets you sign in to YouTube once, then exports `cookies.txt` through the browser's own DevTools protocol. This sidesteps app-bound cookie encryption, which blocks `yt-dlp --cookies-from-browser` on current Chrome/Edge. Re-running it is cheap: if `cookies.txt` already holds a session it exits immediately, and if the profile is already signed in it exports without asking you to sign in again. `start.bat` offers to run it and picks `cookies.txt` up immediately — it continues starting the server in the same run, no restart needed. |
| `stop.bat` | Kills the server even when its window is already gone. Closing a console with the X button does not always terminate uvicorn's `python` child, so the port stays bound and the next start fails with `[Errno 10048]`. Double-click it, or run `stop.bat --quiet` from a script. `start.bat` also detects a busy port and offers to take it back before launching. |
| `download-now.bat` | Runs the daily top-5 game-video downloader manually, outside the 12:00 schedule. No arguments downloads every keyword (`KEYWORDS` in `daily_top5.py`); pass keywords to download only those (e.g. `download-now.bat minecraft valorant`); `download-now.bat --dry` just lists each keyword's top-5 with view counts. Refuses to start if another instance is already running and shows the tail of `downloads/daily_top5/last_run.log` when done. |
| `fix_subs.py` | Backfills Chinese subtitles for videos that ended up with no subtitle track (e.g. after a 429 storm). Retries each video up to 3 times with a 5-minute backoff, converts vtt to srt itself, and prefers `zh-Hans` over other languages when several tracks come back. |
| `refix_zh.py` | Repairs videos that were embedded with an **English** track: strips the old subtitle stream, re-fetches a Chinese one, and embeds it as `chi`. Skips videos that already carry a `chi` track, and leaves a video untouched when YouTube has no Chinese track at all. |
| `check_youtube.py` | The logic behind `check.bat`: three-layer probe (proxy → search page → player endpoint) with a plain-language verdict. Exit codes: 0 usable, 1 proxy dead, 2 cookies dead, 3 node IP flagged — callable from scripts. |
| `clean_srt.py` | Collapses YouTube's rolling auto-captions (every cue repeats the previous line, plus 10 ms shell cues) back into normal one-line cues by matching the longest suffix of the on-screen text against the new text. `--preview` shows the diff, `--inplace` rewrites the file. |
| `rebuild_subs.py` | Re-runs the whole subtitle chain on already-downloaded videos: clean → strip the old track → re-embed → refresh the sibling `.srt` and `bilibili字幕/` copy. Use after changing the cleaning logic. |
| `retag_subs.py` | Lossless `-c copy` remux that fixes a wrong `language` tag on the subtitle stream (e.g. Chinese marked as `eng`, which shows up as English in the player's subtitle menu). |
| `bili_channels.py` | Answers "does this YouTube channel already have a Bilibili account?" by searching Bilibili users, requiring the name to actually match and the account to look real (verified, ≥1000 fans, or ≥10 uploads with ≥100 fans) so squatted handles don't count. Falls back to the first word of the name for org accounts (`T1 VALORANT` → `T1电子竞技俱乐部`), caches results 7 days in `channel_cache.json`. Runnable standalone: `py -3.12 bili_channels.py Maizen TenZ`. |
| `blocked_channels.txt` | Manual deny list. A bare line matches if the channel name **contains** it; a line starting with `=` matches the name **exactly**. Used on top of the Bilibili check, for accounts that were renamed or whose Chinese name is unrecognisable. |
| `daily_top5.py` | The daily job itself. For each keyword it scans the top 40 search hits (views-sorted, uploaded this week) and picks the first 5 that pass **all** the filters, then downloads only those ids: `duration <= 15 min`, channel not in `blocked_channels.txt`, and channel has **no Bilibili account** yet. Fewer than 5 survivors is normal — the log says `只筛出 N 个`. Only **English-language** videos are picked by default (`YTF_LANG`, detected offline from title+description via langdetect; undetectable ones are kept). Keywords that did not fill their quota are retried every `YTF_RETRY_WAIT` minutes (default 15) up to `YTF_RETRY_ROUNDS` times (default 4), so a flaky proxy node gets several chances per run. Old videos are deleted **only after** at least one new video has landed, so a failed run no longer leaves an empty folder. If every video comes back with `Sign in to confirm you're not a bot`, the run flags the node and skips the remaining keywords instead of grinding for another half hour. Each video then gets subs fetched → rolling duplicates collapsed → `mov_text` embedded as `chi` → sibling `.srt` (with BOM, for players that ignore embedded tracks) → `bilibili字幕/<same name>.srt` (no BOM, the encoding Bilibili's subtitle uploader requires). |

Search with a target length, then download the top hit:

```bash
ID=$(curl -s -X POST localhost:8080/v1/search \
      -H 'content-type: application/json' \
      -d '{"query":"big buck bunny trailer","length_s":33,"limit":3}' \
     | python -c 'import sys,json; print(json.load(sys.stdin)["results"][0]["video_id"])')

curl -s -X POST localhost:8080/v1/download \
     -H 'content-type: application/json' -d "{\"video_id\":\"$ID\"}"

curl -OJ localhost:8080/v1/files/$ID    # streams the .mp4 out of the pod
```

## Using it from your own code (no UI needed)

The web UI is optional — everything is plain REST, so downstream jobs just
speak HTTP:

1. `POST /v1/search` with `{"query": ..., "length_s": ...}` → take
   `results[0].video_id`
2. `POST /v1/download` with `{"video_id": ...}` — retry on **503**
   (`retryable: true`), don't bother on **422**
3. Get the MP4 either by `GET /v1/files/{id}` (streams `video/mp4`) **or,
   if your pod mounts the same PVC**, read `/data/downloads/{id}.mp4`
   directly — no HTTP round-trip

Batch up to 25 ids via `POST /v1/download/batch`; per-item failures are
isolated. Full Python client example: see `USAGE.md` §4.

Progress: poll `GET /v1/progress/{id}` while the download runs (404 until
yt-dlp emits its first event). `percent` is the fraction of the **whole**
download and never decreases — it accounts for a merge being two files and for
YouTube's volatile size estimate — and `files_done` / `files_total` say which
stream is in flight. `percent` is `null` until there is something honest to
report.

**Pausing and cancelling** a download in flight:

```bash
POST /v1/download/{id}/pause    # stop at the next chunk, keep the bytes fetched
POST /v1/download/{id}/resume   # continue a paused download (new attempt)
POST /v1/download/{id}/cancel   # abort and delete the partial data
```

`pause` and `cancel` return immediately and take effect at yt-dlp's next
progress callback (roughly once a second; during ffmpeg's merge a pause is too
late and the download simply finishes). While paused, `/v1/progress` reports
`status: "paused"` and the partial bytes stay on disk in a hidden
`.ytf-part-*` directory — `resume` reuses them where YouTube allows it,
otherwise the current stream is fetched again. Cancelling removes that
directory. A `POST /v1/download` that gets paused or cancelled answers **200**
with `{"status": "paused" | "cancelled", ...}` instead of an error, and the
control endpoints answer **409** when there is nothing to act on.

## Configuration

All settings are env vars read once at startup (see `settings.py`).

| Var | Default | Purpose |
| --- | --- | --- |
| `YTF_DOWNLOAD_DIR` | `./downloads` | Where MP4s land (mount a PVC here) |
| `YTF_MAX_HEIGHT` | `1080` | Resolution cap |
| `YTF_MAX_FILESIZE_MB` | `2048` | Reject oversized videos (set `0` to disable) |
| `YTF_CONCURRENT_DOWNLOADS` | `2` | Worker threads per pod |
| `YTF_DOWNLOAD_TIMEOUT` | `1800` | Per-video ceiling (s) |
| `YTF_FORMAT` / `YTF_MERGE_FORMAT` | H.264+AAC / `mp4` | Override only if you know why |
| `YTF_FFMPEG` | auto | Explicit ffmpeg binary |
| `YTF_COOKIE_FILE` | — | Netscape cookie file; needed when YouTube shows "confirm you're not a bot" |
| `YTF_PROXY` | — | Outbound proxy |
| `YTF_JS_RUNTIMES` | `node` | Comma-separated JS runtimes for the n-sig challenge (`node`, `deno`, `bun`, `quickjs`). Leave it alone unless you have a reason |
| `YTF_NO_COOKIES` | `0` | `1` = skip the cookie step in `start.bat` |
| `YTF_API_TOKEN` | — | If set, require `Authorization: Bearer <token>` (`/healthz` stays open) |
| `YTF_ALLOW_DELETE` | `0` | Enable `DELETE /v1/files/{id}` |
| `YTF_SEARCH_OVERSAMPLE_FACTOR` | `3` | Search `factor * limit` hits when `length_s` is set (raise to 4 if pages come back short) |
| `YTF_MAX_RESULTS_CAP` | `50` | Upper bound on `limit` (also clips the over-fetch) |
| `YTF_DURATION_PROBE_LIMIT` | `25` | Max candidates probed for a missing duration |

`search` matches `length_s` within a 10% tolerance. Because only a fraction of
hits fall inside a 10% window, a search with `length_s` over-fetches
`YTF_SEARCH_OVERSAMPLE_FACTOR * limit` candidates (default 3) and then filters.
If the page still comes back short, raise the factor — or raise
`YTF_MAX_RESULTS_CAP` first if the over-fetch is what got clipped. Videos whose
duration the results don't report are probed individually, capped by
`YTF_DURATION_PROBE_LIMIT` (default 25) to keep one request from fanning out.

## Deploy to AKS

```bash
az acr build -r <registry> -t youtube-fetcher:0.1.0 .
kubectl create namespace media
kubectl create secret generic youtube-fetcher-secrets -n media \
  --from-literal=YTF_API_TOKEN=<token>
# optional, if YouTube blocks your egress IPs:
#   --from-file=YTF_COOKIE_FILE=/dev/stdin < cookies.txt
kubectl apply -f deploy/aks.yaml
```

The manifest sets a non-root UID, a read-only root filesystem with `/tmp` on
`emptyDir`, liveness/readiness on `/healthz`, and `Recreate` strategy so a
`ReadWriteOnce` Azure Disk is never mounted twice.

**Rebuild the image regularly:** the downloader is only as good as its
`yt-dlp`. YouTube changes its player continuously, so a cached image silently
starts failing weeks later. `pyproject.toml` pins a floor
(`yt-dlp>=2026.10.26`) but nothing pulls a newer release on its own — wire a
CI pipeline (e.g. nightly `az acr build`) or set Dependabot/Renovate on the
`yt-dlp` dependency, then roll the deployment. Treat "downloads fail with
`ERROR: ... unable to extract` / signature errors" as a signal to rebuild
first, before debugging config.

**Datacenter IPs:** YouTube increasingly answers datacenter ranges with
"Sign in to confirm you're not a bot". Export cookies from a throwaway Google
account and mount them via `YTF_COOKIE_FILE`, or route through `YTF_PROXY`.

**Cookies work but formats are still missing:** `No video formats found!` or
`The page needs to be reloaded` with valid cookies means the **n-sig challenge
could not be solved**, not that the cookies are bad. YouTube then withholds the
format URLs (SABR). Check, in this order:

1. `node --version` works (Node 18+); `pip show yt-dlp-ejs` is installed.
2. `YTF_JS_RUNTIMES` is unset or `node` — yt-dlp's own default is `deno`, which
   is usually not installed, and then *every* download fails this way.
3. Run `yt-dlp -v --cookies cookies.txt "URL"` and look for
   `n challenge solving failed` / `Error solving n challenge`.

**`ProxyError` on every request:** yt-dlp honors stray `HTTP_PROXY` /
`HTTPS_PROXY` env vars, and a dead one breaks everything. Set `YTF_PROXY`
explicitly (e.g. your local Clash/V2Ray port) and clear the env vars —
`start.bat` does the clearing for you.

**`[Errno 10048] error while attempting to bind on address ('0.0.0.0', 8080)`:**
another process already listens on the port — almost always a previous local
run whose console was closed with the X button while `python` kept going.
`stop.bat` kills it (it matches both the port owner and any `uvicorn` python
process), or let `start.bat` take the port back when it offers. To run two
instances side by side, give the second one its own port:
`set YTF_PORT=8081`.

**Storage lifecycle:** downloads are never auto-pruned. Either let your
downstream job `DELETE` each file after consuming it, or attach a
`CronJob`/`emptyDir` for ephemeral use.

## Verify

```bash
python -m pytest tests -q   # 26 passed
```

## Layout

```
youtube_fetcher/
  settings.py   env parsing, ffmpeg resolution
  options.py    Settings -> yt-dlp option dicts
  service.py    search / download / batch / files (blocking yt-dlp API)
  models.py     pydantic request + response models
  api.py        FastAPI routes, auth, health
deploy/aks.yaml Dockerfile pyproject.toml tests/
USAGE.md        full usage guide (local run, API, web UI, AKS, troubleshooting)
```
