import email.message
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from osc import obs_api, oscerr
from osc.core import Request, create_submit_request


class TestRequest(unittest.TestCase):
    def test_eq(self):
        req1 = Request()
        req1.reqid = 1
        req2 = Request()
        req2.reqid = 1
        self.assertEqual(req1, req2)

    def test_lt(self):
        req1 = Request()
        req1.reqid = 1
        req2 = Request()
        req2.reqid = 2
        self.assertTrue(req1 < req2)

    def test_gt(self):
        req1 = Request()
        req1.reqid = 2
        req2 = Request()
        req2.reqid = 1
        self.assertTrue(req1 > req2)

    def test_sort(self):
        req1 = Request()
        req1.reqid = 2
        req2 = Request()
        req2.reqid = 1
        requests = [req1, req2]
        requests.sort()
        self.assertEqual(requests[0].reqid, 1)
        self.assertEqual(requests[1].reqid, 2)


class TestCreateSubmitRequestMaintenance(unittest.TestCase):
    @staticmethod
    def _make_rejected_error():
        hdrs = email.message.Message()
        hdrs["X-Opensuse-Errorcode"] = "submit_request_rejected"
        return HTTPError("https://api.example.com/request?cmd=create", 400, "Bad Request", hdrs, None)

    @staticmethod
    def _make_search_result(maint_project="SUSE:Maintenance"):
        from osc.util.xml import xml_fromstring

        root = xml_fromstring(f'<collection><project name="{maint_project}"/></collection>')
        return {"project_id": root}

    def test_aborts_on_double_suffix_with_explicit_dst_package(self):
        pkg = obs_api.Package(name="python39.SUSE_SLE-15-SP3_Update", project="home:user:branches")
        with (
            patch("osc.obs_api.Request.cmd_create", side_effect=self._make_rejected_error()),
            patch("osc.core.show_files_meta", return_value=b"<directory/>"),
            patch("osc.obs_api.Package.from_api", return_value=pkg),
            patch("osc.core.create_maintenance_request") as mock_maint,
        ):
            with self.assertRaises(oscerr.APIError) as ctx:
                create_submit_request(
                    "https://api.example.com",
                    "home:user:branches",
                    "python39.SUSE_SLE-15-SP3_Update",
                    "SUSE:SLE-15-SP3:Update",
                    "python39",
                    orev="1",
                )
            self.assertIn("Add <releasename>python39</releasename>", str(ctx.exception))
            self.assertIn("python39.SUSE_SLE-15-SP3_Update.SUSE_SLE-15-SP3_Update", str(ctx.exception))
            mock_maint.assert_not_called()

    def test_aborts_on_double_suffix_without_dst_package(self):
        pkg = obs_api.Package(name="python39.SUSE_SLE-15-SP3_Update", project="home:user:branches")
        with (
            patch("osc.obs_api.Request.cmd_create", side_effect=self._make_rejected_error()),
            patch("osc.core.show_files_meta", return_value=b"<directory/>"),
            patch("osc.obs_api.Package.from_api", return_value=pkg),
            patch("osc.core.create_maintenance_request") as mock_maint,
        ):
            with self.assertRaises(oscerr.APIError) as ctx:
                create_submit_request(
                    "https://api.example.com",
                    "home:user:branches",
                    "python39.SUSE_SLE-15-SP3_Update",
                    "SUSE:SLE-15-SP3:Update",
                    None,
                    orev="1",
                )
            self.assertIn("double-suffixed", str(ctx.exception))
            self.assertIn("Add <releasename>python39</releasename>", str(ctx.exception))
            mock_maint.assert_not_called()

    def test_allows_maintenance_incident_when_releasename_matches(self):
        pkg = obs_api.Package(
            name="python39.SUSE_SLE-15-SP3_Update",
            project="home:user:branches",
            releasename="python39",
        )
        maint_req = MagicMock(reqid="424242")
        with (
            patch("osc.obs_api.Request.cmd_create", side_effect=self._make_rejected_error()),
            patch("osc.core.show_files_meta", return_value=b"<directory/>"),
            patch("osc.obs_api.Package.from_api", return_value=pkg),
            patch("osc.core.search", return_value=self._make_search_result()),
            patch("osc.core.create_maintenance_request", return_value=maint_req) as mock_maint,
        ):
            reqid = create_submit_request(
                "https://api.example.com",
                "home:user:branches",
                "python39.SUSE_SLE-15-SP3_Update",
                "SUSE:SLE-15-SP3:Update",
                "python39",
                orev="1",
            )
            self.assertEqual(reqid, "424242")
            mock_maint.assert_called_once()

    def test_allows_maintenance_incident_when_link_matches(self):
        maint_req = MagicMock(reqid="424243")
        with (
            patch("osc.obs_api.Request.cmd_create", side_effect=self._make_rejected_error()),
            patch(
                "osc.core.show_files_meta",
                return_value=b'<directory><linkinfo project="SUSE:SLE-15-SP3:Update" package="python39"/></directory>',
            ),
            patch("osc.core.search", return_value=self._make_search_result()),
            patch("osc.core.create_maintenance_request", return_value=maint_req) as mock_maint,
        ):
            reqid = create_submit_request(
                "https://api.example.com",
                "home:user:branches",
                "python39.SUSE_SLE-15-SP3_Update",
                "SUSE:SLE-15-SP3:Update",
                "python39",
                orev="1",
            )
            self.assertEqual(reqid, "424243")
            mock_maint.assert_called_once()


if __name__ == "__main__":
    unittest.main()
