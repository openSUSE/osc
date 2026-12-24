import unittest

import osc.conf
from osc.credentials import ObfuscatedConfigFileCredentialsManager
from osc.OscConfigParser import OscConfigParser


class TestObfuscatedConfigFileCredentialsManager(unittest.TestCase):
    def test_decode_password(self):
        # obfuscated "opensuse"
        password_str = "QlpoOTFBWSZTWeTSblkAAAGBgAIBygAgADDACGNEHxaYXckU4UJDk0m5ZA=="
        password = osc.conf.Password(password_str)
        decoded = ObfuscatedConfigFileCredentialsManager.decode_password(password)
        self.assertEqual(decoded, "opensuse")

    def test_get_password_not_configured(self):
        # username present, but neither 'pass' nor 'passx' in the config
        cp = OscConfigParser()
        cp.read_string("""
[https://api.opensuse.org]
user = user
credentials_mgr_class = osc.credentials.ObfuscatedConfigFileCredentialsManager
""")
        mgr = ObfuscatedConfigFileCredentialsManager(cp, None)
        password = mgr.get_password("https://api.opensuse.org", "user")
        self.assertIsNone(password)


if __name__ == "__main__":
    unittest.main()
