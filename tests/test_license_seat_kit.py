import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import license_seat_kit as k

ROOT = Path(__file__).resolve().parents[1]


class LicenseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "licenses.json"
        self.store = k.Store(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def issue(self, **kw):
        defaults = dict(product="Widget Pro", order="ord_1",
                        email="buyer@example.com", seats=2)
        defaults.update(kw)
        return k.issue(self.store, **defaults)

    def test_key_format_and_checksum(self):
        key = k.generate_key("WID")
        self.assertTrue(key.startswith("WID-"))
        self.assertTrue(k.key_well_formed(key))
        tampered = key[:-1] + ("A" if key[-1] != "A" else "B")
        self.assertFalse(k.key_well_formed(tampered))
        self.assertFalse(k.key_well_formed("not-a-key"))

    def test_only_hash_is_stored(self):
        key = self.issue()
        raw = self.db.read_text()
        self.assertNotIn(key, raw)
        self.assertNotIn(key.split("-")[1], raw)

    def test_seat_limit_and_idempotent_activation(self):
        key = self.issue()
        self.assertTrue(k.activate(self.store, key, "laptop")[0])
        self.assertTrue(k.activate(self.store, key, "laptop")[0])  # same device, no extra seat
        self.assertTrue(k.activate(self.store, key, "desktop")[0])
        ok, msg = k.activate(self.store, key, "phone")
        self.assertFalse(ok)
        self.assertIn("seat limit", msg)

    def test_deactivate_frees_seat(self):
        key = self.issue(seats=1)
        k.activate(self.store, key, "laptop")
        self.assertFalse(k.activate(self.store, key, "desktop")[0])
        self.assertTrue(k.deactivate(self.store, key, "laptop")[0])
        self.assertTrue(k.activate(self.store, key, "desktop")[0])
        self.assertFalse(k.deactivate(self.store, key, "laptop")[0])

    def test_verify_device_binding(self):
        key = self.issue()
        k.activate(self.store, key, "laptop")
        self.assertTrue(k.verify(self.store, key, "laptop")[0])
        self.assertFalse(k.verify(self.store, key, "other")[0])
        self.assertTrue(k.verify(self.store, key)[0])

    def test_revoke_order_blocks_everything(self):
        key = self.issue()
        other = self.issue(order="ord_2")
        self.assertEqual(k.revoke_order(self.store, "ord_1"), 1)
        self.assertFalse(k.verify(self.store, key)[0])
        self.assertFalse(k.activate(self.store, key, "laptop")[0])
        self.assertTrue(k.verify(self.store, other)[0])
        self.assertEqual(k.revoke_order(self.store, "ord_1"), 0)  # already revoked

    def test_expired_license(self):
        key = self.issue(expires_days=-1)
        ok, msg = k.verify(self.store, key)
        self.assertFalse(ok)
        self.assertIn("expired", msg)

    def test_unknown_and_malformed_keys(self):
        self.assertFalse(k.verify(self.store, k.generate_key())[0])
        self.assertFalse(k.verify(self.store, "garbage")[0])

    def test_download_token_uses_and_expiry(self):
        token = k.issue_token(self.store, "ord_1", "Widget Pro", max_uses=2)
        self.assertTrue(k.redeem_token(self.store, token)[0])
        self.assertTrue(k.redeem_token(self.store, token)[0])
        ok, msg = k.redeem_token(self.store, token)
        self.assertFalse(ok)
        self.assertIn("exhausted", msg)
        stale = k.issue_token(self.store, "ord_1", "Widget Pro", ttl_hours=-1)
        self.assertIn("expired", k.redeem_token(self.store, stale)[1])
        self.assertNotIn(token, self.db.read_text())

    def test_state_survives_reload(self):
        key = self.issue()
        k.activate(self.store, key, "laptop")
        reloaded = k.Store(self.db)
        self.assertTrue(k.verify(reloaded, key, "laptop")[0])

    def test_cli_round_trip(self):
        script = str(ROOT / "license_seat_kit.py")
        base = [sys.executable, script, "--db", str(self.db)]
        out = subprocess.run(base + ["issue", "--product", "Widget", "--order", "o1",
                                     "--email", "b@example.com", "--seats", "1"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0)
        key = out.stdout.strip()
        self.assertTrue(k.key_well_formed(key))
        act = subprocess.run(base + ["activate", key, "--device", "laptop"],
                             capture_output=True, text=True)
        self.assertEqual(act.returncode, 0)
        over = subprocess.run(base + ["activate", key, "--device", "phone"],
                              capture_output=True, text=True)
        self.assertEqual(over.returncode, 1)
        listing = subprocess.run(base + ["list"], capture_output=True, text=True)
        self.assertIn("Widget", listing.stdout)
        self.assertNotIn(key, listing.stdout)


if __name__ == "__main__":
    unittest.main()
