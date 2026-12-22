"""Put the downloader online from this computer: python live.py  (Ctrl+C stops it).

Starts the app on 127.0.0.1 only and opens a free Cloudflare quick tunnel to it.
The public link is printed below and saved in live-url.txt; it changes on every start.
"""
import os, re, subprocess, threading
from waitress import serve

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
os.environ.pop("TRUST_PROXY", None)  # waitress reads the real visitor IP itself (below)
import app

PORT = 5000
CLOUDFLARED = os.path.join(ROOT, "tools", "cloudflared", "cloudflared.exe")


def tunnel():
    p = subprocess.Popen([CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PORT}"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        m = re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", line)
        if m:
            with open("live-url.txt", "w") as f:
                f.write(m[0])
            print("\nLIVE:", m[0], "\n", flush=True)
        elif " ERR " in line:
            print(line.strip(), flush=True)
    print("Tunnel stopped. Press Ctrl+C and run live.py again.", flush=True)


if __name__ == "__main__":
    threading.Thread(target=tunnel, daemon=True).start()
    # Only the tunnel on this computer may say who the visitor is, so rate limits cannot be spoofed.
    serve(app.app, host="127.0.0.1", port=PORT, threads=16, trusted_proxy="127.0.0.1", trusted_proxy_count=1,
          trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"}, clear_untrusted_proxy_headers=True)
