#!/usr/bin/env python3
"""Show live CPU temperature on a Baidi 240 AIO pump LCD.

The display is a HID device (1a2c:4d4e). Its frame format was determined from
observed USB HID traffic and validated on hardware:

  1. startup : HID Feature report 7, 64-byte buffer -> 07 FD 00 ...
               followed by a Feature readback (one retry after 16 ms)
  2. telemetry: HID Feature report 7, 65-byte buffer ->
               07 FF FF <hundreds> <tens> <ones> 00 ...
               once per second.

See README.md / README_RU.md and docs/PROTOCOL.md, docs/DESIGN_NOTES.md.
"""

import argparse
import errno
import fcntl
import glob
import os
import time

VID_PID = "0003:1A2C:4D4E"

# Vendor collection: 06 01 FF 09 01 A1 01 85 07 ... 95 3F ... 91 02 C0
DESCRIPTOR_MAGIC = bytes.fromhex("0601ff0901a1018507")

# Linux hidraw ioctls: HIDIOCSFEATURE(size) / HIDIOCGFEATURE(size)
SET_FEATURE64 = 0xC0404806 | (64 << 16)
GET_FEATURE64 = 0xC0404807 | (64 << 16)
SET_FEATURE65 = 0xC0404806 | (65 << 16)
USBDEVFS_RESET = 0x5514

# Filled by find_hidraw(): (/dev/bus/usb/BBB/DDD, "X-Y:Z").
# If the controller wedges with EPROTO, a USB reset plus usbhid rebind
# clears both host and firmware state without unplugging the cable.
_usb_target = None


def find_hidraw():
    """Find the vendor HID interface, not the boot-keyboard interface.

    The device exposes two HID interfaces; their /dev/hidrawN numbers can
    change after a reboot or re-plug, so we match by VID/PID and by the
    vendor report descriptor magic instead of hard-coding a node name.
    """
    global _usb_target
    for dev in sorted(glob.glob(f"/sys/bus/hid/devices/{VID_PID}.*")):
        rawdir = os.path.join(dev, "hidraw")
        if not os.path.isdir(rawdir):
            continue
        try:
            with open(os.path.join(dev, "report_descriptor"), "rb") as f:
                descriptor = f.read()
        except OSError:
            continue
        if DESCRIPTOR_MAGIC not in descriptor or b"\x95\x3f" not in descriptor:
            continue

        # Remember the USB device/interface for automatic recovery.
        real = os.path.realpath(dev)
        usb_iface = os.path.basename(os.path.dirname(real))
        usb_parent = os.path.dirname(os.path.dirname(real))
        try:
            with open(os.path.join(usb_parent, "busnum")) as f:
                bus = int(f.read().strip())
            with open(os.path.join(usb_parent, "devnum")) as f:
                num = int(f.read().strip())
            _usb_target = (f"/dev/bus/usb/{bus:03d}/{num:03d}", usb_iface)
        except (OSError, ValueError):
            pass

        for node in sorted(os.listdir(rawdir)):
            return "/dev/" + node
    return None


def recover_usb():
    """Reset the USB device and rebind usbhid after repeated HID errors."""
    if _usb_target is None:
        return False
    devnode, iface = _usb_target
    ok = True
    try:
        fd = os.open(devnode, os.O_WRONLY)
        try:
            fcntl.ioctl(fd, USBDEVFS_RESET)
        finally:
            os.close(fd)
        print(f"USB reset: {devnode}", flush=True)
    except OSError as exc:
        print(f"USB reset failed: {exc}", flush=True)
        ok = False

    for action in ("unbind", "bind"):
        try:
            with open(f"/sys/bus/usb/drivers/usbhid/{action}", "w") as f:
                f.write(iface)
        except OSError as exc:
            if action == "bind":  # unbind may fail if the driver is already gone
                print(f"usbhid {action} failed: {exc}", flush=True)
                ok = False
    time.sleep(1.5)
    return ok


def read_temp(sensor_path=None):
    """Return temperature in °C; prefer k10temp CPU Package/Tctl."""
    if sensor_path:
        try:
            with open(sensor_path) as f:
                return int(f.read().strip()) / 1000.0
        except (OSError, ValueError):
            return None

    for name_path in sorted(glob.glob("/sys/class/hwmon/hwmon*/name")):
        try:
            with open(name_path) as f:
                if f.read().strip() != "k10temp":
                    continue
            base = os.path.dirname(name_path)
            for candidate in ("temp1_input", "temp2_input", "temp3_input"):
                path = os.path.join(base, candidate)
                if os.path.exists(path):
                    with open(path) as f:
                        return int(f.read().strip()) / 1000.0
        except (OSError, ValueError):
            pass

    # Fallback: first available hwmon temperature sensor.
    for path in sorted(glob.glob("/sys/class/hwmon/hwmon*/temp1_input")):
        try:
            with open(path) as f:
                return int(f.read().strip()) / 1000.0
        except (OSError, ValueError):
            pass
    return None


def send(fd, request, length, payload):
    buf = bytearray(length)  # byte 0 is the report ID (7)
    buf[0] = 0x07
    buf[1:1 + len(payload)] = payload
    fcntl.ioctl(fd, request, buf)


def startup(fd):
    """07 FD plus Feature readback, matching the observed query sequence."""
    send(fd, SET_FEATURE64, 64, [0xFD])
    time.sleep(0.016)
    buf = bytearray(64)
    buf[0] = 0x07
    for _ in range(2):
        try:
            n = fcntl.ioctl(fd, GET_FEATURE64, buf)
        except OSError:
            return None
        if n >= 3 and buf[0] == 0x07:
            return (buf[1] << 8) | buf[2]  # firmware version, big-endian
        time.sleep(0.016)
    return None


def frame_for(celsius):
    c = min(max(int(celsius), 0), 99)  # display clamps values above 99
    return [0xFF, 0xFF, c // 100, (c // 10) % 10, c % 10]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sensor", metavar="PATH",
                        help="sysfs temperature input, e.g. "
                             "/sys/class/hwmon/hwmon4/temp1_input")
    parser.add_argument("--test", type=int, metavar="N",
                        help="show a fixed number (0..99) instead of a sensor")
    parser.add_argument("--dry-run", action="store_true",
                        help="only print frames, do not touch the device")
    parser.add_argument("--interval", type=float, default=1.0,
                        help="seconds between frames (default: 1.0)")
    args = parser.parse_args()

    fd = None
    last_temp = None
    failures = 0
    while True:
        if fd is None and not args.dry_run:
            if failures >= 3:
                print("3 HID failures in a row: resetting USB and rebinding",
                      flush=True)
                recover_usb()
                failures = 0
            node = find_hidraw()
            if node:
                try:
                    fd = os.open(node, os.O_RDWR)
                    fw = startup(fd)
                    version = f"fw=0x{fw:04x}" if fw is not None else "readback failed"
                    print(f"connected to {node} ({version})", flush=True)
                    failures = 0
                except OSError as exc:
                    print(f"open {node} failed: {exc}", flush=True)
                    failures += 1
                    fd = None

        if args.test is not None:
            value = args.test
        else:
            temp = read_temp(args.sensor)
            if temp is not None:
                last_temp = temp
            value = last_temp

        if value is not None and (args.dry_run or fd is not None):
            payload = frame_for(value)
            if args.dry_run:
                print(f"value={float(value):.1f} frame=07{bytes(payload).hex()}",
                      flush=True)
            else:
                try:
                    send(fd, SET_FEATURE65, 65, payload)
                    failures = 0
                except OSError as exc:
                    print(f"send failed: {exc}", flush=True)
                    failures += 1
                    try:
                        os.close(fd)
                    except OSError:
                        pass
                    fd = None
        elif not args.dry_run:
            print("waiting for device or sensor", flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
