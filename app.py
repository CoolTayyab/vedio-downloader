from flask import Flask, request, send_file, jsonify, render_template, g
from guides import COPYRIGHT_PAGE, GUIDES
from flask_cors import CORS
import yt_dlp
import copy, json, uuid, os, glob, io, time, threading, webbrowser, zipfile, re, secrets, shutil, socket, ipaddress
import urllib.request
from urllib.parse import urlparse, parse_qs, parse_qsl, urlencode, urljoin
from collections import defaultdict
from werkzeug.middleware.proxy_fix import ProxyFix

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # API requests are tiny; reject big bodies

class VisitorIP:
    """Use the visitor IP sent by our own Pages address, and ignore that header from anyone else."""
    def __init__(self, wsgi, key):
        self.wsgi, self.key = wsgi, key.encode()

    def __call__(self, env, start_response):
        key = env.pop("HTTP_X_PROXY_KEY", "").encode("latin-1", "replace")
        ip = env.pop("HTTP_X_VISITOR_IP", "")
        if secrets.compare_digest(key, self.key):
            try:
                env["REMOTE_ADDR"] = str(ipaddress.ip_address(ip))
            except ValueError:
                pass
        return self.wsgi(env, start_response)

# Added before ProxyFix so it runs after it and has the last word.
# On a host: set PROXY_KEY to the same secret the Pages forwarder (worker.js) sends
if os.environ.get("PROXY_KEY"):
    app.wsgi_app = VisitorIP(app.wsgi_app, os.environ["PROXY_KEY"])

# Behind Railway/Back4app/Render the real client IP is in X-Forwarded-For.
# Only trust it when TRUST_PROXY=1 (set in the Dockerfile), otherwise anyone could spoof it.
if os.environ.get("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# The web page uses same-origin requests (no CORS needed). Only the browser extension may call the API cross-origin.
# ALLOWED_ORIGINS (comma separated) adds our own second address, see PEER_API below.
CORS(app, resources={r"/api/*": {"origins": [re.compile(r"^chrome-extension://[a-p]{32}$")]
                                 + [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]}},
     expose_headers=["Content-Disposition"])

# For hosts without threads and with a site allowlist (PythonAnywhere free):
# SYNC_JOBS=1    run each download inside its own request instead of in a background thread
# LOCAL_SITES    comma separated sites this server can reach itself
# PEER_API       address of our other server; the page sends every other link there
SYNC_JOBS = os.environ.get("SYNC_JOBS") == "1"
LOCAL_SITES = [d.strip() for d in os.environ.get("LOCAL_SITES", "").split(",") if d.strip()]
PEER_API = os.environ.get("PEER_API", "").rstrip("/")

DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

MAX_PLAYLIST_SIZE = 25  # max videos per batch

MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "500"))
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024

class JobError(Exception):
    """An error whose message is safe to show to the visitor."""

class QuietLogger:
    """Keep server logs short: no download-progress spam, one trimmed line per error."""
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg):
        print("[yt-dlp]", str(msg).replace("\n", " ")[:220], flush=True)

BASE_OPTS = {
    "logger": QuietLogger(),
    "noprogress": True,
    "socket_timeout": 30,
    "max_filesize": MAX_FILE_BYTES,
    # Do not force a YouTube player_client here: yt-dlp's defaults are kept up to date,
    # while pinned clients stop returning formats whenever YouTube changes something.
    "noplaylist": True,
    "quiet": True,
    # Do NOT use the "generic" extractor: it would download any direct file link
    # (.exe, .apk, .zip ...) and serve it from this domain -> Google "harmful downloads" flag.
    "allowed_extractors": ["default", "-generic"],
}

# Only these file types may ever be served to users
ALLOWED_EXTS = {".mp4", ".mp3", ".m4a", ".webm", ".mkv", ".srt", ".zip"}

# ---- optional YouTube cookies (for "Sign in to confirm you're not a bot") ----
# Set YT_COOKIES_FILE (path to a cookies.txt outside this project) or YT_COOKIES_B64 (its base64 content).
# Use a spare Google account, never your main one, and never commit the file to GitHub.
import base64
COOKIE_DOMAINS = ("youtube.com", "google.com")

def filter_cookies(text):
    """Keep only YouTube/Google cookies, so an export of the whole browser never logs visitors in elsewhere."""
    keep = ["# Netscape HTTP Cookie File"]
    for line in text.splitlines():
        parts = line.split("\t")
        domain = parts[0].removeprefix("#HttpOnly_").lstrip(".").lower()
        if len(parts) == 7 and any(domain == d or domain.endswith("." + d) for d in COOKIE_DOMAINS):
            keep.append(line)
    return "\n".join(keep) + "\n" if len(keep) > 1 else ""

def load_cookies():
    try:
        path = os.environ.get("YT_COOKIES_FILE", "").strip()
        if path:
            with open(path, encoding="utf-8") as f:
                return filter_cookies(f.read())
        b64 = os.environ.get("YT_COOKIES_B64", "").strip()
        return filter_cookies(base64.b64decode(b64).decode("utf-8")) if b64 else ""
    except Exception as e:
        print("Could not load YouTube cookies:", type(e).__name__, flush=True)
        return ""

COOKIES_TEXT = load_cookies()

def base_opts(**kw):
    """Fresh yt-dlp options. Cookies stay in memory, one copy per download, and are never written to disk."""
    opts = dict(BASE_OPTS)
    if COOKIES_TEXT:
        opts["cookiefile"] = io.StringIO(COOKIES_TEXT)
    opts.update(kw)
    return opts

# ---- rate limits per IP and per kind of request ----
hits = defaultdict(list)
hits_lock = threading.Lock()
def is_rate_limited(ip, limit=5, window=60, bucket="download"):
    now = time.time()
    key = (bucket, ip)
    with hits_lock:
        hits[key] = [t for t in hits[key] if now - t < window]
        if len(hits[key]) >= limit:
            return True
        hits[key].append(now)
        return False

# ---- limits against overload ----
MAX_ACTIVE_JOBS = int(os.environ.get("MAX_ACTIVE_JOBS", "3"))
MAX_JOBS_PER_IP = int(os.environ.get("MAX_JOBS_PER_IP", "2"))  # one visitor cannot take every slot
MAX_JOB_SECONDS = 2 * 3600  # stop downloads that run longer than this
MIN_FREE_MB = int(os.environ.get("MIN_FREE_MB", "150"))  # refuse new jobs when less than this much disk is free

ALLOWED_TYPES = {"mp4", "mp3", "srt"}
ALLOWED_QUALITIES = {"best", "1080p", "720p", "480p", "360p"}
JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")

ACTIVE = ("downloading", "processing")

def low_disk():
    try:
        free_mb = shutil.disk_usage(DOWNLOAD_DIR).free // (1024 * 1024)
    except OSError:
        return False
    if free_mb < MIN_FREE_MB:
        print(f"[busy] low disk space: {free_mb} MB free (need {MIN_FREE_MB} MB)", flush=True)
        return True
    return False

def reserve_job(ip):
    """Check the limits and take a slot in one step (no race). Returns a job id, or None when busy."""
    if low_disk():
        return None
    with jobs_lock:
        active = [j for j in jobs.values() if j.get("status") in ACTIVE]
        if len(active) >= MAX_ACTIVE_JOBS or sum(j.get("ip") == ip for j in active) >= MAX_JOBS_PER_IP:
            print(f"[busy] {len(active)} active jobs (max {MAX_ACTIVE_JOBS}, {MAX_JOBS_PER_IP} per visitor)", flush=True)
            return None
        job_id = uuid.uuid4().hex
        jobs[job_id] = {"created": time.time(), "ip": ip, "status": "downloading", "percent": 0, "detail": "Starting..."}
        return job_id

def check_limits(d):
    """Progress-hook guard. max_filesize is ignored for HLS/DASH streams, so count real bytes too."""
    if (d.get("downloaded_bytes") or 0) > MAX_FILE_BYTES:
        raise JobError(f"This video is too large (max {MAX_FILE_MB} MB). Please choose a lower quality.")
    if low_disk():
        raise JobError("The server is out of space right now. Please try again later.")

def reject_live(info, *, incomplete=False):
    if info.get("is_live"):
        raise JobError("Live streams cannot be downloaded.")
    return None

def check_url(url):
    """Return an error message if the URL is unsafe (not http/https, or points to a private/internal address)."""
    if not url or len(url) > 2048:
        return "Please paste a valid link."
    try:
        u = urlparse(url)
    except ValueError:
        return "Please paste a valid link."
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        return "Please paste a valid http or https link."
    host = u.hostname.lower()
    if host == "youtube.com" or host.endswith(".youtube.com"):
        # personal pages of whichever account the server's cookies belong to
        if u.path.startswith("/feed") or {"WL", "LL", "LM"} & set(parse_qs(u.query).get("list", [])):
            return "Personal YouTube lists cannot be downloaded."
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return "Please paste a valid link."
    if port not in (80, 443):
        return "This link is not allowed."
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return "This link's website could not be found. Please check the link."
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return "This link is not allowed."
    return None

# Share links that yt-dlp cannot read itself; they redirect to the real post.
SHARE_LINKS = {"facebook.com": re.compile(r"^/share/"), "instagram.com": re.compile(r"^/share/"),
               "reddit.com": re.compile(r"/s/")}

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args): return None

def share_site(url):
    host = (urlparse(url).hostname or "").lower()
    return next((d for d in SHARE_LINKS if host == d or host.endswith("." + d)), None)

def resolve_share_link(url):
    """Turn a facebook.com/share/... style link into the real video link. Other links come back unchanged.
    Only follows redirects that stay on the same site, and checks every step like a pasted link."""
    site, current = share_site(url), url
    if not site:
        return url
    opener = urllib.request.build_opener(_NoRedirect)
    for _ in range(4):
        if not SHARE_LINKS[site].search(urlparse(current).path):
            u = urlparse(current)
            query = [(k, v) for k, v in parse_qsl(u.query) if k not in ("rdid", "share_url")]
            return u._replace(query=urlencode(query), fragment="").geturl()
        target = None
        try:
            opener.open(urllib.request.Request(current, headers={"User-Agent": "curl/8"}), timeout=15).close()
        except urllib.error.HTTPError as e:
            target = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            e.close()
        except OSError:
            pass
        if not target:
            return url
        current = urljoin(current, target)
        if share_site(current) != site or check_url(current):
            return url
    return url

jobs = {}
jobs_lock = threading.Lock()

def set_job(job_id, **kw):
    with jobs_lock:
        j = jobs.setdefault(job_id, {"created": time.time()})
        if j.get("cancel") and kw.get("status") in ("downloading", "processing"):
            kw.pop("status")  # never overwrite a cancel request
        j.update(kw)

def is_cancelled(job_id):
    with jobs_lock:
        return bool(jobs.get(job_id, {}).get("cancel"))

def check_cancel(job_id):
    if is_cancelled(job_id):
        raise yt_dlp.utils.DownloadCancelled("cancelled")

def remove_job_files(job_id):
    for f in glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}*")):
        try: os.remove(f)
        except OSError: pass

def janitor():
    """Every 5 min: delete leftover files/jobs older than 60 min (abandoned downloads)."""
    while True:
        time.sleep(300)
        clean_up(3600)

def clean_up(max_age):
    now = time.time()
    with jobs_lock:
        for jid, v in list(jobs.items()):
            age = now - v.get("created", now)
            if v.get("status") in ACTIVE:
                if age > MAX_JOB_SECONDS:
                    v["cancel"] = v["discard"] = True
            elif age > max_age:
                jobs.pop(jid)
        running = tuple(jid for jid, v in jobs.items() if v.get("status") in ACTIVE)
    for f in glob.glob(os.path.join(DOWNLOAD_DIR, "*")):
        try:
            if not os.path.basename(f).startswith(running) and now - os.path.getmtime(f) > max_age:
                os.remove(f)
        except OSError:
            pass
    with hits_lock:
        for k in [k for k, v in hits.items() if not v or now - v[-1] > 3600]:
            hits.pop(k, None)

if not SYNC_JOBS:
    threading.Thread(target=janitor, daemon=True).start()

def friendly_error_message(ex):
    if isinstance(ex, JobError):
        return str(ex)
    r = str(ex or "").lower()
    if "not a bot" in r or "confirm you" in r:
        return "YouTube is temporarily blocking this server, so this link cannot be downloaded right now. Please try again later or try a link from another site."
    if "no subtitles" in r:
        return "No subtitles are available for this video."
    if "private" in r:
        return "This video is private and cannot be downloaded."
    if "unavailable" in r or "removed" in r or "deleted" in r:
        return "This video is unavailable. It may have been removed."
    if "sign in" in r or "logged-in" in r or "log in" in r or "age-restricted" in r or "confirm your age" in r:
        return "This video is age-restricted or requires login, so it cannot be downloaded."
    if "copyright" in r:
        return "This video is blocked due to copyright."
    if "403" in r:
        return "The site refused the request (403). Please try again in a moment."
    if "404" in r:
        return "Video not found. Please check the link."
    if "unsupported url" in r or "no suitable extractor" in r:
        return "This link is not supported. Please paste a direct video link."
    if "ffmpeg" in r:
        return "Server is missing a required tool (ffmpeg) to process this video."
    if "network" in r or "timed out" in r or "connection" in r:
        return "Network problem while contacting the site. Please try again."
    if "live" in r:
        return "Live streams cannot be downloaded."
    return "Something went wrong while processing this link. Please check the URL and try again."

def format_opts(media_type, quality):
    """Prefer the asked resolution and mp4, but always fall back to whatever the site offers."""
    if media_type == "mp3":
        return {"format": "bestaudio/best"}
    res = "res" if quality == "best" else f"res:{quality.rstrip('p')}"
    return {"format": "bv*+ba/b", "format_sort": [res, "ext:mp4:m4a"], "match_filter": reject_live}

SUB_LANGS = {"en", "ur", "hi", "ar", "es", "fr", "de", "pt", "ru", "tr", "id", "bn"}

def apply_media_opts(opts, media_type, subs=""):
    """Format options for mp4 / mp3. Subtitles are fetched in a separate pass (download_subs)."""
    if media_type == "mp3":
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    else:
        opts["merge_output_format"] = "mp4"
        opts["postprocessors"] = [{"key": "FFmpegVideoRemuxer",
                                   "preferedformat": "flv>mp4/ts>mp4/mov>mp4/avi>mp4/3gp>mp4/m4v>mp4"}]
    return opts

SUB_CLIENT_ATTEMPTS = [["tv"], ["web_embedded"], ["tv_simply"], ["ios"], ["web", "mweb"]]

def download_subs(url, outtmpl, subs, job_id, playlist_items=None):
    """Separate pass for subtitles. web/mweb need a PO token for subtitles, so try other
    clients first and stop as soon as an .srt file exists."""
    last_err = None
    for clients in SUB_CLIENT_ATTEMPTS:
        opts = base_opts(
                    extractor_args={"youtube": {"player_client": clients}},
                    skip_download=True, ignore_no_formats_error=True,
                    writesubtitles=True, writeautomaticsub=True,
                    subtitleslangs=[subs], subtitlesformat="srt/vtt/best", outtmpl=outtmpl,
                    postprocessors=[{"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"}])
        if playlist_items:
            opts.update(noplaylist=False, playlist_items=playlist_items, ignoreerrors=True)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
            last_err = None
        except yt_dlp.utils.DownloadCancelled:
            raise
        except Exception as ex:
            last_err = ex
            continue
        if glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}*.srt")):
            return info
    if last_err:
        raise last_err
    return info

def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s or "download").strip()[:80] or "download"

def resolve_range(total, start, end):
    """Return (start, end) validated, or raise ValueError with a friendly message."""
    try:
        start = int(start) if start not in (None, "") else 1
        end = int(end) if end not in (None, "") else min(total, start + MAX_PLAYLIST_SIZE - 1)
    except (TypeError, ValueError):
        raise JobError("Start and end must be numbers.")
    if start < 1 or end < start:
        raise JobError("Invalid range: start must be 1 or more and end must not be less than start.")
    if start > total:
        raise JobError(f"This playlist only has {total} videos.")
    end = min(end, total)
    if end - start + 1 > MAX_PLAYLIST_SIZE:
        raise JobError(f"You can download at most {MAX_PLAYLIST_SIZE} videos at a time. Please choose a smaller range.")
    return start, end

# ---- reading a link is the slow part (10-35 s on YouTube), so do it once and reuse it ----
INFO_TTL = 600
info_cache = {}  # url -> (time, raw yt-dlp result); single videos only
info_lock = threading.Lock()
link_locks = [threading.Lock() for _ in range(32)]

def read_link(url):
    """Raw yt-dlp result for a link. Single videos are remembered for 10 minutes, playlists come back flat.
    If the same link is already being read (preview still loading), wait for that result."""
    with link_locks[hash(url) % len(link_locks)]:
        return _read_link(url)

def _read_link(url):
    now = time.time()
    with info_lock:
        for k in [k for k, v in info_cache.items() if now - v[0] > INFO_TTL]:
            info_cache.pop(k)
        hit = info_cache.get(url)
        if hit:
            return copy.deepcopy(hit[1])
    with yt_dlp.YoutubeDL(base_opts(noplaylist=False, extract_flat=True)) as ydl:
        info = ydl.extract_info(url, download=False, process=False)
        for _ in range(3):  # short links and redirects point to the real page
            if info.get("_type") not in ("url", "url_transparent"):
                break
            info = ydl.extract_info(info["url"], download=False, process=False, ie_key=info.get("ie_key"))
        if info.get("_type", "video") != "video":
            return ydl.process_ie_result(info, download=False)
    with info_lock:
        if len(info_cache) >= 50:
            info_cache.pop(next(iter(info_cache)))
        info_cache[url] = (now, copy.deepcopy(info))
    return info

def download_link(opts, url, info=None):
    """Download using what read_link already found; if that has gone stale, read the link again."""
    if info:
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.process_ie_result(copy.deepcopy(info), download=True)
        except (yt_dlp.utils.DownloadCancelled, JobError):
            raise
        except Exception:
            with info_lock:
                info_cache.pop(url, None)
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=True)

def run_download_job(job_id, url, media_type, quality, start, end, subs=""):
    try:
        set_job(job_id, status="downloading", percent=0, detail="Checking link (can take up to 30 seconds)...")
        url = resolve_share_link(url)
        info = read_link(url)
        check_cancel(job_id)
        is_playlist = info.get("_type") == "playlist" and info.get("entries")
        if is_playlist:
            entries = [e for e in info["entries"] if e]
            total = info.get("playlist_count") or len(entries)
            s, e = resolve_range(total, start, end)
            run_playlist_download_job(job_id, url, media_type, quality, info.get("title"), s, e, subs)
        else:
            run_single_download_job(job_id, url, media_type, quality, subs, info)
    except yt_dlp.utils.DownloadCancelled:
        remove_job_files(job_id)
        set_job(job_id, status="cancelled", detail="Cancelled")
    except Exception as ex:
        remove_job_files(job_id)
        if is_cancelled(job_id):
            set_job(job_id, status="cancelled", detail="Cancelled")
        else:
            set_job(job_id, status="error", error=friendly_error_message(ex))

def run_single_download_job(job_id, url, media_type, quality, subs="", info=None):
    def hook(d):
        check_cancel(job_id)
        check_limits(d)
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = (d.get("downloaded_bytes", 0) / total * 100) if total else 0
            set_job(job_id, status="downloading", percent=round(pct, 1), detail="")
        elif d["status"] == "finished":
            set_job(job_id, status="processing", percent=100, detail="Processing...")
    opts = base_opts(
                **format_opts(media_type, quality),
                outtmpl=os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s"),
                progress_hooks=[hook])
    apply_media_opts(opts, media_type, subs)
    title = "download"
    if media_type != "srt":
        title = safe_name(download_link(opts, url, info).get("title"))
    if subs or media_type == "srt":
        lang = subs or "en"
        set_job(job_id, status="processing", percent=100, detail="Fetching subtitles...")
        try:
            sinfo = download_subs(url, os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s"), lang, job_id)
            if media_type == "srt":
                title = safe_name(sinfo.get("title"))
        except Exception:
            if media_type == "srt":
                raise
    files = [f for f in glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}.*")) if not f.endswith(".zip")]
    sub_files = [f for f in files if f.endswith(".srt")]
    media_files = [f for f in files if f not in sub_files and not f.endswith((".part", ".ytdl", ".vtt"))
                   and os.path.splitext(f)[1].lower() in ALLOWED_EXTS]
    note = ""
    if (subs or media_type == "srt") and not sub_files:
        note = "No subtitles are available for this video."
    if media_type == "srt":
        if not sub_files:
            raise Exception("No subtitles are available for this video.")
        path = sub_files[0]
        set_job(job_id, status="finished", percent=100, file_path=path,
                download_name=f"{title}{path[len(os.path.join(DOWNLOAD_DIR, job_id)):]}", detail="", note="")
        return
    if not media_files:
        raise Exception("download failed")
    media = media_files[0]
    ext = os.path.splitext(media)[1]
    if sub_files:
        zip_path = os.path.join(DOWNLOAD_DIR, f"{job_id}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
            z.write(media, arcname=f"{title}{ext}")
            for sf in sub_files:
                z.write(sf, arcname=f"{title}{sf[len(os.path.join(DOWNLOAD_DIR, job_id)):]}")
        for f in files:
            try: os.remove(f)
            except OSError: pass
        set_job(job_id, status="finished", percent=100, file_path=zip_path,
                download_name=f"{title}.zip", detail="", note="")
    else:
        set_job(job_id, status="finished", percent=100, file_path=media,
                download_name=f"{title}{ext}", detail="", note=note)

def run_playlist_download_job(job_id, url, media_type, quality, playlist_title, start, end, subs=""):
    batch = end - start + 1
    def hook(d):
        check_cancel(job_id)
        check_limits(d)
        idx = d.get("info_dict", {}).get("playlist_index") or start
        pos = max(1, min(batch, idx - start + 1))
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            frac = (d.get("downloaded_bytes", 0) / total) if total else 0
            pct = ((pos - 1) + frac) / batch * 100
            set_job(job_id, status="downloading", percent=round(pct, 1), detail=f"Video {pos} of {batch}")
        elif d["status"] == "finished":
            set_job(job_id, detail=f"Video {pos} of {batch} - processing")
    opts = base_opts(
                noplaylist=False,
                playlist_items=f"{start}-{end}",
                **format_opts(media_type, quality),
                outtmpl=os.path.join(DOWNLOAD_DIR, f"{job_id}_%(playlist_index)s - %(title)s.%(ext)s"),
                progress_hooks=[hook],
                ignoreerrors=True)
    apply_media_opts(opts, media_type, subs)
    stopped = False
    try:
        if media_type != "srt":
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadCancelled:
        stopped = True
    if (subs or media_type == "srt") and not stopped:
        set_job(job_id, detail="Fetching subtitles...")
        try:
            download_subs(url, os.path.join(DOWNLOAD_DIR, f"{job_id}_%(playlist_index)s - %(title)s.%(ext)s"),
                          subs or "en", job_id, f"{start}-{end}")
        except Exception:
            pass
    with jobs_lock:
        discard = bool(jobs.get(job_id, {}).get("discard"))
    if stopped and discard:
        raise yt_dlp.utils.DownloadCancelled("cancelled")
    # keep only fully finished files (skip .part, fragments like .f137.mp4, temp files)
    bad = re.compile(r"(\.part|\.ytdl|\.temp|\.vtt|\.f\d+(-\w+)?\.\w+|\.zip)$", re.I)
    files = [f for f in sorted(glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}_*"))) if not bad.search(f) and os.path.splitext(f)[1].lower() in ALLOWED_EXTS]
    if not files:
        if stopped:
            raise yt_dlp.utils.DownloadCancelled("cancelled")
        raise Exception("download failed")
    set_job(job_id, status="processing", percent=100, detail="Creating ZIP...")
    zip_path = os.path.join(DOWNLOAD_DIR, f"{job_id}.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            z.write(f, arcname=os.path.basename(f)[len(job_id) + 1:])

    for f in glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}_*")):
        try: os.remove(f)
        except OSError: pass
    name = f"{safe_name(playlist_title)} ({start}-{end}){' - partial' if stopped else ''}.zip"
    set_job(job_id, status="finished", percent=100, file_path=zip_path, download_name=name, detail="")

@app.route("/")
def index():
    return render_template("index.html")

# ---- simple info pages (About / Privacy / Terms / Contact) ----
SITE_URL = os.environ.get("SITE_URL", "https://tayyabsdownloader.pythonanywhere.com").rstrip("/")  # main address, used for canonical links and the sitemap
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "your-email@example.com")  # set CONTACT_EMAIL on the host, or edit here

PAGES = {
    "about": ("About", """
<p>This is a free online tool that lets you save videos and audio from public links as MP4, MP3 or subtitle (SRT) files.</p>
<p>You paste a public link, choose a format and quality, and the file is prepared and sent to your browser's Downloads folder.</p>
<p><strong>What this site does not do:</strong> it does not ask for passwords or payment details, and it does not install any software on your device. You can optionally create a simple profile (a name and an optional email); it is saved only in your own browser and is not sent to our server.</p>
<p>Only download content you own or have permission to download.</p>"""),
    "privacy": ("Privacy Policy", """
<p>You do not need an account to use the tool. On your first visit you may create an optional profile (a name and an optional email) and the tool keeps a list of your recent downloads. <strong>Both are stored only in your own browser (local storage) on your device and are never sent to our server.</strong> You can delete them at any time from the profile window in the top-right corner, or by clearing your browser data.</p>
<p><strong>Links you paste</strong> are sent to our server only to prepare your file. Prepared files are deleted automatically shortly after your download finishes (and in any case within about an hour).</p>
<p><strong>Logs:</strong> like most servers, our hosting may keep technical logs such as IP address and request time for security and abuse prevention.</p>
<p><strong>Cookies and advertising:</strong> our own code does not set tracking cookies. The home page can show a banner from Adsterra, marked "Advertisement". Adsterra and its advertisers may use cookies or similar technologies and receive your IP address and browser details to show and measure ads. The banner runs in a separate frame and cannot read the links you paste, your profile or your download history. See the <a href="https://adsterra.com/privacy-policy/" rel="nofollow noopener" target="_blank">Adsterra privacy policy</a>.</p>
<p>If you have questions, contact us at the email on the Contact page.</p>"""),
    "terms": ("Terms of Use", """
<p>By using this tool you agree to the following:</p>
<ul>
<li>Use it only for content you own, content that is in the public domain, or content you have permission to download.</li>
<li>You are responsible for following the terms of the website you download from and the copyright laws of your country.</li>
<li>Do not use the tool to harm, overload or abuse the service. Requests may be rate-limited.</li>
<li>The service is provided "as is" without any guarantee that it will always be available or work for every link.</li>
</ul>
<p>We may block links or users at any time. We respect copyright; if you believe content is being misused, please contact us.</p>"""),
    "contact": ("Contact", """
<p>For questions, copyright concerns or feedback, email us at:</p>
<p><strong>{email}</strong></p>"""),
    "video-quality-guide": ("Which Video Quality Should You Choose? 360p to 1080p", """
<p>Choose 720p for watching on a phone, 1080p for a laptop or TV, and 360p or 480p when storage or data is short. The rest of this page explains why, and when audio only is the better choice.</p>
<h2>What the numbers mean</h2>
<p>The number is the height of the picture in pixels. A 1080p widescreen video is 1920 by 1080 pixels, and a 720p one is 1280 by 720. More pixels show more detail, but they also make a bigger file.</p>
<table>
<tr><th>Quality</th><th>Widescreen size</th><th>Good for</th></tr>
<tr><td>360p</td><td>640 x 360</td><td>Talks and lectures on a small screen, very little storage</td></tr>
<tr><td>480p</td><td>854 x 480</td><td>Phones, when you want a small file</td></tr>
<tr><td>720p</td><td>1280 x 720</td><td>Most phones and tablets</td></tr>
<tr><td>1080p</td><td>1920 x 1080</td><td>Laptops, monitors and TVs, or video you plan to edit</td></tr>
</table>
<h2>A higher number can't add detail</h2>
<p>If a video was uploaded in 480p, nothing can turn it into a real 1080p video. When the quality you pick isn't available, you get the closest one below it.</p>
<h2>How much space will it need?</h2>
<p>It depends on the length and on how much moves on screen. A slideshow with a voice stays small, while sport or gaming footage of the same length can be several times bigger. If you are saving a long series, download one video first and check its size.</p>
<h2>When MP3 makes more sense</h2>
<p>If you only need to listen, as with your own recorded lecture or podcast, choose MP3. The file is far smaller than video, and it plays with the screen off.</p>
<p>Reading along helps too. See <a href="/how-to-use-srt-subtitles">how to use SRT subtitles</a>.</p>"""),
    "how-to-use-srt-subtitles": ("How to Use SRT Subtitles on a Phone or Computer", """
<p>Put the SRT file in the same folder as the video and give both the same name, for example lecture.mp4 and lecture.srt. Most video players will then load the subtitles on their own.</p>
<h2>What is an SRT file?</h2>
<p>It is a plain text file. Each entry has a number, a start and end time, and the words to show:</p>
<pre>1
00:00:01,000 --&gt; 00:00:04,000
Welcome to the first lesson.</pre>
<p>Because it is only text, you can open it in Notepad, fix a spelling mistake and save it again.</p>
<h2>On a computer</h2>
<ol>
<li>Open the video in VLC, which is a free player.</li>
<li>If the subtitles don't appear, open the Subtitle menu and choose Add Subtitle File.</li>
<li>Pick your SRT file.</li>
</ol>
<h2>On a phone</h2>
<p>Use a player that supports subtitle files, such as VLC for Android or iPhone. Copy both files to the same folder, open the video, and choose the subtitle track from the player's menu.</p>
<h2>Common problems</h2>
<ul>
<li><strong>Strange symbols instead of Urdu, Hindi or Arabic:</strong> open the file in Notepad, choose Save As and set the encoding to UTF-8.</li>
<li><strong>The words come too early or too late:</strong> VLC can shift them. On a computer, press G or H while the video plays.</li>
<li><strong>No subtitles to download:</strong> not every video has them, and the automatic ones can contain mistakes.</li>
</ul>
<p>Choosing a file size as well? Read the <a href="/video-quality-guide">video quality guide</a>.</p>"""),
}

# search result descriptions, one per info page
PAGE_DESCRIPTIONS = {
    "about": "What Tayyab's Downloader does, how it handles your files, and what it never asks you for.",
    "privacy": "How Tayyab's Downloader treats the links you paste, your files, server logs and the optional profile kept in your browser.",
    "terms": "The rules for using Tayyab's Downloader, including downloading only content you own or have permission to save.",
    "contact": "How to contact Tayyab's Downloader with a question, feedback or a copyright concern.",
    "video-quality-guide": "360p, 480p, 720p or 1080p? See what each video quality is good for, how it affects file size, and when an MP3 is the better choice.",
    "how-to-use-srt-subtitles": "Learn how to open SRT subtitles with a video on a phone or computer, and how to fix wrong symbols and bad timing.",
}

# guide articles and the copyright page live in guides.py
for _slug, (_title, _description, _card, _body) in GUIDES.items():
    PAGES[_slug], PAGE_DESCRIPTIONS[_slug] = (_title, _body), _description
PAGES["copyright"], PAGE_DESCRIPTIONS["copyright"] = (COPYRIGHT_PAGE[0], COPYRIGHT_PAGE[2]), COPYRIGHT_PAGE[1]

GUIDE_CARDS = [(_slug, _guide[0], _guide[2]) for _slug, _guide in GUIDES.items()] + [
    ("video-quality-guide", PAGES["video-quality-guide"][0], "360p to 1080p, and when MP3 is the better choice."),
    ("how-to-use-srt-subtitles", PAGES["how-to-use-srt-subtitles"][0], "Open them, fix strange symbols and correct the timing."),
]
PAGES["guides"] = ("Video Guides", "<p>Practical help with saving, playing, shrinking and reusing videos.</p>" + "".join(
    f'<h2><a href="/{slug}">{title}</a></h2><p>{card}</p>' for slug, title, card in GUIDE_CARDS))
PAGE_DESCRIPTIONS["guides"] = "Simple guides to backing up your videos, choosing a format and quality, fixing playback, using subtitles and finding free-to-use videos."

PAGE_TEMPLATE = """<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 64 64%27%3E%3Crect width=%2764%27 height=%2764%27 rx=%2714%27 fill=%27%237c5cff%27/%3E%3Cpath d=%27M32 14v24m-12-10l12 12 12-12M18 50h28%27 stroke=%27white%27 stroke-width=%278%27 fill=%27none%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27/%3E%3C/svg%3E"><title>{title} | Tayyab's Downloader</title>
<meta name="description" content="{description}"><link rel="canonical" href="{canonical}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Tayyab's Downloader"><meta property="og:title" content="{title}">
<meta property="og:description" content="{description}"><meta property="og:url" content="{canonical}"><meta name="twitter:card" content="summary">
<style>body{{margin:0;min-height:100vh;font-family:'Segoe UI',Arial,sans-serif;color:#f1f2f6;background:#0f1224;padding:24px}}
.box{{max-width:720px;margin:0 auto;background:#171b2e;border-radius:16px;padding:28px;line-height:1.6}}
h1{{margin-top:0;background:linear-gradient(90deg,#7c5cff,#22d3ee);-webkit-background-clip:text;background-clip:text;color:transparent}}
a{{color:#22d3ee}}nav{{margin-top:22px;font-size:.9rem}}nav a{{margin-right:14px}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #2c3252;padding:8px;text-align:left}}pre{{background:#0f1224;padding:12px;border-radius:8px;overflow-x:auto}}
*{{box-sizing:border-box}}h1,p,li{{overflow-wrap:anywhere}}td,th{{overflow-wrap:break-word}}nav a{{display:inline-block}}@media(max-width:520px){{body{{padding:12px}}.box{{padding:18px}}h1{{font-size:1.6rem}}table{{font-size:.88rem}}th,td{{padding:6px}}}}</style></head><body>
<div class="box"><h1>{title}</h1>{body}
<nav><a href="/">Home</a><a href="/about">About</a><a href="/privacy">Privacy</a><a href="/terms">Terms</a><a href="/contact">Contact</a><a href="/copyright">Copyright</a><a href="/guides">Guides</a></nav></div></body></html>"""

@app.route("/<page>")
def info_page(page):
    if page not in PAGES:
        return jsonify({"error": "Not found"}), 404
    title, body = PAGES[page]
    return PAGE_TEMPLATE.format(title=title, body=body.replace("{email}", CONTACT_EMAIL),
                                description=PAGE_DESCRIPTIONS[page], canonical=f"{SITE_URL}/{page}"), 200, {"Content-Type": "text/html; charset=utf-8"}

@app.route("/robots.txt")
def robots():
    return (f"User-agent: *\nDisallow: /api/\nDisallow: /download\nDisallow: /ad-frame/\n\nSitemap: {SITE_URL}/sitemap.xml\n",
            200, {"Content-Type": "text/plain; charset=utf-8"})

# Adsterra banner on the home page of the main address. Set ADS_ENABLED = False to turn it off.
# Our ad is loaded from the partner site's address and theirs from ours (/ad-frame), because the ad
# script needs allow-same-origin to work and must never get that on the page it is shown on.
ADS_ENABLED = True
AD_HOST = "https://bauval.org/22/"  # this Adsterra server also works on networks that break QUIC
AD_PARTNER = os.environ.get("AD_PARTNER", "https://quicklancestudio.pythonanywhere.com")
AD_SIZES = {"desktop": (None, 468, 60), "mobile": (None, 320, 50)}  # our own banner, served by the partner
AD_FRAME_UNITS = {"desktop": ("ada0b3c9e40ff4e884efb51e95daedf3", 468, 60), "mobile": ("f98222f479bc9e8c4fc2600eef62dadd", 320, 50)}  # QuickLance units
PARTNER_ADS_ENABLED = False  # QuickLance banner: off since 2026-12-24 (adult ads are on for it at Adsterra, AdSense review pending)

def show_ads():
    return ADS_ENABLED and request.host.lower() == urlparse(SITE_URL).netloc

@app.route("/ad-frame/<unit>")
def ad_frame(unit):
    """An ad for our partner site. It runs on this address, not theirs, so the ad script cannot read their page."""
    # Only inside a frame: opened directly, the ad script would run as this site.
    if not PARTNER_ADS_ENABLED or unit not in AD_FRAME_UNITS or request.headers.get("Sec-Fetch-Dest") != "iframe":
        return jsonify({"error": "Not found"}), 404
    key, width, height = AD_FRAME_UNITS[unit]
    options = json.dumps({"key": key, "format": "iframe", "height": height, "width": width, "params": {}})
    return (f'<!DOCTYPE html><html><head><meta name="robots" content="noindex"></head><body style="margin:0;overflow:hidden">'
            f'<script>atOptions={options}</script><script data-cfasync="false" src="{AD_HOST}{key}" '
            f'onload="parent.postMessage(\'ad-ready\',\'{AD_PARTNER}\')"></script></body></html>', 200, {
        "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
        "Content-Security-Policy": f"frame-ancestors {AD_PARTNER}"})

@app.route("/sitemap.xml")
def sitemap():
    urls = "".join(f"<url><loc>{SITE_URL}/{p}</loc></url>" for p in ("", *PAGES))
    return (f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
            200, {"Content-Type": "application/xml; charset=utf-8"})

# Google Search Console ownership verification (must be served at the site root)
@app.route("/google7f332598abb08dc8.html")
def google_verification():
    return "google-site-verification: google7f332598abb08dc8.html", 200, {"Content-Type": "text/html; charset=utf-8"}

def best_thumb(info):
    thumbs = [t for t in info.get("thumbnails") or [] if str(t.get("url", "")).startswith("https://")]
    return max(thumbs, key=lambda t: t.get("preference") or 0)["url"] if thumbs else None

@app.route("/api/info", methods=["POST"])
def api_info():
    if is_rate_limited(request.remote_addr, limit=20, window=60, bucket="info"):
        return jsonify({"error": "Too many requests. Please wait a minute."}), 429
    url = str((request.get_json(silent=True) or {}).get("url", "")).strip()
    if not url:
        return jsonify({"error": "No URL"}), 400
    bad = check_url(url)
    if bad:
        return jsonify({"error": bad}), 400
    try:
        info = read_link(resolve_share_link(url))
        if info.get("_type") == "playlist" and info.get("entries"):
            entries = [e for e in info["entries"] if e]
            count = info.get("playlist_count") or len(entries)
            thumb = info.get("thumbnail")
            if not thumb and entries:
                thumbs = entries[0].get("thumbnails") or []
                thumb = thumbs[-1]["url"] if thumbs else None
            return jsonify({"type": "playlist", "title": info.get("title"), "count": count,
                            "thumbnail": thumb, "too_large": count > MAX_PLAYLIST_SIZE,
                            "max_batch": MAX_PLAYLIST_SIZE})
        return jsonify({"type": "video", "title": info.get("title"), "thumbnail": info.get("thumbnail") or best_thumb(info),
                        "duration": info.get("duration"), "uploader": info.get("uploader")})
    except Exception as ex:
        return jsonify({"error": friendly_error_message(ex)}), 400

@app.route("/api/start-download", methods=["POST"])
def start_download():
    ip = request.remote_addr
    if is_rate_limited(ip, bucket="start"):
        return jsonify({"error": "Too many requests. Please wait a minute."}), 429
    data = request.get_json(silent=True) or {}
    url = str(data.get("url", "")).strip()
    if not url:
        return jsonify({"error": "No URL"}), 400
    media_type = data.get("type", "mp4")
    quality = data.get("quality", "best")
    if media_type not in ALLOWED_TYPES or quality not in ALLOWED_QUALITIES:
        return jsonify({"error": "Invalid options."}), 400
    bad = check_url(url)
    if bad:
        return jsonify({"error": bad}), 400
    start, end = data.get("start"), data.get("end")
    subs = data.get("subs", "")
    if subs not in SUB_LANGS:
        subs = ""
    if SYNC_JOBS:
        clean_up(600)
    job_id = reserve_job(ip)
    if not job_id:
        return jsonify({"error": "The server is busy right now. Please try again in a minute."}), 503
    job = (job_id, url, media_type, quality, start, end, subs)
    if SYNC_JOBS:
        run_download_job(*job)
    else:
        threading.Thread(target=run_download_job, args=job, daemon=True).start()
    return jsonify({"job_id": job_id})

@app.route("/api/cancel/<job_id>", methods=["POST"])
def cancel(job_id):
    if not JOB_ID_RE.match(job_id):
        return jsonify({"ok": False}), 400
    discard = request.args.get("discard") == "1"
    with jobs_lock:
        j = jobs.get(job_id)
        if j and j.get("status") not in ("finished", "error", "cancelled"):
            j["cancel"] = True
            j["discard"] = discard
            j["detail"] = "Cancelling..."
    return jsonify({"ok": True})

@app.route("/api/progress/<job_id>")
def progress(job_id):
    if not JOB_ID_RE.match(job_id):
        return jsonify({"status": "error", "error": "Unknown job"}), 404
    with jobs_lock:
        j = jobs.get(job_id)
        if not j:
            return jsonify({"status": "error", "error": "Unknown job"}), 404
        if j.get("status") == "cancelled":
            return jsonify({"status": "cancelled", "percent": 0, "error": None, "detail": "Cancelled"})
        return jsonify({"status": j.get("status"), "percent": j.get("percent", 0),
                        "error": j.get("error"), "detail": j.get("detail", ""),
                        "note": j.get("note", "")})

@app.route("/api/fetch/<job_id>")
def fetch(job_id):
    if not JOB_ID_RE.match(job_id):
        return jsonify({"error": "Not ready"}), 400
    with jobs_lock:
        j = jobs.get(job_id)
    if not j or j.get("status") != "finished":
        return jsonify({"error": "Not ready"}), 400
    path = j["file_path"]
    resp = send_file(path, as_attachment=True, download_name=j["download_name"])
    def cleanup():
        time.sleep(30)
        try: os.remove(path)
        except OSError: pass
        with jobs_lock:
            jobs.pop(job_id, None)
    if SYNC_JOBS:  # small disk: delete now, the open file can still be sent (Linux)
        try: os.remove(path)
        except OSError: pass
        with jobs_lock:
            jobs.pop(job_id, None)
    else:
        threading.Thread(target=cleanup, daemon=True).start()
    return resp

# direct flow used by the Chrome extension (single video, no progress)
@app.route("/download")
def download():
    ip = request.remote_addr
    # other websites must not be able to start downloads with an <img>, <iframe>, <video> ... tag
    if request.headers.get("Sec-Fetch-Dest", "empty") not in ("empty", "document"):
        return jsonify({"error": "Not allowed."}), 403
    if is_rate_limited(ip, bucket="direct"):
        return jsonify({"error": "Too many requests. Please wait a minute."}), 429
    url = request.args.get("url", "").strip()
    media_type = request.args.get("type", "mp4")
    quality = request.args.get("quality", "best")
    if not url:
        return jsonify({"error": "No URL"}), 400
    bad = check_url(url)
    if bad:
        return jsonify({"error": bad}), 400
    if media_type not in ("mp4", "mp3") or quality not in ALLOWED_QUALITIES:
        return jsonify({"error": "Invalid options."}), 400
    job_id = reserve_job(ip)
    if not job_id:
        return jsonify({"error": "The server is busy right now. Please try again in a minute."}), 503
    def hook(d):
        check_cancel(job_id)
        check_limits(d)
    try:
        opts = base_opts( **format_opts(media_type, quality),
                    outtmpl=os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s"), progress_hooks=[hook])
        apply_media_opts(opts, media_type)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(resolve_share_link(url), download=True)
        title = safe_name(info.get("title"))
        files = [f for f in glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}.*"))
                 if os.path.splitext(f)[1].lower() in ALLOWED_EXTS]
        if not files:
            raise Exception("unsupported url")
        path = files[0]
        ext = os.path.splitext(path)[1]
        resp = send_file(path, as_attachment=True, download_name=f"{title}{ext}")
        def cleanup():
            time.sleep(30)
            remove_job_files(job_id)
        threading.Thread(target=cleanup, daemon=True).start()
        return resp
    except Exception as ex:
        remove_job_files(job_id)
        return jsonify({"error": friendly_error_message(ex)}), 400
    finally:
        with jobs_lock:
            jobs.pop(job_id, None)

@app.before_request
def make_nonce():
    g.csp_nonce = secrets.token_urlsafe(16)

@app.context_processor
def nonce_for_templates():
    return {"csp_nonce": g.get("csp_nonce", ""), "peer_api": PEER_API, "local_sites": LOCAL_SITES, "site_url": SITE_URL, "guide_cards": GUIDE_CARDS, "ad_units": AD_SIZES if show_ads() else None, "ad_partner": AD_PARTNER}

@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    if request.endpoint != "ad_frame":  # that page says who may frame it in its own policy
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    resp.headers.setdefault("Content-Security-Policy",
        "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
        f"script-src 'nonce-{g.get('csp_nonce', '')}'; connect-src 'self' {PEER_API}; frame-ancestors 'none'; "
        f"frame-src 'self' {AD_PARTNER}; "
        "base-uri 'none'; form-action 'self'")
    if request.is_secure:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp

# ---- favicon (removes the /favicon.ico 404) ----
FAVICON_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#7c5cff"/>'
               '<path d="M32 14v24m-12-10l12 12 12-12M18 50h28" stroke="white" stroke-width="8" fill="none" '
               'stroke-linecap="round" stroke-linejoin="round"/></svg>')

@app.route("/favicon.ico")
def favicon():
    return FAVICON_SVG, 200, {"Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=86400"}

# ---- startup check: shows in the host's logs whether the background photos were really deployed ----
def startup_check():
    static_dir = os.path.join(app.root_path, "static")
    names = ["cat1.jpg", "cat2.jpg", "cat3.jpg", "cat4.jpg"]
    report = ", ".join(f"{n}: {'OK' if os.path.isfile(os.path.join(static_dir, n)) else 'MISSING'}" for n in names)
    print(f"[startup] static folder ({static_dir}) -> {report}", flush=True)
    try:
        print("[startup] files in static/:", sorted(os.listdir(static_dir)), flush=True)
    except OSError as e:
        print("[startup] static/ folder not found:", e, flush=True)
startup_check()

def open_browser():
    webbrowser.open("http://127.0.0.1:5000")

if __name__ == "__main__":
    # never debug=True: its error page lets anyone who can reach it run code on this computer
    threading.Timer(1.0, open_browser).start()
    app.run(host="127.0.0.1", port=5000, threaded=True)
