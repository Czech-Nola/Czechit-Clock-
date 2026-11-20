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

The PRO-2000's own DIP switches are broadcast in **every** status frame. Nothing has to be asked for them.

The switch names and their ON/OFF meanings below are **DSAN's own**, from the label on the back of the unit (photographed 2026-11-19). The block has **twelve** switches, not ten.

| DIP | DSAN's label | Bit | Status |
|---|---|---|---|
| 1 | SLAVE-MASTER: Master (ON) | byte 3 `& 0x01` | agrees with the label, not flip-tested |
| 2 | COUNTING PROGRAM 4: MM:SS (ON), HH:MM (OFF) | byte 3 `& 0x02` | agrees with the label, not flip-tested |
| 3 | COUNTING PROGRAMS 1,2,3: MM:SS (ON), HH:MM (OFF) | byte 3 `& 0x04` | agrees with the label, not flip-tested |
| 4 | COUNTING DIRECTION: Count Down (ON), Count Up (OFF) | byte 3 `& 0x08` | **confirmed** |
| 5 | COUNTING BEHAVIOR: Continue after zero (ON), else stop | byte 3 `& 0x10` | **confirmed** |
| 6 | SOUND VOLUME: High (ON) | byte 3 `& 0x20` | **confirmed** |
| 7+8 | SELECT BEEP SOUNDS | **the sound number**, not the switches: byte 3 `& 0x40` is the low bit, byte 2 `& 0x01` the high bit | **confirmed** |
| 9 | SETTINGS PERMISSION: allow time changes while the clock runs (ON) | byte 2 `& 0x20` | agrees with the label, not flip-tested |
| 10 | TRANSMITTER: No Signal (OFF) | — | **confirmed absent**: moving it changed nothing |
| 11+12 | WIRELESS COMMUNICATION (PRO-2000BT): channel | — | not on the bus |

**A set bit means the switch is ON** — except for 7+8. DSAN's table reads:

| DIP 7 | DIP 8 | Sound | Number in the frame |
|---|---|---|---|
| ON | ON | None | 0 |
| OFF | ON | Buzz | 1 |
| ON | OFF | Ring | 2 |
| OFF | OFF | Chime | 3 |

so the frame carries the resulting **sound number**, which is why both switches ON reads as `0` rather than as two set bits. Moving **both to OFF** with everything else left on took `20 3F` to `21 7F` - both sound bits set, nothing else touched - which is 3, chime, exactly as the table says. That settles the mechanism, and it is the only bit of byte 2 ever seen to move.

**A set bit means the switch is ON.** The 2026-11-19 run, all wired straight from the Limitimer:

| Capture | Switches | Bytes |
|---|---|---|
| `L-USB` baseline | all on | `20 3F` |
| `L-USB DIP-6-OFF` | 6 off | `20 1F` |
| `L-USB DIP-56-OFF` | 5, 6 off | `20 0F` |
| `L-USB DIP-4-5-6-OFF` | 4, 5, 6 off | `20 07` |

| `L-USB DIP-4-5-6-10-OFF` | 4, 5, 6, 10 off | `20 07` (unchanged) |
| `L-USB DIP-7-8-OFF` | 7, 8 off, rest on | `21 7F` (both sound bits set) |

Each switch cleared exactly its own bit and nothing else. **The switches are read live**: DIP 4 was moved without a power cycle and the byte followed immediately. **DIP 10 is the negative control**: moving it changed nothing at all, as the label's "TRANSMITTER" function and the absence of any spare bit both predict.

The remaining switches - 1, 2, 3 and 9 - have never been moved, but every one of their bits agrees with the photographed switch positions: 1 ON (master), 2 and 3 ON (MM:SS), 9 ON (changes allowed). That is corroboration, not proof.

**Byte 2** is `0x20` with these switch positions: bit 5 set, which is DIP 9 ON, matching the photo, and the sound's high bit clear. Only that sound bit has been seen to move (`0x21` with DIP 7 and 8 off), so the byte does carry switch data rather than being a fixed marker, but bit 5 itself has never moved. The through-the-display captures are the only ones with other values (`0x1F`, `0x1E`) - see below.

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

Read with the table above, the display announces itself as a **slave** (byte 3 bit 0 clear) while the Limitimer is the **master** (bit set) - which is exactly what DSAN's DIP 1, "one timer must be master", describes. Its byte 3 also reads stop-at-zero and low volume where the timer read continue and high, so it is a separate set of settings, not a copy.

**Proved on 2026-11-20 with the display alone** - the Limitimer unplugged entirely. The display still transmits: 214 CRC-valid status frames in 21 s, one every 100 ms, the ticker stepping by one, no heartbeat, and the config bytes `1E 0E`, byte for byte the same as when the timer was attached. So those bytes are the display's own, not anything passed through from the timer.

### What the display puts in the program fields when no timer is attached

All four program blocks held the same value, 931, for the whole capture, with nothing running. That is not a stale program time: **it is the display's own time-of-day clock**. The ASL4-ND3's switch 9 is CLOCK ENABLE, "display clock when timer is off", and the display was indeed showing 15:31.

931 renders as `15:31` whether it is read as minutes (15 h 31) or as seconds (15 min 31), because 931 = 15x60 + 31 either way, so the digits come out the same however the field is scaled. The value held steady across the 13:24:40 - 13:25:01 capture, which a clock ticking once a minute can easily do.

So downstream of a display with the timer off, this app shows a static `15:31` - digits that match what the display itself is showing, but a wall clock, not a countdown. The frames stay well-formed and the CRC stays valid, so **an app listening downstream of a display cannot tell a dead timer from a live one by the data alone**. Only the heartbeat distinguishes the real thing.

### The display's own switches

From the label on an ASL4-ND3 (`*` = DSAN's default):

| Switch | ASL4-ND3 label |
|---|---|
| 1, 2, 3, 4 | DISPLAY PROGRAMS: show program 1-4, ON* / OFF each |
| 5 | COUNT BEHAVIOUR: *count past 0:00 / stop at 0:00 |
| 6 | CLOCK: *12 hour / 24 hour |
| 7, 8 | N/A |
| 9 | CLOCK ENABLE: display clock when timer is off / display blank when timer is off |
| 10 | turn the PRO-2000BT wireless transceiver on/off |
| 11+12 | Bluetooth channel, matched with 11+12 on the timer |

This is a **different set of switches from the timer's** - programs, clock format and Bluetooth, against the timer's direction, sound and permission. So the display's `1E 0E` cannot be read with the timer's table at all, and the readings it appears to give there ("stop at zero", "low volume") are meaningless coincidences of the bit positions. Which bit of `1E 0E` is which display switch is unknown; it would take the same one-at-a-time flip test on the display to find out.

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
- DIP 1, 2, 3 and 9 have never been moved. Their bits match the label and the photographed switch positions, but a flip test would make them certain.
- Bits 1-4 of byte 2, which are set only in the display's frames (`0x1E`, `0x1F`) and never in the Limitimer's (`0x20`). A device type or address?
- What the rest of the display's byte 3 means.

# PerfectCue RJ45 bus

- Pinout (confirmed on a real PerfectCue): 1/8 = +12 V, 3/6 = D+ (A), **4/5 = D- (B), 2/7 = GND**. B- and GND are swapped compared with the Limitimer. The XLR jack carries 1 = +12 V, 2 = GND, 3 = B (D-).
- Line settings are 19200 8N1. The cue light sends **one byte per button press**: `0x0F` Next, `0x1F` Previous, `0x2F` Blank (yellow off), `0x3F` Blank (yellow on).
- At rest both data lines sit near 0 V, with no fail-safe bias, so the transmitter only drives the line while it is sending.
- Source: Bitfocus Companion DSAN PerfectCue module documentation. That source also says that sending Enter, arrow keys or letters to a cue light in master mode flashes its LEDs. This app never transmits.
- Our first PerfectCue tests heard nothing because the adapter GND was on pin 1 (+12 V) instead of pins 2/7.
