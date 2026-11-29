# Development log

How the working configuration was found. Useful if you want to adapt this to a
different cooler revision or another VID/PID.

## 1. What is connected

```
lsusb
lsusb -t
dmesg | tail -n 50
```

On the internal USB header `1-10` of a Gigabyte B550 GAMING X V2 board there
were two devices:

- an unrelated HID device, in this case the board's RGB controller
  (`048d:5702` on the tested system);
- `1a2c:4d4e` — reported as "SEMICO USB Gaming Keyboard", which turned out to
  be the cooler display controller.

There is no physical keyboard attached; the cable comes from the cooler. The
"Gaming Keyboard" label is simply a misleading USB identifier.

## 2. HID descriptors

```
ls /sys/bus/hid/devices/
cat /sys/bus/hid/devices/0003:1A2C:4D4E.*/report_descriptor | xxd -g1
```

The controller exposes two HID interfaces:

- a boot keyboard with report IDs 1..6;
- a vendor collection `06 01 FF 09 01 A1 01 85 07 ... 95 3F B1 02 ... 91 02 C0`.

The useful one is the vendor collection with usage page `FF01`, report ID `7`,
Feature and Output reports of 63 bytes. The keyboard interface is left alone.

## 3. First guess: a similar controller

Public descriptions of other `1a2c` controllers use frames like:

```
07 FD                    // start
07 00 03 05 30 00        // "35"
07 01 02 03 90 00        // "123"
```

The ioctls succeeded but the display stayed dark, so the frame layout was
different. A Feature readback always returned `07 00 01 ...`, i.e. it was not
an echo of the written data. Visual inspection of the display was the only
reliable feedback.

## 4. Dead ends

- Display protocols for completely different display controllers and VID/PIDs
  were checked and ruled out by comparing USB identifiers.

## 5. Observing the working behaviour

Instead of guessing, the USB traffic was captured while the display was
active:

```
sudo modprobe usbmon
sudo cat /sys/kernel/debug/usb/usbmon/1u
```

Two control transfers appeared repeatedly:

```
# once at startup
21 09 0307 0001 0040 64 = 07fd0000 00...
# once per second
21 09 0307 0001 0041 65 = 07ffff00 04040000 00...
```

`0307` means `SET_REPORT`, type Feature, report ID 7. The telemetry buffer is
65 bytes, one more than the descriptor suggests.

A series of test sends then confirmed which variants actually change the
display:

| Variant | Result |
|---|---|
| Feature, 64-byte buffer | no output |
| Feature, 65-byte buffer | **works** |
| Output, 64-byte buffer | no output |
| Output, 65-byte buffer | also accepted |
| all-zero payload | no output |

The first pass through these variants gave a misleading result because the
display kept showing the last frame from the previous variant. A repeated,
isolated test confirmed Feature/65 reliably.

## 6. Daemon and service

`baidi_lcd.py` was written to:

- find the hidraw node by VID/PID plus descriptor signature, since the node
  number changed after re-plugging;
- read `k10temp/Tctl` from sysfs;
- send `07 FF FF H T U` as a 65-byte Feature report once per second;
- close and reopen the device on write errors.

It is installed as `baidi-lcd.service` with `Restart=always`. The display
shows `29` while `sensors` reports `Tctl: +29.8 °C`.

## 7. The `Protocol error` stall

After roughly 45 minutes of continuous writes the controller stopped answering
all HID requests:

```
send failed: [Errno 71] Protocol error
usbhid 1-10:1.1: can't add hid device: -71
```

There was no USB disconnect in the kernel log, so the bus and cable were fine;
the HID state machine was stuck. Recovery without unplugging:

1. `USBDEVFS_RESET` (ioctl `0x5514`) on `/dev/bus/usb/001/003`;
2. write `1-10:1.1` to `usbhid/unbind`, then to `usbhid/bind`;
3. resend `07 FD` and telemetry.

This recovery is now automatic after repeated failures; see
[DESIGN_NOTES.md](DESIGN_NOTES.md). The manual helper is
[`tools/usb_reset.py`](../tools/usb_reset.py).

## 8. What stays out of this repository

- vendor binaries, installers and proprietary files;
- credentials of any kind — sudo is entered interactively by the user.
