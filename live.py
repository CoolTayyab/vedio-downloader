"""Put the downloader online from this computer: python live.py  (Ctrl+C stops it).

Starts the app on 127.0.0.1 only, opens a free Cloudflare quick tunnel to it, then points the
permanent address (https://tayyabdownloader.pages.dev) at that tunnel. The tunnel's own address
changes on every start; the permanent one does not.
"""
import atexit, os, re, secrets, socket, subprocess, sys, threading, time
from waitress import serve

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if sys.stdout is None:  # started in the background with pythonw: write to a file instead of a window
    sys.stdout = sys.stderr = open("live.log", "w", encoding="utf-8", buffering=1)
os.environ.pop("TRUST_PROXY", None)  # waitress reads the real visitor IP itself (below)
os.environ.setdefault("ALLOWED_ORIGINS", "https://tayyabsdownloader.pythonanywhere.com")  # our second address
if os.path.exists("contact-email.txt"):  # private: this file is in .gitignore
    with open("contact-email.txt", encoding="utf-8") as f:
        os.environ.setdefault("CONTACT_EMAIL", f.read().strip())
import app

PORT = 5000
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROJECT = "tayyabdownloader"
CLOUDFLARED = os.path.join(ROOT, "tools", "cloudflared", "cloudflared.exe")
WRANGLER = os.path.join(ROOT, "tools", "wrangler", "node_modules", "wrangler", "bin", "wrangler.js")
LOGIN_DIR = os.path.join(ROOT, "tools", "wrangler-login")  # Cloudflare login: private, never commit or share
SITE_DIR = os.path.join(ROOT, "tools", "site")
PROXY_KEY = secrets.token_urlsafe(32)  # new on every start; proves a request came through our Pages address


def write_worker(origin, key):
    os.makedirs(SITE_DIR, exist_ok=True)
    with open(os.path.join(ROOT, "worker.js"), encoding="utf-8") as f:
        code = f.read().replace("__ORIGIN__", origin).replace("__KEY__", key)
    with open(os.path.join(SITE_DIR, "_worker.js"), "w", encoding="utf-8") as f:
        f.write(code)


def publish(origin):
    write_worker(origin, PROXY_KEY)
    for _ in range(5):
        r = subprocess.run(["node", WRANGLER, "pages", "deploy", SITE_DIR, "--project-name", PROJECT, "--branch", "main",
                            "--commit-dirty=true"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, env={**os.environ, "WRANGLER_SEND_METRICS": "false",
                                "XDG_CONFIG_HOME": LOGIN_DIR})
        if r.returncode == 0:
            print(f"\nLIVE: https://{PROJECT}.pages.dev\n", flush=True)
            return
        print("Could not update the permanent address:", (r.stderr or r.stdout).strip()[-400:], flush=True)
        time.sleep(30)


def tunnel():
    while True:
        p = subprocess.Popen([CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PORT}"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             creationflags=NO_WINDOW)
        atexit.register(p.kill)
        for line in p.stdout:
            m = re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", line)
            if m:
                with open("live-url.txt", "w") as f:
                    f.write(m[0])
                print("Tunnel:", m[0], flush=True)
                threading.Thread(target=publish, args=(m[0],), daemon=True).start()
            elif " ERR " in line or "failed" in line:
                print(line.strip(), flush=True)
        print("Tunnel stopped. Starting it again in 60 seconds.", flush=True)
        time.sleep(60)


if __name__ == "__main__":
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"The site is already running on this computer (port {PORT}).")
    threading.Thread(target=tunnel, daemon=True).start()
    # Only the tunnel on this computer may say who the visitor is, so rate limits cannot be spoofed.
    serve(app.VisitorIP(app.app, PROXY_KEY), host="127.0.0.1", port=PORT, threads=16, trusted_proxy="127.0.0.1",
          trusted_proxy_count=1, trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"},
          clear_untrusted_proxy_headers=True)
