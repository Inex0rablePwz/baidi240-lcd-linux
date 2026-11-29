#!/usr/bin/env python3
"""Diagnostic tool: send a test number to the Baidi 240 LCD.

Examples (requires root, e.g. via sudo):
  sudo python3 tools/probe.py 44                 # default: Feature, 65 bytes
  sudo python3 tools/probe.py 123 --mode output65  # also accepted by firmware
  sudo python3 tools/probe.py 88 --seconds 5 --no-startup

Modes: feature65 (default), output65, feature64, output64.
"""
import argparse
import fcntl
import glob
import os
import time

SET = {"feature": 0xC0404806, "output": 0xC040480B}


def find_hidraw():
    magic = bytes.fromhex("0601ff0901a1018507")
    for dev in sorted(glob.glob("/sys/bus/hid/devices/0003:1A2C:4D4E.*")):
        rawdir = os.path.join(dev, "hidraw")
        if not os.path.isdir(rawdir):
            continue
        try:
            with open(os.path.join(dev, "report_descriptor"), "rb") as f:
                desc = f.read()
        except OSError:
            continue
        if magic not in desc or b"\x95\x3f" not in desc:
            continue
        for node in sorted(os.listdir(rawdir)):
            return "/dev/" + node
    raise SystemExit("Baidi LCD (1a2c:4d4e, vendor collection) не найден")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("value", type=int, help="число 0..99 для отображения")
    p.add_argument("--mode", default="feature65",
                   choices=["feature65", "output65", "feature64", "output64"])
    p.add_argument("--seconds", type=float, default=10.0)
    p.add_argument("--no-startup", action="store_true")
    args = p.parse_args()

    kind, length_text = args.mode[:-2], args.mode[-2:]
    length = int(length_text)
    request = SET[kind] | (length << 16)

    c = min(max(args.value, 0), 99)
    payload = bytes([0xFF, 0xFF, c // 100, (c // 10) % 10, c % 10])

    fd = os.open(find_hidraw(), os.O_RDWR)
    try:
        if not args.no_startup:
            startup = bytearray(64)
            startup[0:2] = b"\x07\xfd"
            fcntl.ioctl(fd, 0xC0404806, startup)
            print("startup: 07 fd (feature, 64 bytes)", flush=True)
            time.sleep(0.016)

        frame = bytearray(length)
        frame[0] = 0x07
        frame[1:1 + len(payload)] = payload
        print(f"sending {args.mode}: 07{payload.hex()} for {args.seconds}s",
              flush=True)
        end = time.monotonic() + args.seconds
        while time.monotonic() < end:
            fcntl.ioctl(fd, request, frame)
            time.sleep(0.5)
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
