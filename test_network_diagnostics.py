"""Automated tests for network_diagnostics.py.

Run with:  python -m unittest test_network_diagnostics.py -v

The tests use controlled and mocked data, so they never send real
network traffic and give the same result on every machine.
"""

import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import network_diagnostics as nd


class TestClassifyResult(unittest.TestCase):
    """PASS / WARNING / FAIL classification rules."""

    def test_successful_connectivity_is_pass(self):
        status, _, _ = nd.classify_result(True, 12.0, True, 100.0)
        self.assertEqual(status, "PASS")

    def test_failed_ping_is_fail(self):
        status, findings, recommendations = nd.classify_result(
            False, None, True, 100.0
        )
        self.assertEqual(status, "FAIL")
        # The advice must mention that ICMP may simply be blocked.
        self.assertIn("ICMP", " ".join(recommendations))

    def test_high_latency_is_warning(self):
        status, _, _ = nd.classify_result(True, 250.0, True, 100.0)
        self.assertEqual(status, "WARNING")

    def test_latency_at_threshold_is_pass(self):
        status, _, _ = nd.classify_result(True, 100.0, True, 100.0)
        self.assertEqual(status, "PASS")

    def test_dns_failure_is_fail(self):
        status, findings, _ = nd.classify_result(True, 20.0, False, 100.0)
        self.assertEqual(status, "FAIL")
        self.assertIn("DNS", " ".join(findings))


class TestParsePingLatency(unittest.TestCase):
    """Reading latency values out of Windows and Linux ping output."""

    def test_windows_output(self):
        output = "Reply from 192.168.1.1: bytes=32 time=12ms TTL=64"
        self.assertEqual(nd.parse_ping_latency(output), 12.0)

    def test_windows_less_than_one_ms(self):
        output = "Reply from 192.168.1.1: bytes=32 time<1ms TTL=64"
        self.assertEqual(nd.parse_ping_latency(output), 1.0)

    def test_linux_output(self):
        output = "64 bytes from 192.168.1.1: icmp_seq=1 ttl=64 time=12.3 ms"
        self.assertEqual(nd.parse_ping_latency(output), 12.3)

    def test_no_reply_has_no_latency(self):
        output = "Request timed out."
        self.assertIsNone(nd.parse_ping_latency(output))


class TestPingHost(unittest.TestCase):
    """Ping behavior, with the ping command mocked out."""

    def test_successful_ping(self):
        fake_result = unittest.mock.Mock(
            returncode=0,
            stdout="Reply from 192.168.1.1: bytes=32 time=5ms TTL=64",
            stderr="",
        )
        with patch.object(nd.subprocess, "run", return_value=fake_result):
            success, latency = nd.ping_host("192.168.1.1")
        self.assertTrue(success)
        self.assertEqual(latency, 5.0)

    def test_failed_ping(self):
        fake_result = unittest.mock.Mock(
            returncode=1, stdout="Request timed out.", stderr=""
        )
        with patch.object(nd.subprocess, "run", return_value=fake_result):
            success, latency = nd.ping_host("192.168.1.99")
        self.assertFalse(success)
        self.assertIsNone(latency)

    def test_ping_command_timeout_units_per_operating_system(self):
        # Windows and macOS expect the timeout in milliseconds;
        # Linux expects seconds.
        self.assertEqual(
            nd.build_ping_command("192.168.1.1", 2, "Windows"),
            ["ping", "-n", "1", "-w", "2000", "192.168.1.1"],
        )
        self.assertEqual(
            nd.build_ping_command("192.168.1.1", 2, "Darwin"),
            ["ping", "-c", "1", "-W", "2000", "192.168.1.1"],
        )
        self.assertEqual(
            nd.build_ping_command("192.168.1.1", 2, "Linux"),
            ["ping", "-c", "1", "-W", "2", "192.168.1.1"],
        )

    def test_invalid_host_is_rejected(self):
        with self.assertRaises(ValueError):
            nd.ping_host("192.168.1.1; rm -rf /")
        with self.assertRaises(ValueError):
            nd.ping_host("")
        with self.assertRaises(ValueError):
            nd.ping_host("bad host name")


class TestResolveDns(unittest.TestCase):
    """DNS checks, with the resolver mocked out."""

    def test_successful_dns_resolution(self):
        with patch.object(
            nd.socket, "gethostbyname", return_value="93.184.216.34"
        ):
            success, ip_address = nd.resolve_dns("example.com")
        self.assertTrue(success)
        self.assertEqual(ip_address, "93.184.216.34")

    def test_dns_resolution_failure(self):
        with patch.object(
            nd.socket,
            "gethostbyname",
            side_effect=socket.gaierror("Name or service not known"),
        ):
            success, ip_address = nd.resolve_dns("does-not-exist.example")
        self.assertFalse(success)
        self.assertIsNone(ip_address)


class TestLoadInventory(unittest.TestCase):
    """Inventory loading and invalid-input handling."""

    def write_inventory(self, data):
        temporary_file = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        if isinstance(data, str):
            temporary_file.write(data)
        else:
            json.dump(data, temporary_file)
        temporary_file.close()
        self.addCleanup(Path(temporary_file.name).unlink, missing_ok=True)
        return temporary_file.name

    def test_valid_inventory_loads(self):
        path = self.write_inventory(
            {
                "latency_threshold_ms": 80,
                "devices": [{"name": "Router", "host": "192.168.1.1"}],
            }
        )
        inventory = nd.load_inventory(path)
        self.assertEqual(inventory["latency_threshold_ms"], 80.0)
        self.assertEqual(len(inventory["devices"]), 1)

    def test_missing_file_is_rejected(self):
        with self.assertRaises(ValueError):
            nd.load_inventory("no_such_file.json")

    def test_invalid_json_is_rejected(self):
        path = self.write_inventory("{not valid json")
        with self.assertRaises(ValueError):
            nd.load_inventory(path)

    def test_device_without_host_is_rejected(self):
        path = self.write_inventory({"devices": [{"name": "Router"}]})
        with self.assertRaises(ValueError):
            nd.load_inventory(path)

    def test_invalid_demo_latency_is_rejected(self):
        path = self.write_inventory(
            {
                "devices": [
                    {
                        "name": "Router",
                        "host": "192.168.1.1",
                        "demo": {"ping_success": True, "latency_ms": "fast"},
                    }
                ]
            }
        )
        with self.assertRaises(ValueError):
            nd.load_inventory(path)

    def test_empty_device_list_is_rejected(self):
        path = self.write_inventory({"devices": []})
        with self.assertRaises(ValueError):
            nd.load_inventory(path)


class TestDemoModeAndReport(unittest.TestCase):
    """End-to-end demonstration mode using fictional data."""

    def test_demo_results_and_summary(self):
        inventory = nd.load_inventory("sample_network.json")
        results = [
            nd.check_device_demo(device, inventory["latency_threshold_ms"])
            for device in inventory["devices"]
        ]
        statuses = [result["status"] for result in results]
        self.assertEqual(statuses.count("PASS"), 2)
        self.assertEqual(statuses.count("WARNING"), 1)
        self.assertEqual(statuses.count("FAIL"), 2)
        self.assertEqual(nd.overall_health(results), "FAIL")

        report = nd.format_report(
            results, "demo", inventory["latency_threshold_ms"]
        )
        self.assertIn("DEMONSTRATION", report)
        self.assertIn("Overall network health: FAIL", report)
        self.assertIn("ICMP traffic may be blocked", report)


if __name__ == "__main__":
    unittest.main()
