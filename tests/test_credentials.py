import unittest

import osc.conf
from osc.credentials import ObfuscatedConfigFileCredentialsManager


class TestObfuscatedConfigFileCredentialsManager(unittest.TestCase):
    def test_decode_password(self):
        # obfuscated "opensuse"
        password_str = "QlpoOTFBWSZTWeTSblkAAAGBgAIBygAgADDACGNEHxaYXckU4UJDk0m5ZA=="
        password = osc.conf.Password(password_str)
        decoded = ObfuscatedConfigFileCredentialsManager.decode_password(password)
        self.assertEqual(decoded, "opensuse")

    def test_get_password_returns_none_when_missing(self):
        from osc.OscConfigParser import OscConfigParser

        cp = OscConfigParser()
        cp.add_section("https://api.opensuse.org")
        cp.set("https://api.opensuse.org", "user", "testuser")
        mgr = ObfuscatedConfigFileCredentialsManager(cp, None)
        self.assertIsNone(mgr.get_password("https://api.opensuse.org", "testuser"))

    def test_password_none_bool_and_len(self):
        pw = osc.conf.Password(None)
        self.assertFalse(bool(pw))
        self.assertEqual(len(pw), 0)


if __name__ == "__main__":
    unittest.main()
