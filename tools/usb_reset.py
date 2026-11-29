#!/usr/bin/env python3
"""Recover a Baidi 240 LCD that stopped answering HID reports (EPROTO).

This does a USBDEVFS_RESET on the controller and rebinds the usbhid driver
for its vendor interface. It is what the daemon now does automatically, but
can also be run by hand:

    sudo python3 tools/usb_reset.py
    sudo systemctl restart baidi-lcd
"""
import fcntl
import glob
import os
import time

USBDEVFS_RESET = 0x5514
VID = "1a2c"
PID = "4d4e"


def read(path):
    with open(path) as f:
        return f.read().strip()


def find_target():
    for usbdir in sorted(glob.glob("/sys/bus/usb/devices/*")):
        try:
            if read(os.path.join(usbdir, "idVendor")) != VID:
                continue
            if read(os.path.join(usbdir, "idProduct")) != PID:
                continue
            bus = read(os.path.join(usbdir, "busnum"))
            num = read(os.path.join(usbdir, "devnum"))
        except OSError:
            continue
        # The vendor collection lives on interface 1 (interface 0 is a
        # dummy boot-keyboard collection).
        iface = os.path.basename(usbdir) + ":1.1"
        return f"/dev/bus/usb/{int(bus):03d}/{int(num):03d}", iface
    raise SystemExit("Устройство 1a2c:4d4e не найдено — проверьте кабель и lsusb")


def main():
    devnode, iface = find_target()
    print(f"device: {devnode}, interface: {iface}", flush=True)

    fd = os.open(devnode, os.O_WRONLY)
    try:
        fcntl.ioctl(fd, USBDEVFS_RESET)
        print("USB reset: OK", flush=True)
    finally:
        os.close(fd)
    time.sleep(1)

    for action in ("unbind", "bind"):
        try:
            with open(f"/sys/bus/usb/drivers/usbhid/{action}", "w") as f:
                f.write(iface)
            print(f"usbhid {action}: OK", flush=True)
        except OSError as exc:
            # "No such device" on unbind is fine when already unbound.
            print(f"usbhid {action}: {exc}", flush=True)
        time.sleep(1)

    print("Готово. Проверьте: ls -l /dev/hidraw*", flush=True)


if __name__ == "__main__":
    main()
