# LCD protocol (`1a2c:4d4e`)

## 1. Device

```
$ lsusb
Bus 001 Device 00X: ID 1a2c:4d4e China Resource Semico Co., Ltd USB Gaming Keyboard
```

Despite the USB string, this is the controller of a Baidi 240 AIO cooler
digital display. Any other HID devices on the same header (for example, a
board RGB controller on the tested system) are unrelated and ignored.

Two HID interfaces:

| Interface | Purpose | Descriptor | Use? |
|---|---|---|---|
| 0 | boot keyboard | `05 01 09 06 ...` | no |
| 1 | vendor collection `0xFF01`, report ID `7` | `06 01 FF 09 01 A1 01 85 07 ... 95 3F ... 91 02 C0` | yes |

Full descriptor of the useful interface:

```
06 01 ff 09 01 a1 01 85 07 09 03 15 00 26 ff 00 75 08 95 3f b1 02
09 04 15 00 26 ff 00 75 08 95 3f 91 02 c0
```

Meaning:

- `06 01 ff` — vendor usage page `0xFF01`;
- `85 07` — report ID `7`;
- `75 08 95 3f` — 63 bytes, 8 bits each;
- `b1 02` — Feature report 7;
- `91 02` — Output report 7.

`/dev/hidrawN` numbers are not stable: after re-enumeration the vendor
interface became `hidraw1` while the keyboard became `hidraw2`. The daemon
matches VID/PID `0003:1A2C:4D4E` plus descriptor magic
`06 01 ff 09 01 a1 01 85 07`, so the number does not matter.

## 2. Initialization

Sent once when the device is opened:

```
HIDIOCSFEATURE(64): 07 FD 00 00 ...   (64-byte buffer, report ID 07)
```

Then, matching the observed reference behaviour:

```
sleep 16 ms
HIDIOCGFEATURE(64): read 64 bytes starting with 07
if report ID != 07: sleep 16 ms and read once more
firmware_version = (reply[1] << 8) | reply[2]   // big-endian
```

The readback is not an echo of the sent frame; it is a small version value.
It is useful as a health check, not as proof that a telemetry frame arrived.

## 3. Telemetry

Sent as a **Feature** report once per second:

```
HIDIOCSFEATURE(65): 07 FF FF H T U 00 ...   (65-byte buffer)
```

| Byte | Value | Meaning |
|---|---|---|
| 0 | `0x07` | report ID |
| 1 | `0xFF` | constant |
| 2 | `0xFF` | constant |
| 3 | `H` | hundreds (0..9; always 0 for 0..99) |
| 4 | `T` | tens (0..9) |
| 5 | `U` | ones (0..9) |
| 6..64 | `0x00` | padding; byte 64 is explicitly zero |

Examples:

```
29 °C  -> 07 ff ff 00 02 09
44 °C  -> 07 ff ff 00 04 04
77 °C  -> 07 ff ff 00 07 07
```

The value is truncated to an integer and capped at 99. The daemon also
clamps negative readings to 0 so a broken sensor cannot produce odd digits.
Only the CPU temperature is used for the three digits.

### ioctl constants (Linux hidraw)

```c
// linux/hidraw.h uses _IOC_WRITE|_IOC_READ for these
HIDIOCSFEATURE(len) = _IOC(_IOC_WRITE|_IOC_READ, 'H', 0x06, len)
HIDIOCGFEATURE(len) = _IOC(_IOC_WRITE|_IOC_READ, 'H', 0x07, len)
HIDIOCSOUTPUT(len)  = _IOC(_IOC_WRITE|_IOC_READ, 'H', 0x0B, len)
```

```python
SET_FEATURE64 = 0xC0404806 | (64 << 16)
GET_FEATURE64 = 0xC0404807 | (64 << 16)
SET_FEATURE65 = 0xC0404806 | (65 << 16)
```

## 4. Observed USB traffic

A capture from `/sys/kernel/debug/usb/usbmon/1u` while the daemon runs:

```
# initialization
Co:1:003:0 s 21 09 0307 0001 0040 64 = 07fd0000 00...
# telemetry, once per second
Co:1:003:0 s 21 09 0307 0001 0041 65 = 07ffff00 04040000 00...
```

Header fields `21 09 <wValue> 0001 <wLength>`:

| Field | Init | Telemetry | Meaning |
|---|---|---|---|
| `bmRequestType` | `21` | `21` | host→device, class, interface |
| `bRequest` | `09` | `09` | `SET_REPORT` |
| `wValue` | `0307` | `0307` | type `3` = Feature, report ID `7` |
| `wIndex` | `0001` | `0001` | interface 1 |
| `wLength` | `0040` (64) | `0041` (65) | buffer length |

The descriptor promises 63 data bytes plus an ID (64 total), yet both working
commands use buffers of 64 and 65 bytes respectively.

## 5. Frames that were tried

| Variant | Result |
|---|---|
| `07 00 02 06 20 00` (protocol used by other `1a2c` controllers) | no output |
| Feature, 64-byte buffer for telemetry | no output |
| Output, 64-byte buffer | no output |
| Feature, 65-byte buffer | **works** |
| Output, 65-byte buffer | also accepted by the firmware |
| empty / all-zero payload | no output |

The daemon uses Feature/65. Output/65 remains available in `tools/probe.py`
for experiments only.

## 6. Manual check

```bash
sudo python3 tools/probe.py 44 --seconds 10              # Feature/65
sudo python3 tools/probe.py 44 --mode output65 --seconds 10
sudo python3 tools/probe.py 44 --mode feature64          # will not display
```
