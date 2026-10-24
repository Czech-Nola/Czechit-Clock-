# Limitimer RJ45 bus protocol (reverse-engineered)

Decoded from a PRO-2000 capture taken on 2026-10-04 with a Waveshare USB-RS485 adapter on a signal-light RJ45 port. Every one of the 1,723 frames passes the CRC check.

## Wiring and line settings

This pinout is confirmed by DSAN's own diagram, "Limitimer Model PRO-2000 Fiber Connections" (copy in `samples/DSAN_PRO-2000_RS485_pinout.png`):

| PRO-2000 RJ45 | Signal | Waveshare |
|---|---|---|
| 1 and 8 | **+12 V** | **never connect** |
| 2 and 7 | D- | B- |
| 3 and 6 | D+ | A+ |
| 4 and 5 | **G (ground)** | GND |

The diagram also gives **19200 baud, 8 data bits, no parity, 1 stop bit**, which matches the decode. The line is half-duplex. The PRO-2000 transmits, and the app only listens.

Waveshare RXD LED: off when idle and flickering = correct. Lit steadily = A and B are swapped.

## Framing

```
81  <payload ...>  83  <CRC hi> <CRC lo>  FF
```
- `0x81` marks the start, `0x83` ends the payload, and `0xFF` is the terminator.
- Payload bytes are **7-bit** (always below 0x80). Larger numbers are sent as `hi*128 + lo`.
- **CRC-16/MODBUS** (polynomial 0xA001 reflected, initial value 0xFFFF) covers every byte from `0x81` through `0x83`, and is sent high byte first.
- The CRC bytes can themselves be `0xFF` or `0x81`. Find the end of a frame by the `0x83` marker, not by the first `0xFF`.

A pair of frames repeats about every 180 ms:

### 1. Heartbeat (6 bytes)
`81 10 83 89 6D FF`: always identical. Probably a poll or keep-alive for the signal lights.

### 2. Status (55 bytes): payload starts `00`

Bytes 2 and 3 are **not fixed**: `20 7F` and `20 6F` were seen on 2026-10-04, `1F 4E` on 2026-10-22 on the same PRO-2000 with different settings. Recognise the status frame by its length (55 bytes), not by these bytes.

| Byte | Meaning |
|---|---|
| 4 | tenths ticker (0-9) that runs even when the timer is stopped |
| 5 | **selected program**: 0 = P1, 1 = P2, 2 = P3, 3 = Session |
| 6, 17, 28, 39 | **status byte for each program** (P1, P2, P3, Session), 2 bytes before its block: bit 0 = **running**, bit 1 = **Blink on**, bit 2 = **Beep on** |
| 8, 19, 30, 41 | start of the four **program blocks** (P1, P2, P3, Session), 11 bytes each |

Each program block (offset from the block start):

| Offset | Field |
|---|---|
| +1,+2 | **total time**, in seconds |
| +4,+5 | **sum-up time**, in seconds (when the yellow light comes on; never more than total) |
| +7,+8 | **elapsed**, in seconds (keeps counting past total, which gives the overtime) |

Derived values:
- `remaining = total - elapsed`. A negative value is overtime.
- **Lights** (worked out from the numbers, not sent on the bus):
  - green while `remaining > sum-up`
  - yellow when `0 < remaining <= sum-up`
  - red when `remaining <= 0`
  - off when the timer is stopped and elapsed is 0

## Confirmed by the capture

| Time | Seen on the bus |
|---|---|
| 11:16:56 | P1 5:00 starts (byte 6 changes 2 to 3) and elapsed counts 0, 1, 2 and so on |
| 11:17:39 | Sum-up raised from 0:00 to 4:00 while running |
| 11:17:56 | Remaining reaches 4:00 = sum-up, so yellow |
| 11:18:03 | Total lowered from 5:00 to 2:00, and sum-up is clamped down with it |
| 11:18:56 | Remaining 0:00, red. Elapsed then runs past total: overtime -0:01 to -0:06 |
| 11:19:03 | Program 2 selected (byte 5 = 1, stopped, 25:00) |
| 11:19:06 / 11:19:09 | Beep on (flags 4), then Blink on (flags 6) |

Confirmed 2026-10-23: program 2 set to 2:00 and run for 30 s. Byte 5 = 1, byte 17 (P2's status) went 0 → 1 → 0 at start and stop, P2 elapsed counted 0 → 30, and the panel read 1:30, matching total - elapsed. P1's status byte stayed 0 throughout, so the run flag belongs to each program, not to the frame.

## Still to confirm

- What **reset** looks like on the bus. In the 2026-10-23 test, elapsed stayed at 30 s after stop and reset.

- The Beep (bit 2) and Blink (bit 1) meanings come from the order of the button presses on 2026-10-04, not from labelled notes.
- Whether the Seconds-mode setting and the large signal light's display settings appear somewhere in the frame.
- Timers longer than 4:33:03 (16383 s, the most two 7-bit bytes can hold). There may be a third byte.

# PerfectCue RJ45 bus

- Pinout (confirmed on a real PerfectCue): 1/8 = +12 V, 3/6 = D+ (A), **4/5 = D- (B), 2/7 = GND**. B- and GND are swapped compared with the Limitimer. The XLR jack carries 1 = +12 V, 2 = GND, 3 = B (D-).
- Line settings are 19200 8N1. The cue light sends **one byte per button press**: `0x0F` Next, `0x1F` Previous, `0x2F` Blank (yellow off), `0x3F` Blank (yellow on).
- At rest both data lines sit near 0 V, with no fail-safe bias, so the transmitter only drives the line while it is sending.
- Source: Bitfocus Companion DSAN PerfectCue module documentation. That source also says that sending Enter, arrow keys or letters to a cue light in master mode flashes its LEDs. This app never transmits.
- Our first PerfectCue tests heard nothing because the adapter GND was on pin 1 (+12 V) instead of pins 2/7.
