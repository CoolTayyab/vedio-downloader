import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import VisitorIP


class VisitorIPTest(unittest.TestCase):
    def seen(self, **headers):
        env = {"REMOTE_ADDR": "5.5.5.5", **headers}
        VisitorIP(lambda e, s: None, "right")(env, None)
        self.assertNotIn("HTTP_X_PROXY_KEY", env)
        return env["REMOTE_ADDR"]

    def test_only_our_key_can_set_the_ip(self):
        self.assertEqual(self.seen(HTTP_X_PROXY_KEY="right", HTTP_X_VISITOR_IP="9.9.9.9"), "9.9.9.9")
        self.assertEqual(self.seen(HTTP_X_PROXY_KEY="wrong", HTTP_X_VISITOR_IP="9.9.9.9"), "5.5.5.5")
        self.assertEqual(self.seen(HTTP_X_VISITOR_IP="9.9.9.9"), "5.5.5.5")
        self.assertEqual(self.seen(HTTP_X_PROXY_KEY="right", HTTP_X_VISITOR_IP="junk"), "5.5.5.5")


if __name__ == "__main__":
    unittest.main()
