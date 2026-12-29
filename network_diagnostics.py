"""Network Outage Diagnosis Tool for Small Businesses.

A beginner-friendly Python program that runs basic network health checks:
ICMP ping connectivity, latency measurement, and DNS resolution.

It has two modes:
    --demo  Uses fictional data from a JSON file. No network traffic is sent.
    --live  Pings and resolves the devices in a JSON inventory. Only use
            this mode on devices and networks you are authorized to test.

Important: a failed ping does not prove a device is offline. Some devices
and firewalls block ICMP traffic. These checks help narrow down where to
look first; they do not identify the definitive root cause of an outage.
"""

import argparse
import json
import platform
import re
import socket
import subprocess
import sys
from pathlib import Path

# A host may be an IP address or a hostname. This simple pattern rejects
# spaces and shell characters before the value is used in a ping command.
HOST_PATTERN = re.compile(r"^[A-Za-z0-9.-]+$")

DEFAULT_LATENCY_THRESHOLD_MS = 100.0


def validate_host(host):
    """Return the host if it looks safe and valid, otherwise raise ValueError."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("Host must be a non-empty string.")
    host = host.strip()
    if ".." in host or host.startswith((".", "-")) or host.endswith((".", "-")):
        raise ValueError(f"Invalid host: {host!r}")
    if not HOST_PATTERN.match(host):
        raise ValueError(f"Invalid host: {host!r}")
    return host


def validate_demo_data(device):
    """Check the optional fictional "demo" results for one device.

    Without this, a typo such as "latency_ms": "fast" would crash the
    program later instead of producing a clear error message.
    """
    demo = device.get("demo")
    if demo is None:
        return
    if not isinstance(demo, dict):
        raise ValueError(f'Demo data for {device["name"]} must be an object.')
    for field in ("ping_success", "dns_success"):
        if field in demo and demo[field] is not None and not isinstance(
            demo[field], bool
        ):
            raise ValueError(
                f'Demo "{field}" for {device["name"]} must be true or false.'
            )
    latency = demo.get("latency_ms")
    if latency is not None and (
        isinstance(latency, bool)
        or not isinstance(latency, (int, float))
        or latency < 0
    ):
        raise ValueError(
            f'Demo "latency_ms" for {device["name"]} must be a '
            "non-negative number."
        )


def load_inventory(inventory_path):
    """Load and validate the JSON inventory / demonstration data.

    The JSON file must contain a "devices" list. Each device needs a
    "name" and a "host". Demo devices also include fictional results.
    """
    path = Path(inventory_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"Inventory file not found: {path}") from None
    except json.JSONDecodeError as error:
        raise ValueError(f"Inventory file is not valid JSON: {error}") from None

    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        raise ValueError('Inventory must be a JSON object with a "devices" list.')
    if not data["devices"]:
        raise ValueError("Inventory must contain at least one device.")

    for device in data["devices"]:
        if not isinstance(device, dict):
            raise ValueError("Each device must be a JSON object.")
        if not device.get("name") or not device.get("host"):
            raise ValueError('Each device needs a "name" and a "host".')
        # Validate early so a typo fails with a clear message, not a crash.
        device["host"] = validate_host(device["host"])
        if device.get("dns_name"):
            device["dns_name"] = validate_host(device["dns_name"])
        validate_demo_data(device)

    threshold = data.get(
        "latency_threshold_ms", DEFAULT_LATENCY_THRESHOLD_MS
    )
    # bool is a subclass of int in Python, so exclude it explicitly.
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or threshold <= 0
    ):
        raise ValueError("latency_threshold_ms must be a positive number.")
    data["latency_threshold_ms"] = float(threshold)
    return data


def parse_ping_latency(ping_output):
    """Extract the round-trip time in milliseconds from ping output.

    Windows prints "time=12ms" or "time<1ms"; Linux/macOS print
    "time=12.3 ms". Return None if no time value is present.
    """
    match = re.search(r"time[=<]\s*([\d.]+)\s*ms", ping_output, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def build_ping_command(host, timeout_seconds=2, system_name=None):
    """Build the ping command for the current operating system.

    The timeout flag differs by system: Windows (-w) and macOS (-W)
    expect milliseconds, while Linux (-W) expects seconds.
    """
    system_name = (system_name or platform.system()).lower()
    if system_name == "windows":
        # -n = number of echo requests, -w = timeout in milliseconds.
        return ["ping", "-n", "1", "-w", str(timeout_seconds * 1000), host]
    if system_name == "darwin":  # macOS
        # -c = count, -W = timeout in milliseconds.
        return ["ping", "-c", "1", "-W", str(timeout_seconds * 1000), host]
    # Linux and similar: -c = count, -W = timeout in seconds.
    return ["ping", "-c", "1", "-W", str(timeout_seconds), host]


def ping_host(host, timeout_seconds=2):
    """Ping one host once. Return (success, latency_ms_or_None).

    Uses the operating system's ping command, so no extra packages are
    needed and the same code works on Windows, Linux, and macOS.
    """
    host = validate_host(host)
    command = build_ping_command(host, timeout_seconds)

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds + 3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        # Ping could not run at all, or it took too long.
        return False, None

    output = completed.stdout + completed.stderr
    latency_ms = parse_ping_latency(output)
    # A reply line with a time value is the clearest sign of success.
    success = completed.returncode == 0 and latency_ms is not None
    return success, latency_ms if success else None


def resolve_dns(dns_name):
    """Resolve a hostname with DNS. Return (success, ip_address_or_None)."""
    dns_name = validate_host(dns_name)
    try:
        ip_address = socket.gethostbyname(dns_name)
    except (socket.gaierror, UnicodeError, OSError):
        return False, None
    return True, ip_address


def classify_result(ping_success, latency_ms, dns_success, threshold_ms):
    """Classify one device as PASS, WARNING, or FAIL.

    Returns (status, findings, recommendations), where findings and
    recommendations are lists of short, plain-English strings.
    """
    findings = []
    recommendations = []

    if not ping_success:
        findings.append("No response to ICMP ping.")
        recommendations.append(
            "Check that the device is powered on and connected to the "
            "network (cable or Wi-Fi), then verify its IP address. "
            "Note: some devices block ICMP, so a failed ping alone "
            "does not prove the device is offline."
        )
    elif latency_ms is not None and latency_ms > threshold_ms:
        findings.append(
            f"Latency is {latency_ms:.1f} ms, above the "
            f"{threshold_ms:.0f} ms threshold."
        )
        recommendations.append(
            "Check for network congestion, weak Wi-Fi signal, or a busy "
            "device. Try again at a quieter time to see if latency improves."
        )

    if dns_success is False:
        findings.append("DNS resolution failed.")
        recommendations.append(
            "Check the DNS server settings on the device and confirm the "
            "hostname is spelled correctly. If other names also fail, "
            "the DNS server or internet connection may be the problem."
        )

    if not ping_success or dns_success is False:
        status = "FAIL"
    elif latency_ms is not None and latency_ms > threshold_ms:
        status = "WARNING"
    else:
        status = "PASS"
        findings.append("Connectivity, latency, and DNS look healthy.")
        recommendations.append("No action needed. Keep monitoring.")

    return status, findings, recommendations


def check_device_demo(device, threshold_ms):
    """Build a result from fictional demo data. No network traffic is sent."""
    demo = device.get("demo", {})
    ping_success = bool(demo.get("ping_success", False))
    latency_ms = demo.get("latency_ms") if ping_success else None
    dns_success = demo.get("dns_success")
    resolved_ip = demo.get("resolved_ip") if dns_success else None

    status, findings, recommendations = classify_result(
        ping_success, latency_ms, dns_success, threshold_ms
    )
    return {
        "name": device["name"],
        "host": device["host"],
        "ping_success": ping_success,
        "latency_ms": latency_ms,
        "dns_name": device.get("dns_name"),
        "dns_success": dns_success,
        "resolved_ip": resolved_ip,
        "status": status,
        "findings": findings,
        "recommendations": recommendations,
    }


def check_device_live(device, threshold_ms):
    """Run real ping and DNS checks against one authorized device."""
    ping_success, latency_ms = ping_host(device["host"])

    dns_name = device.get("dns_name")
    if dns_name:
        dns_success, resolved_ip = resolve_dns(dns_name)
    else:
        dns_success, resolved_ip = None, None

    status, findings, recommendations = classify_result(
        ping_success, latency_ms, dns_success, threshold_ms
    )
    return {
        "name": device["name"],
        "host": device["host"],
        "ping_success": ping_success,
        "latency_ms": latency_ms,
        "dns_name": dns_name,
        "dns_success": dns_success,
        "resolved_ip": resolved_ip,
        "status": status,
        "findings": findings,
        "recommendations": recommendations,
    }


def overall_health(results):
    """Summarize all device results as one overall status."""
    statuses = [result["status"] for result in results]
    if "FAIL" in statuses:
        return "FAIL"
    if "WARNING" in statuses:
        return "WARNING"
    return "PASS"


def format_report(results, mode, threshold_ms):
    """Turn the results into a readable plain-text report."""
    lines = []
    lines.append("=" * 64)
    lines.append("Network Outage Diagnosis Report")
    lines.append("=" * 64)
    if mode == "demo":
        lines.append("Mode: DEMONSTRATION (fictional data, no network traffic sent)")
    else:
        lines.append("Mode: LIVE (real checks against authorized devices)")
    lines.append(f"High-latency threshold: {threshold_ms:.0f} ms")
    lines.append("")

    for result in results:
        lines.append(f"[{result['status']}] {result['name']} ({result['host']})")
        if result["ping_success"]:
            latency = result["latency_ms"]
            latency_text = f"{latency:.1f} ms" if latency is not None else "unknown"
            lines.append(f"  Ping:       Success, latency {latency_text}")
        else:
            lines.append("  Ping:       No response")
        if result["dns_name"]:
            if result["dns_success"]:
                lines.append(
                    f"  DNS:        {result['dns_name']} resolved to "
                    f"{result['resolved_ip']}"
                )
            else:
                lines.append(f"  DNS:        Could not resolve {result['dns_name']}")
        else:
            lines.append("  DNS:        Not checked (no DNS name configured)")
        for finding in result["findings"]:
            lines.append(f"  Finding:    {finding}")
        for recommendation in result["recommendations"]:
            lines.append(f"  Action:     {recommendation}")
        lines.append("")

    counts = {
        status: sum(1 for result in results if result["status"] == status)
        for status in ("PASS", "WARNING", "FAIL")
    }
    lines.append("-" * 64)
    lines.append(
        f"Summary: {counts['PASS']} PASS, {counts['WARNING']} WARNING, "
        f"{counts['FAIL']} FAIL out of {len(results)} device(s)"
    )
    lines.append(f"Overall network health: {overall_health(results)}")
    lines.append("")
    lines.append(
        "Note: a failed ping does not necessarily mean a device is offline, "
        "because ICMP traffic may be blocked by the device or a firewall. "
        "These checks suggest where to investigate first; they do not prove "
        "the definitive root cause of an outage."
    )
    return "\n".join(lines)


def main(argv=None):
    """Parse command-line arguments and run the selected mode."""
    parser = argparse.ArgumentParser(
        description="Network Outage Diagnosis Tool for Small Businesses"
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--demo",
        action="store_true",
        help="Use fictional demonstration data (default).",
    )
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Run real checks. Only test devices you are authorized to test.",
    )
    parser.add_argument(
        "--inventory",
        default="sample_network.json",
        help="Path to the JSON inventory file (default: sample_network.json).",
    )
    parser.add_argument(
        "--threshold-ms",
        type=float,
        default=None,
        help="Latency above this many milliseconds is a WARNING. "
        "Overrides the value in the inventory file.",
    )
    args = parser.parse_args(argv)

    try:
        inventory = load_inventory(args.inventory)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    threshold_ms = (
        args.threshold_ms
        if args.threshold_ms is not None
        else inventory["latency_threshold_ms"]
    )
    if threshold_ms <= 0:
        print("Error: --threshold-ms must be a positive number.", file=sys.stderr)
        return 2

    mode = "live" if args.live else "demo"
    check_device = check_device_live if mode == "live" else check_device_demo
    results = [
        check_device(device, threshold_ms) for device in inventory["devices"]
    ]
    print(format_report(results, mode, threshold_ms))
    return 0


if __name__ == "__main__":
    sys.exit(main())
