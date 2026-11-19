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

Bytes 2 and 3 are the **DIP switches** (see below). `20 7F` is in the 2026-10-04 capture and `1F 4E` in the 2026-10-22 one, from the same PRO-2000 with different settings; `20 6F` was seen live on 2026-10-04 but is not in the committed samples. Recognise the status frame by its length (55 bytes), not by these bytes.

| Byte | Meaning |
|---|---|
| 4 | tenths ticker (0-9) that runs even when the timer is stopped |
| 5 | **selected program**: 0 = P1, 1 = P2, 2 = P3, 3 = Session |
| 6, 17, 28, 39 | **status byte for each program** (P1, P2, P3, Session), 2 bytes before its block: bit 0 = **running**, bit 1 = **Blink on**, bit 2 = **Beep on** |
| 8, 19, 30, 41 | start of the four **program blocks** (P1, P2, P3, Session), 11 bytes each |

Each program block (offset from the block start):

| Offset | Field |
|---|---|
| +0,+1,+2 | **total time**, in seconds |
| +3,+4,+5 | **sum-up time**, in seconds (when the yellow light comes on; never more than total) |
| +6,+7,+8 | **elapsed**, in seconds (keeps counting past total, which gives the overtime) |

Each time is **three** 7-bit bytes, `b0*16384 + b1*128 + b2`. The high byte is 0 for anything under 4:33:03, which is why two bytes were enough for every frame in these captures.

Derived values:
- `remaining = total - elapsed`. A negative value is overtime.
- **Lights** (worked out from the numbers, not sent on the bus):
  - green while `remaining > sum-up`
  - yellow when `0 < remaining <= sum-up`
  - red when `remaining <= 0`
  - off when the timer is stopped and elapsed is 0

## Bytes 2 and 3: the DIP switches

The PRO-2000's own DIP switches are broadcast in **every** status frame. Nothing has to be asked for them. The bit layout below is from the `dsan-py` / [Depili](https://gitlab.com/Depili/limitimer) reference implementation, **not** from DSAN, so treat it as unconfirmed.

| DIP | Meaning | Bit |
|---|---|---|
| 1 | Mode | **not in the frame** |
| 2 | Session (P4) shown as MM:SS, else HH:MM | byte 3 `& 0x02` |
| 3 | P1-3 shown as MM:SS, else HH:MM | byte 3 `& 0x04` |
| 4 | Count **down**, else count up | byte 3 `& 0x08` |
| 5 | **Continue** past zero, else stop at zero | byte 3 `& 0x10` |
| 6 | Beep loud, else quiet | byte 3 `& 0x20` |
| 7+8 | Sound: 0 none, 1 buzz, 2 ring, 3 chime | byte 3 `& 0x40` is the LSB, byte 2 `& 0x01` the MSB |
| 9 | Permit changes, else locked | byte 2 `& 0x20` |
| 10 | RF | **not in the frame** |

The two captures read as:

| Capture | Bytes | Reads as |
|---|---|---|
| 2026-10-04 | `20 7F` | count down, continue past zero, loud, buzz, unlocked, both formats MM:SS |
| 2026-10-22 | `1F 4E` | count down, stop at zero, quiet, chime, **locked**, both formats MM:SS |

**What is not settled.** Bits 1-4 of byte 2 are unexplained: the 2026-10-22 capture has `0x1F`, so they are all set, and only bit 0 and bit 5 are claimed above. `20 7F` also decodes to every mapped switch being on, which is what an inverted reading would look like too, so the polarity is not proven. The strongest evidence so far is that `20 7F` and `20 6F` differ in exactly one bit, `0x10`, which is the continue-past-zero switch. One capture with a single switch deliberately flipped would settle both points.

**Whose switches are these?** The controller's. The status frame carries the program times, the selected program and the ticker, which only the Limitimer knows, and the DIP bits ride in the same frame from the same transmitter. A large display wired between the Limitimer and the adapter is another listener on the same multi-drop bus, not the source: both captures contain only the two controller frame types (55-byte status, 6-byte heartbeat) and no third kind. A display's own settings, if it has any, are not in these bytes.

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
- Whether the Seconds-mode setting appears somewhere in the frame. The DIP switches do, in bytes 2 and 3 (above); the large display's own settings do not.
- The DIP bit layout and polarity (see above), and bits 1-4 of byte 2.

# PerfectCue RJ45 bus

- Pinout (confirmed on a real PerfectCue): 1/8 = +12 V, 3/6 = D+ (A), **4/5 = D- (B), 2/7 = GND**. B- and GND are swapped compared with the Limitimer. The XLR jack carries 1 = +12 V, 2 = GND, 3 = B (D-).
- Line settings are 19200 8N1. The cue light sends **one byte per button press**: `0x0F` Next, `0x1F` Previous, `0x2F` Blank (yellow off), `0x3F` Blank (yellow on).
- At rest both data lines sit near 0 V, with no fail-safe bias, so the transmitter only drives the line while it is sending.
- Source: Bitfocus Companion DSAN PerfectCue module documentation. That source also says that sending Enter, arrow keys or letters to a cue light in master mode flashes its LEDs. This app never transmits.
- Our first PerfectCue tests heard nothing because the adapter GND was on pin 1 (+12 V) instead of pins 2/7.
