import unittest
from unittest.mock import patch

from elesync import desktop_connect as dc

HOST = "device.example.ts.net"
TARGET = "http://127.0.0.1:18081"
INFO = {"BackendState": "Running", "Self": {"Online": True, "DNSName": HOST + "."}}


class TestDesktopFunnel(unittest.TestCase):
    def test_existing_routes(self):
        with patch.object(dc, "_tailscale", side_effect=[INFO, {"Web": {"other": {}}}]):
            with self.assertRaisesRegex(ValueError, "Existing"):
                dc._funnel_host()

    def test_offline(self):
        with patch.object(dc, "_tailscale", return_value={}):
            with self.assertRaisesRegex(ValueError, "Sign in"):
                dc._funnel_host()

    def test_missing(self):
        with patch.object(dc.subprocess, "check_output", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError, "installed"):
                dc._funnel_host()

    def test_funnel(self):
        endpoint = HOST + ":443"
        config = {
            "Web": {endpoint: {"Handlers": {"/": {"Proxy": TARGET}}}},
            "AllowFunnel": {endpoint: True},
        }
        for route in [config, {"Foreground": {"123": config}}]:
            with (
                patch.object(dc, "_tailscale", side_effect=[INFO, {}, route]),
                patch.object(dc, "_Funnel") as launch,
            ):
                launch.return_value.alive.return_value = True
                runtime = dc.DesktopConnector()
                runtime._publish(HOST, TARGET)
                launch.assert_called_once_with(TARGET)
                with patch.object(dc, "_tailscale", return_value={}) as check:
                    runtime.stop(verify=True)
                    check.assert_called_once_with("serve", "status")
                launch.return_value.close.assert_called_once()
                self.assertFalse(runtime.status()["funnel"])

        with patch.object(dc, "_tailscale", side_effect=ValueError("offline")):
            runtime = dc.DesktopConnector()
            runtime.funnel = launch.return_value
            runtime.host = HOST
            with self.assertRaisesRegex(ValueError, "Could not confirm Funnel closed"):
                runtime.stop(verify=True)
            self.assertFalse(runtime.status()["active"])

    def test_exit(self):
        with (
            patch.object(dc, "_tailscale", side_effect=[INFO, {}]),
            patch.object(dc, "_Funnel") as launch,
        ):
            launch.return_value.alive.return_value = False
            runtime = dc.DesktopConnector()
            with self.assertRaisesRegex(ValueError, "permissions"):
                runtime._publish(HOST, TARGET)
            self.assertFalse(runtime.status()["active"])
