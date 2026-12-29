# Network Outage Diagnosis Tool for Small Businesses

A lightweight Python tool that automates basic network health checks — ICMP
ping connectivity, latency measurement, and DNS resolution — and produces a
readable report with recommended troubleshooting actions.

> A lightweight network diagnostic tool that identifies connectivity issues,
> DNS failures, and high latency to simplify IT troubleshooting for small
> businesses.

## Project Overview

When a small business has a connectivity problem, the first questions are
usually simple ones: Can we reach the router? Is the file server responding?
Is the network slow, or is DNS broken? This tool answers those first
questions automatically for a small list of devices, classifies each result
as **PASS**, **WARNING**, or **FAIL**, and suggests what to check next.

It runs in two modes:

- **Demonstration mode** uses fictional data from `sample_network.json` and
  sends no network traffic. This makes the project safe to run anywhere and
  easy to explain.
- **Live mode** performs real ping and DNS checks against the devices in a
  JSON inventory. Only use it on devices and networks you are authorized to
  test.

## Business Problem and Motivation

Small businesses often have no dedicated network monitoring system and no
full-time IT staff. When employees cannot reach a printer, a file server, or
a cloud service, someone has to investigate possible causes manually, one
device at a time. That delays troubleshooting and disrupts normal work.

A simple, free first-response check can shorten that process: instead of
guessing, the person troubleshooting starts with a short list of which
devices responded, which were slow, and whether DNS is working.

## Target Users

- Small-business owners and office managers who handle basic IT issues.
- Entry-level IT support and network operations staff doing first-response
  troubleshooting.
- Students learning networking concepts who want a small, readable example.

## Proposed Solution

The tool reads a JSON inventory of devices. For each device it checks:

1. **Connectivity** — does the device answer an ICMP ping?
2. **Latency** — how long did the reply take, in milliseconds?
3. **DNS** — does the device's hostname resolve to an IP address?

Each device is classified, and the report ends with a summary and an overall
network health status, plus a recommended action for every problem found.

## Key Features

- Connectivity testing using ICMP ping.
- Network latency measurement in milliseconds.
- DNS resolution checks.
- Detection of unusually high latency using a configurable threshold
  (default 100 ms, settable in the JSON file or with `--threshold-ms`).
- Classification of results as PASS, WARNING, or FAIL.
- Recommended troubleshooting actions based on the diagnostic results.
- A summary report showing overall network health.
- A demonstration mode using fictional network data.
- A live testing mode for authorized devices.
- Windows-compatible, using only the Python standard library.

## Networking Concepts Demonstrated

- **ICMP and ping:** how echo requests test basic reachability, and why a
  failed ping does not necessarily mean a device is offline — ICMP traffic
  may be blocked by the device or a firewall.
- **Latency:** round-trip time in milliseconds, and how a threshold turns a
  raw measurement into a useful warning.
- **DNS resolution:** translating a hostname into an IP address, and how a
  DNS failure can look like "the internet is down" even when connectivity
  itself works.
- **IP addressing:** devices identified by IPv4 addresses in a small
  private network (for example, `192.168.1.1` for a gateway router).
- **Structured data with JSON:** describing a network inventory in a format
  that is easy to read and edit.
- **Error handling:** invalid hostnames, malformed JSON, unreachable hosts,
  and DNS errors are reported clearly instead of crashing the program.

## System Architecture

```mermaid
flowchart TD
    A[sample_network.json<br/>device inventory] --> B[network_diagnostics.py]
    B --> C{Mode}
    C -->|Demonstration| D[Fictional results<br/>from JSON]
    C -->|Live| E[ICMP ping via<br/>operating system]
    C -->|Live| F[DNS lookup via<br/>Python socket library]
    D --> G[Classify each device<br/>PASS / WARNING / FAIL]
    E --> G
    F --> G
    G --> H[Summary report with<br/>recommended actions]
```

## How the Program Works

1. `load_inventory()` reads and validates the JSON file, so a missing field
   or invalid hostname produces a clear error message.
2. In demonstration mode, `check_device_demo()` reads the fictional result
   stored for each device. In live mode, `check_device_live()` calls
   `ping_host()` (which runs the operating system's `ping` command, so the
   same code works on Windows, Linux, and macOS) and `resolve_dns()` (which
   uses Python's built-in `socket` library).
3. `classify_result()` applies simple rules: a failed ping or a DNS failure
   is a **FAIL**, latency above the threshold is a **WARNING**, and anything
   else is a **PASS**. It also returns a plain-English finding and a
   recommended action.
4. `format_report()` prints each device's results, a PASS/WARNING/FAIL
   count, and the overall network health.

The code is intentionally small, uses descriptive variable names, and
includes comments explaining the important sections.

## Installation and Usage (Windows)

Requirements: Python 3. No third-party packages are needed.

1. Install Python 3 from [python.org](https://www.python.org/downloads/) and
   tick **"Add python.exe to PATH"** during installation.
2. Download or clone this repository, then open Command Prompt or
   PowerShell in the project folder.
3. Run the demonstration mode (fictional data, no network traffic):

   ```bat
   py network_diagnostics.py --demo
   ```

4. To run live checks, first edit `sample_network.json` (or copy it to a new
   file) so it lists devices you are authorized to test, then run:

   ```bat
   py network_diagnostics.py --live
   py network_diagnostics.py --live --inventory my_network.json --threshold-ms 150
   ```

Running the program with no arguments defaults to demonstration mode.
On Linux or macOS, use `python3` instead of `py`.

## Example Diagnostic Output

The full demonstration output is saved in
[`sample_output.txt`](sample_output.txt). A shortened excerpt:

```text
[PASS] Gateway Router (192.168.1.1)
  Ping:       Success, latency 2.0 ms
  DNS:        router.local resolved to 192.168.1.1

[WARNING] Network Printer (192.168.1.40)
  Ping:       Success, latency 186.0 ms
  DNS:        printer.local resolved to 192.168.1.40
  Finding:    Latency is 186.0 ms, above the 100 ms threshold.

[FAIL] File Server (192.168.1.10)
  Ping:       No response
  Finding:    No response to ICMP ping.

Summary: 2 PASS, 1 WARNING, 2 FAIL out of 5 device(s)
Overall network health: FAIL
```

These values are simulated demonstration data, not measurements from a real
network.

## Testing

Automated tests are in `test_network_diagnostics.py` and use Python's
built-in `unittest` framework with mocked network calls, so they send no
real network traffic and produce the same result on every machine:

```bat
py -m unittest test_network_diagnostics.py -v
```

Test scenarios cover:

- Successful connectivity (PASS).
- Failed ping response (FAIL), including the ICMP-blocked explanation.
- High latency above the threshold (WARNING), and latency exactly at the
  threshold (PASS).
- Successful DNS resolution and DNS resolution failure.
- Parsing latency from both Windows and Linux ping output.
- Invalid input: malformed hostnames, missing inventory file, invalid JSON,
  devices without a host, and an empty device list.
- Demonstration mode end to end, including the summary counts.

**Verified results:** all 20 automated tests pass, and demonstration mode was
run to generate `sample_output.txt` (2 PASS, 1 WARNING, 2 FAIL out of
5 fictional devices). Live-mode results will vary by network and are not
claimed here.

## Expected Business Value

- **Faster first response:** one command replaces manually pinging each
  device and checking DNS by hand.
- **Clearer communication:** a PASS/WARNING/FAIL summary is easy to share
  with a manager or an external IT provider.
- **No extra cost or complexity:** the tool is free, needs no monitoring
  server, and runs on an ordinary Windows computer.
- **Better escalation:** when outside help is needed, the report shows what
  was already checked, which can reduce repeated work.

These are expected benefits of automating basic checks; no specific time or
cost savings are claimed.

## Engineering Decisions and Trade-Offs

- **Standard library only.** No installation problems and nothing to pay for,
  at the cost of fewer features than a full monitoring platform.
- **Operating system `ping` command instead of raw sockets.** Raw ICMP
  sockets usually require administrator privileges; calling `ping` works for
  a normal user on Windows, Linux, and macOS. The trade-off is parsing
  ping's text output, which is handled by a small, tested function.
- **One ping per device.** Keeps the tool fast and simple, but a single
  dropped packet can cause a FAIL. Repeated pings would be more reliable.
- **JSON inventory.** Easy for a beginner to edit and read, but not suited
  to automatically discovering devices on a large network.
- **Plain-text report.** Works everywhere and is easy to paste into an
  email or ticket, but offers no charts or history.

## Project Limitations

- A failed ping does not prove a device is offline, because ICMP may be
  blocked. Results suggest where to investigate first; they do not identify
  the definitive root cause of an outage.
- Only basic reachability, latency, and DNS are checked. The tool does not
  test specific services (for example, whether a web or email server
  application is working), bandwidth, packet loss over time, or Wi-Fi
  signal quality.
- Devices must be listed manually in the JSON inventory; there is no
  automatic network discovery.
- There is no scheduling, alerting, dashboard, or stored history. Each run
  is a single snapshot.
- Live mode must only be used on devices and networks you are authorized to
  test.

## Potential Future Improvements

- Send several pings per device and report average latency and packet loss.
- Check specific TCP ports (for example, port 443 for a web service).
- Save timestamped reports to a file for comparison over time.
- Read the default gateway and DNS server automatically.
- Optional email or chat alerts when a device changes status.

## Repository Structure

```text
network-outage-diagnostics/
├── README.md                      Project documentation
├── network_diagnostics.py         Main Python program
├── sample_network.json            Fictional inventory and demo data
├── sample_output.txt              Output generated by demonstration mode
├── test_network_diagnostics.py    Automated tests
├── .gitignore                     Standard Python exclusions
└── LICENSE                        MIT License
```

## License

This project is released under the MIT License. See [`LICENSE`](LICENSE).
