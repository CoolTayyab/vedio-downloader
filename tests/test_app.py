import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as a


def resolves_to(ip):
    return mock.patch.object(a.socket, "getaddrinfo", return_value=[(2, 1, 6, "", (ip, 443))])


class Security(unittest.TestCase):
    def setUp(self):
        a.jobs.clear(); a.hits.clear()
        self.c = a.app.test_client()

    def test_blocks_unsafe_links(self):
        for ip in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1"):
            with resolves_to(ip):
                self.assertIsNotNone(a.check_url("https://evil.example/v"))
        with resolves_to("8.8.8.8"):
            self.assertIsNone(a.check_url("https://www.youtube.com/watch?v=x"))
            for u in ("file:///etc/passwd", "https://u:p@site.com/", "https://site.com:22/", "https://site.com:99999/",
                      "https://www.youtube.com/playlist?list=WL", "https://www.youtube.com/feed/history", ""):
                self.assertIsNotNone(a.check_url(u), u)

    def test_job_limits(self):
        with mock.patch.object(a, "low_disk", return_value=False):
            self.assertTrue(a.reserve_job("1.1.1.1") and a.reserve_job("1.1.1.1"))
            self.assertIsNone(a.reserve_job("1.1.1.1"))
            self.assertTrue(a.reserve_job("2.2.2.2"))
            self.assertIsNone(a.reserve_job("3.3.3.3"))

    def test_direct_download_refuses_when_full_every_time(self):
        with mock.patch.object(a, "reserve_job", return_value=None), resolves_to("8.8.8.8"):
            for _ in range(4):
                self.assertEqual(self.c.get("/download?url=https://youtu.be/x").status_code, 503)
        self.assertEqual(self.c.get("/download?url=x", headers={"Sec-Fetch-Dest": "image"}).status_code, 403)

    def test_size_guard_counts_real_bytes(self):
        with self.assertRaises(a.JobError):
            a.check_limits({"downloaded_bytes": a.MAX_FILE_BYTES + 1})

    def test_cookies_are_filtered(self):
        row = "{}\tTRUE\t/\tTRUE\t0\tn\tv"
        out = a.filter_cookies("\n".join(row.format(d) for d in (".youtube.com", "#HttpOnly_.google.com", ".facebook.com", "notyoutube.com")))
        self.assertIn(".youtube.com", out); self.assertIn("#HttpOnly_.google.com", out)
        self.assertNotIn("facebook", out); self.assertNotIn("notyoutube", out)

    def test_script_nonce_matches_header(self):
        r = self.c.get("/")
        csp = r.headers["Content-Security-Policy"]
        nonce = csp.split("'nonce-")[1].split("'")[0]
        self.assertIn(f'<script nonce="{nonce}">', r.text)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)

    def test_internal_errors_are_hidden(self):
        self.assertNotIn("secret", a.friendly_error_message(ValueError("secret path")))

    def test_link_is_read_once_for_preview_and_download(self):
        a.info_cache.clear()
        seen = []
        def fake(ydl, url, **kw):
            seen.append(url); a.time.sleep(0.2)
            return {"id": "x", "title": "t"}
        with mock.patch.object(a.yt_dlp.YoutubeDL, "extract_info", fake):
            ts = [a.threading.Thread(target=a.read_link, args=("https://v.example/1",)) for _ in range(3)]
            [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(seen), 1)

    def test_share_links_stay_on_their_site(self):
        def go(location, url="https://www.facebook.com/share/r/abc/"):
            err = a.urllib.error.HTTPError(url, 302, "", {"Location": location}, None)
            with mock.patch.object(a.urllib.request.OpenerDirector, "open", side_effect=err), resolves_to("8.8.8.8"):
                return a.resolve_share_link(url)
        self.assertEqual(go("https://www.facebook.com/reel/1/?rdid=x&share_url=y"), "https://www.facebook.com/reel/1/")
        for bad in ("http://127.0.0.1/", "https://evil.example/", "https://facebook.com.evil.example/", "file:///c:/x"):
            self.assertEqual(go(bad), "https://www.facebook.com/share/r/abc/")
        self.assertEqual(go("https://evil.example/", "https://youtu.be/x"), "https://youtu.be/x")


if __name__ == "__main__":
    unittest.main()
