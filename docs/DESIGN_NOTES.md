# Design notes

This document explains why the daemon is written the way it is. The protocol
itself is described in [PROTOCOL.md](PROTOCOL.md).

## 1. Report class and buffer sizes

The display accepts two report types on interface 1, but the reference
behaviour uses **Feature** reports for both commands:

| Command | Report | Buffer |
|---|---|---:|
| device query `07 FD` | Feature / ID 7 | 64 bytes |
| telemetry `07 FF FF H T U` | Feature / ID 7 | 65 bytes |

The 65-byte telemetry buffer is important: the descriptor advertises 63 data
bytes plus an ID, but a 64-byte buffer produced no visible output. The extra
byte is explicitly zero.

Output/65 is also accepted by the firmware, but Feature/65 is used by default
so the daemon behaves like the reference implementation.

## 2. Timing

| Activity | Interval |
|---|---:|
| telemetry frame | 1 s |
| device query after connect | once, with one retry after 16 ms |
| sensor value refresh in the reference behaviour | ~2 s |

There is no periodic keepalive frame. The `07 FD` query is sent on connect and
after recovery, not on every telemetry tick.

## 3. Temperature source

The reference behaviour selects a CPU sensor in this order:

1. CPU Package
2. CPU (Tctl/Tdie)
3. CPU

The value is truncated to an integer and capped at 99. Only the CPU value is
encoded into the three digits; temperatures from the GPU or motherboard do not
appear in the frame.

On Linux the daemon uses `k10temp` from sysfs, which on AMD systems corresponds
to `Tctl`/`Tdie`. `--sensor` can point at another `temp*_input` file.

## 4. Recovery behaviour

An early version of the daemon wrote Output/65, did no readback and kept one
long-lived file descriptor. After long continuous use the controller could
stop accepting every HID request with `[Errno 71] Protocol error`. A USB reset
plus driver rebind was the only thing that recovered it.

The current daemon follows a stricter ladder:

1. On a write error, stop sending and close the hidraw fd immediately.
2. After three consecutive failures, reset USB (`USBDEVFS_RESET`) and
   unbind/rebind `usbhid`.
3. Re-enumerate by VID/PID and descriptor, reopen the device.
4. Redo `07 FD` plus readback; only then resume telemetry.

This mirrors the general rule that a stale handle must not be reused after the
device state is lost. If the stall happens again while using Feature/65, the
cause is most likely in the display firmware or the low-speed USB link rather
than in the frame format.

## 5. Interface choice

The controller presents a boot-keyboard interface and a vendor HID interface.
Only the vendor one is used; writing to the keyboard interface is avoided.
Because `/dev/hidrawN` numbering is unstable, the device is located by VID/PID
and a report-descriptor signature instead of a fixed path.
