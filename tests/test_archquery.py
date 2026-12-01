import unittest

from osc.util.archquery import ArchQuery


class TestArchQuery(unittest.TestCase):
    def test_rpmvercmp_prerelease(self):
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0rc1", b"1.0"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0", b"1.0rc1"), 1)
        self.assertEqual(ArchQuery.rpmvercmp(b"2.1.0beta2", b"2.1.0"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"5.0alpha", b"5.0"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0pre1", b"1.0"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0.1", b"1.0.1a"), 1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0.1a", b"1.0.1"), -1)

    def test_rpmvercmp_separators_and_trailing(self):
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0", b"1.0+"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0+", b"1.0"), 1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0", b"1.0."), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0+", b"1.0."), 0)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.a", b"1a"), 1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1a", b"1.a"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0.1", b"1.0"), 1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0", b"1.0"), 0)
        self.assertEqual(ArchQuery.rpmvercmp(None, b"1.0"), -1)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0", None), 1)
        self.assertEqual(ArchQuery.rpmvercmp(None, None), 0)
        self.assertEqual(ArchQuery.rpmvercmp(b"01", b"1"), 0)
        self.assertEqual(ArchQuery.rpmvercmp(b"1.0", b"1.a"), 1)


if __name__ == "__main__":
    unittest.main()
