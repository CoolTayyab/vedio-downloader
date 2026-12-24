import json, os, re, sys, unittest
import xml.etree.ElementTree as ET
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as a


class Seo(unittest.TestCase):
    def setUp(self):
        self.c = a.app.test_client()

    def test_robots_points_to_sitemap(self):
        r = self.c.get("/robots.txt")
        self.assertEqual(r.mimetype, "text/plain")
        self.assertIn(f"Sitemap: {a.SITE_URL}/sitemap.xml", r.text)
        self.assertNotIn("Disallow: /\n", r.text)

    def test_every_sitemap_page_has_its_own_tags(self):
        locs = [e.text for e in ET.fromstring(self.c.get("/sitemap.xml").text).iter() if e.tag.endswith("loc")]
        self.assertEqual(len(locs), len(a.PAGES) + 1)
        titles, descriptions = set(), set()
        for loc in locs:
            r = self.c.get(loc[len(a.SITE_URL):])
            self.assertEqual(r.status_code, 200, loc)
            self.assertEqual(re.findall(r'rel="canonical" href="([^"]+)"', r.text), [loc])
            titles.add(re.search(r"<title>(.*?)</title>", r.text)[1])
            descriptions.add(re.search(r'<meta name="description" content="([^"]+)"', r.text)[1])
        self.assertEqual((len(titles), len(descriptions)), (len(locs), len(locs)))

    def test_internal_links_work_and_every_guide_is_listed(self):
        hub = self.c.get("/guides").text
        for slug in a.GUIDES:
            self.assertIn(f'href="/{slug}"', hub)
        for page in ("", *a.PAGES):
            text = self.c.get("/" + page).text
            self.assertNotIn("{email}", text)
            for link in set(re.findall(r'href="(/[^"#]*)"', text)):
                self.assertEqual(self.c.get(link).status_code, 200, f"{link} on /{page}")

    def test_structured_data_is_valid_json(self):
        block = re.search(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', self.c.get("/").text, re.S)[1]
        self.assertEqual(json.loads(block)["url"], a.SITE_URL + "/")

    def test_ad_runs_on_the_partner_address_and_only_in_a_frame(self):
        home = self.c.get("/", base_url=a.SITE_URL)
        self.assertIn('id="ad"', home.text)
        self.assertNotIn(a.AD_HOST, home.text)  # ad code never runs in our own page
        self.assertNotEqual(a.AD_PARTNER, a.SITE_URL)
        self.assertIn(f"frame-src 'self' {a.AD_PARTNER}", home.headers["Content-Security-Policy"])
        self.assertEqual(home.headers["X-Frame-Options"], "DENY")
        self.assertNotIn('id="ad"', self.c.get("/", base_url="https://tayyabdownloader.pages.dev").text)
        with mock.patch.object(a, "PARTNER_ADS_ENABLED", False):
            self.assertEqual(self.c.get("/ad-frame/mobile", headers={"Sec-Fetch-Dest": "iframe"}).status_code, 404)
        switch = mock.patch.object(a, "PARTNER_ADS_ENABLED", True)
        switch.start(); self.addCleanup(switch.stop)
        frame = self.c.get("/ad-frame/mobile", headers={"Sec-Fetch-Dest": "iframe"})
        self.assertIn(a.AD_FRAME_UNITS["mobile"][0], frame.text)
        self.assertEqual(frame.headers["Content-Security-Policy"], f"frame-ancestors {a.AD_PARTNER}")
        self.assertNotIn("X-Frame-Options", frame.headers)
        self.assertEqual(self.c.get("/ad-frame/mobile", headers={"Sec-Fetch-Dest": "document"}).status_code, 404)
        self.assertEqual(self.c.get("/ad-frame/other", headers={"Sec-Fetch-Dest": "iframe"}).status_code, 404)

    def test_unknown_page_is_still_404(self):
        self.assertEqual(self.c.get("/nope").status_code, 404)


if __name__ == "__main__":
    unittest.main()
