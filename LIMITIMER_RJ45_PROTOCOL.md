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

Bytes 2 and 3 are the **config bytes**: the DIP switches when the frame comes straight from the Limitimer, and the display's own when it has been through one (both below). `20 7F` is in the 2026-10-04 capture, `20 3F` in the 2026-11-19 direct one; `1F 4E` in the 2026-10-22 capture and `1E 0E` in the 2026-11-19 one taken through the display - and neither of those two has a single heartbeat frame, which is why the 2026-10-22 capture is now assumed to have been taken through the display as well. `20 6F` was seen live on 2026-10-04 but is not in the committed samples. Recognise the status frame by its length (55 bytes), not by these bytes.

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

The PRO-2000's own DIP switches are broadcast in **every** status frame. Nothing has to be asked for them. The bit layout started as the `dsan-py` / [Depili](https://gitlab.com/Depili/limitimer) reading; three of the switches were then **confirmed on the bench on 2026-11-19** by moving one switch at a time.

| DIP | Meaning | Bit | Status |
|---|---|---|---|
| 1 | Mode | — | not seen; byte 3 bit 0 was set in every direct capture |
| 2 | Session (P4) MM:SS, else HH:MM | byte 3 `& 0x02` | unconfirmed, never seen to move |
| 3 | P1-3 MM:SS, else HH:MM | byte 3 `& 0x04` | unconfirmed, never seen to move |
| 4 | Count **down**, else count up | byte 3 `& 0x08` | **confirmed** |
| 5 | **Continue** past zero, else stop at zero | byte 3 `& 0x10` | **confirmed** |
| 6 | Beep loud, else quiet | byte 3 `& 0x20` | **confirmed** |
| 7+8 | Sound: 0 none, 1 buzz, 2 ring, 3 chime | byte 3 `& 0x40` LSB, byte 2 `& 0x01` MSB | unconfirmed |
| 9 | Permit changes, else locked | byte 2 `& 0x20` | **doubtful**: byte 2 was `0x20` in every direct capture |
| 10 | RF | — | not seen |

**A set bit means the switch is ON.** The 2026-11-19 run, all wired straight from the Limitimer:

| Capture | Switches | Bytes |
|---|---|---|
| `L-USB` baseline | all on | `20 3F` |
| `L-USB DIP-6-OFF` | 6 off | `20 1F` |
| `L-USB DIP-56-OFF` | 5, 6 off | `20 0F` |
| `L-USB DIP-4-5-6-OFF` | 4, 5, 6 off | `20 07` |

Each switch cleared exactly its own bit and nothing else. **The switches are read live**: DIP 4 was moved without a power cycle and the byte followed immediately.

**Byte 2 is not what we thought.** It was `0x20` in every capture taken straight from the Limitimer (2026-10-04 and all four on 2026-11-19), so nothing in it has ever been seen to change. "DIP 9 = `0x20`" is therefore unproven, and the value looks more like a fixed marker for the source device. The 2026-10-22 and 2026-11-19 through-the-display captures are the only ones with other values (`0x1F`, `0x1E`) - see below.

## The large display regenerates the frame

Wiring the adapter **after** a large display (Limitimer → display → RS-485) does **not** give you the Limitimer's bus. The display is an active repeater with its own output, and what it sends differs:

| | Straight from the Limitimer | Through the display |
|---|---|---|
| Status frame interval | 180 ms | **100 ms** |
| Ticker (byte 4) per frame | +2 (sometimes +1) | **+1, every tick** |
| 6-byte heartbeat | 1 per status frame | **none at all** |
| Byte 2 | `20` | **`1E`** (`1F` on 2026-10-22) |
| Byte 3 | `3F` | **`0E`** |
| Program times, running flags | live | live, identical |
| CRC | valid | valid (recomputed) |

The clincher: on 2026-11-19 the two baselines were captured 2.5 minutes apart with **P1 running the whole time** - it reads 0 s elapsed at 14:57:13 in the first and 149 s at 14:59:42 in the second, exactly the wall-clock gap. The timer was never powered down and no switch was touched, yet the config bytes changed. They are the display's own.

So the config bytes are the **Limitimer's** only on a direct connection. The heartbeat is the tell: it is only ever present on a direct feed, which is what `timer.follow_dip` keys on before following anything.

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
- Whether the Seconds-mode setting appears somewhere in the frame.
- DIP 1, 2, 3, 7, 8, 9 and 10: none of them has been seen to move. DIP 1 and 10 would be the quickest to settle, since the reading says they are not on the bus at all - flip one and nothing should change.
- What byte 2 actually is. `0x20` from the Limitimer, `0x1E`/`0x1F` from the display: a source marker rather than switches?
- What the display's own byte 3 means, and whether it ever mirrors the Limitimer's switches.

# PerfectCue RJ45 bus

- Pinout (confirmed on a real PerfectCue): 1/8 = +12 V, 3/6 = D+ (A), **4/5 = D- (B), 2/7 = GND**. B- and GND are swapped compared with the Limitimer. The XLR jack carries 1 = +12 V, 2 = GND, 3 = B (D-).
- Line settings are 19200 8N1. The cue light sends **one byte per button press**: `0x0F` Next, `0x1F` Previous, `0x2F` Blank (yellow off), `0x3F` Blank (yellow on).
- At rest both data lines sit near 0 V, with no fail-safe bias, so the transmitter only drives the line while it is sending.
- Source: Bitfocus Companion DSAN PerfectCue module documentation. That source also says that sending Enter, arrow keys or letters to a cue light in master mode flashes its LEDs. This app never transmits.
- Our first PerfectCue tests heard nothing because the adapter GND was on pin 1 (+12 V) instead of pins 2/7.
