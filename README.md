<div align="center">

![Baidi 240 LCD on Linux](docs/banner.svg)

# Baidi 240 LCD on Linux

**A self-contained systemd daemon that drives the digital display of a Baidi 240 AIO liquid cooler on Linux — no vendor software required.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-1f6feb?style=flat-square&logo=linux&logoColor=white)
![Python: 3.8+](https://img.shields.io/badge/python-3.8%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![systemd: native](https://img.shields.io/badge/systemd-native-000000?style=flat-square)
![USB: HID](https://img.shields.io/badge/USB-HID-2496ED?style=flat-square)
![PRs: welcome](https://img.shields.io/badge/PRs-welcome-brightgreen?style=flat-square)

[English](README.md) · [Русская версия](README_RU.md)

</div>

---

A systemd daemon that controls the digital temperature display of a Baidi 240
AIO liquid cooler connected to an internal USB header, showing live CPU
temperature.

The display enumerates as `1a2c:4d4e` and identifies itself as a "USB Gaming
Keyboard". No vendor-supplied application is required: the daemon communicates
with the device directly over standard USB HID. The frame format was derived
from captured USB HID traffic and verified on the physical device.

## Contents

- [Why this exists](#why-this-exists)
- [Features](#features)
- [How it works](#how-it-works)
- [Tested on](#tested-on)
- [Quick start](#quick-start)
- [Manual installation](#manual-installation)
- [Usage](#usage)
- [Protocol](#protocol)
- [Operational notes](#operational-notes)
- [Troubleshooting](#troubleshooting)
- [Additional documentation](#additional-documentation)
- [Repository layout](#repository-layout)
- [Contributing](#contributing)
- [License](#license)

## Why this exists

The cooler's display is supported only by a Windows application, and there is
no maintained Linux tool that can drive it from an internal USB header. This
project provides a self-contained Linux daemon that shows live CPU temperature
on the display without vendor software.

## Features

- **Stable device discovery** — locates the correct HID interface using VID/PID
  and the report descriptor rather than a fixed `/dev/hidrawN` path; node
  numbers can change after a reboot or re-plug.
- **No extra dependencies** — reads CPU temperature from `k10temp/Tctl` via
  sysfs; `lm-sensors` is not required.
- **1 Hz telemetry** — sends the display frame as a 65-byte HID Feature report
  once per second.
- **Handshake & health check** — performs a `07 FD` device query with a
  firmware-version readback on connect.
- **Self-healing** — automatically recovers from a wedged HID device: after
  repeated failures it closes the file descriptor, rebinds the driver and
  resets the USB device.
- **Zero configuration** — runs as root through systemd; no custom udev rules
  are required.
- **Diagnostics built in** — `--test` and `--dry-run` modes.

## How it works

![Architecture](docs/architecture.svg)

1. The daemon reads the CPU package temperature from `k10temp` (`Tctl`) through
   sysfs.
2. It formats the value into a 65-byte HID Feature report (report ID `7`).
3. The report is sent to the cooler's display over the internal USB header at
   1 Hz.
4. The LCD shows the integer temperature.

## Tested on

| Component | Value |
|---|---|
| OS | Ubuntu 26.04.1 LTS, kernel 7.0.0 |
| Board | Gigabyte B550 GAMING X V2 |
| Cooler | Baidi 240 digital display, internal USB 2.0 (`1-10`) |
| Controller | `1a2c:4d4e` (reported as "SEMICO USB Gaming Keyboard") |
| Sensor | `k10temp-pci-00c3`, `Tctl` |
| Python | 3.14 (3.8 or newer is sufficient) |

Other HID devices may be present on the same header. The daemon selects the
target by VID/PID and report descriptor, so unrelated controllers are ignored.

## Quick start

```bash
git clone https://github.com/Inex0rablePwz/baidi240-lcd-linux.git
cd baidi240-lcd-linux
chmod +x install.sh uninstall.sh tools/probe.py
./install.sh
```

The installer prompts for sudo credentials during installation only; they are
never stored on disk. It copies the files to `/opt/baidi-lcd`, installs the
systemd unit and enables the service.

Verification:

```bash
systemctl status baidi-lcd
journalctl -u baidi-lcd -f
sensors | grep Tctl
```

The display should show an integer temperature, for example `29`.

## Manual installation

```bash
sudo install -d -m 755 /opt/baidi-lcd
sudo install -m 755 baidi_lcd.py /opt/baidi-lcd/baidi_lcd.py
sudo install -m 644 baidi-lcd.service /etc/systemd/system/baidi-lcd.service
sudo systemctl daemon-reload
sudo systemctl enable --now baidi-lcd.service
```

To remove the installation, run `./uninstall.sh`.

## Usage

```bash
# Show a fixed number for 10 seconds
sudo python3 tools/probe.py 44

# Preview generated frames without touching the device
python3 baidi_lcd.py --dry-run --test 44

# Use a different temperature source
sudo python3 baidi_lcd.py --sensor /sys/class/hwmon/hwmon7/temp1_input
```

To make the sensor override permanent:

```bash
sudo systemctl edit baidi-lcd
# [Service]
# ExecStart=
# ExecStart=/usr/bin/python3 -u /opt/baidi-lcd/baidi_lcd.py --sensor /sys/class/hwmon/hwmon7/temp1_input
sudo systemctl daemon-reload && sudo systemctl restart baidi-lcd
```

---

## Protocol

### Device

The controller exposes two HID interfaces:

| Interface | Purpose | Use? |
|---|---|---|
| 0 | boot keyboard (`05 01 09 06 ...`) | no |
| 1 | vendor collection `0xFF01`, report ID `7` | yes |

The relevant descriptor fragment:

```
06 01 ff 09 01 a1 01 85 07 ... 95 3f b1 02 ... 91 02 c0
```

- `06 01 ff` — vendor-defined usage page `0xFF01`
- `85 07` — report ID `7`
- `75 08 95 3f` — 63 bytes of 8 bits each
- `b1 02` — Feature report 7
- `91 02` — Output report 7

Because `/dev/hidrawN` numbering is unstable, the daemon matches VID/PID
`0003:1A2C:4D4E` together with the descriptor bytes
`06 01 ff 09 01 a1 01 85 07`.

### Initialization

Sent once after the device is opened:

```
HIDIOCSFEATURE(64): 07 FD 00 ...        (64-byte buffer)
sleep 16 ms
HIDIOCGFEATURE(64): read 64 bytes       (one retry if report ID != 07)
firmware = (reply[1] << 8) | reply[2]   (big-endian)
```

The readback returns a version value rather than echoing the transmitted
frame; it serves as a health check.

### Telemetry

Sent once per second as a Feature report with a 65-byte buffer:

```
HIDIOCSFEATURE(65): 07 FF FF H T U 00 ... 00
```

| Byte | Meaning |
|---|---|
| 0 | `0x07` — report ID |
| 1–2 | `0xFF 0xFF` — constants |
| 3 | hundreds (`0` for values below 100) |
| 4 | tens |
| 5 | ones |
| 6–64 | zeros; byte 64 is explicitly cleared |

Examples:

```
29 °C -> 07 ff ff 00 02 09
44 °C -> 07 ff ff 00 04 04
77 °C -> 07 ff ff 00 07 07
```

The value is truncated to an integer and capped at 99. Only the CPU
temperature is encoded; GPU and motherboard readings are not used.

### ioctl constants

```python
# linux/hidraw.h uses _IOC_WRITE|_IOC_READ for all three
SET_FEATURE64 = 0xC0404806 | (64 << 16)
GET_FEATURE64 = 0xC0404807 | (64 << 16)
SET_FEATURE65 = 0xC0404806 | (65 << 16)
```

A captured USB trace (`/sys/kernel/debug/usb/usbmon/1u`):

```
21 09 0307 0001 0040 64 = 07fd0000 00...   # query
21 09 0307 0001 0041 65 = 07ffff00 0404... # telemetry, 1 Hz
```

`0307` denotes `SET_REPORT`, type Feature, report ID 7. A 64-byte telemetry
buffer produced no output; 65 bytes works. Output/65 is also accepted by the
firmware, but remains available solely as a diagnostic option in
`tools/probe.py`.

---

## Operational notes

- Telemetry interval: 1 s. The `07 FD` query is issued on connect and after
  recovery, not periodically.
- Reference sensor priority: CPU Package → CPU (Tctl/Tdie) → CPU. The daemon
  uses `k10temp/Tctl` by default.
- The boot-keyboard interface is never written to.
- On a write error the daemon stops sending immediately. After three
  consecutive failures it performs `USBDEVFS_RESET`, unbinds and rebinds
  `usbhid`, re-enumerates the device, repeats `07 FD` and resumes telemetry.

## Troubleshooting

| Symptom | Check |
|---|---|
| Black display | Cable on the internal USB header; `lsusb` reports `1a2c:4d4e`; `journalctl -u baidi-lcd`; `sudo python3 tools/probe.py 44 --seconds 10` |
| Incorrect number | `sensors \| grep Tctl`; pass `--sensor` if another source is needed; the display truncates decimals |
| Shows `00` | `--dry-run` prints the generated frame; verify that the sensor reports a non-zero value |
| `Protocol error` in logs | Automatic recovery should engage; manually: `sudo python3 tools/usb_reset.py && sudo systemctl restart baidi-lcd` |
| `Permission denied` | Run through systemd as root; use `sudo` for manual probes |

If the stall recurs with Feature/65, the most likely cause is the display
firmware or the low-speed USB link rather than the frame layout.

## Additional documentation

- [Protocol details](docs/PROTOCOL.md)
- [Design notes](docs/DESIGN_NOTES.md)
- [Development log](docs/DEVELOPMENT_LOG.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)

## Repository layout

```
.
├── README.md           # primary documentation (English)
├── README_RU.md        # Russian version
├── baidi_lcd.py        # daemon
├── baidi-lcd.service   # systemd unit
├── install.sh
├── uninstall.sh
├── LICENSE
├── docs/               # detailed protocol notes
│   ├── PROTOCOL.md
│   ├── DESIGN_NOTES.md
│   ├── DEVELOPMENT_LOG.md
│   ├── TROUBLESHOOTING.md
│   ├── banner.svg      # project banner
│   └── architecture.svg
└── tools/
    ├── probe.py        # send a test number
    └── usb_reset.py    # manual USB recovery
```

## Contributing

Issues and pull requests are welcome. If you have a Baidi cooler with a
different controller or firmware, a HID capture and a short report in an issue
are especially valuable.

## License

MIT — see [LICENSE](LICENSE). This is an unofficial project and is not
affiliated with the cooler manufacturer. The repository contains no
proprietary binaries, installers, or credentials.
