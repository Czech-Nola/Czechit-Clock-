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

The diagram also gives **19200 baud, 8 data bits, no parity, 1 stop bit**, which matches the decode. The line is half-duplex. The Primary PRO-2000 transmits; a Secondary PRO only sends a short message per button press. The app listens by default, and can also send as a Secondary or take the Primary's place (see *Second controller* and *The PC as the Primary* below).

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
| 1 | SLAVE-MASTER: Master (ON) | **not in the frame**: byte 3 bit 0 is 1 in every recording. With DIP 1 OFF the PRO stops sending altogether | **confirmed** 2026-12-02 |
| 2 | COUNTING PROGRAM 4: MM:SS (ON), HH:MM (OFF) | byte 3 `& 0x02` | **confirmed** 2026-12-02 |
| 3 | COUNTING PROGRAMS 1,2,3: MM:SS (ON), HH:MM (OFF) | byte 3 `& 0x04` | **confirmed** 2026-12-02 |
| 4 | COUNTING DIRECTION: Count Down (ON), Count Up (OFF) | byte 3 `& 0x08` | **confirmed** |
| 5 | COUNTING BEHAVIOR: Continue after zero (ON), else stop | byte 3 `& 0x10` | **confirmed** |
| 6 | SOUND VOLUME: High (ON) | byte 3 `& 0x20` | **confirmed** |
| 7+8 | SELECT BEEP SOUNDS | **the sound number**, not the switches: byte 3 `& 0x40` is the low bit, byte 2 `& 0x01` the high bit | **confirmed** |
| 9 | SETTINGS PERMISSION: allow time changes while the clock runs (ON) | byte 2 `& 0x20` | **confirmed** 2026-12-02 |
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

On 2026-12-02 all twelve switches were moved one at a time. DIP 2, 3 and 9 each cleared exactly their own bit. **DIP 1 changed nothing in the frame** (byte 3 bit 0 is 1 in every recording); instead, with DIP 1 OFF the PRO went completely silent - no poll, no status frame - for the 11 s until it was switched back ON. So DIP 1 is read from the line, not from the bytes: a PRO that sends polls and status frames is the Primary.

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

Byte 3 bit 0 is clear in the display's frames and set in the Limitimer's. That once looked like DIP 1 (master/slave), but the 2026-12-02 flip test showed DIP 1 is not in these bytes at all, so it is just another of the display's own bits. Its byte 3 also reads stop-at-zero and low volume where the timer read continue and high, so it is a separate set of settings, not a copy.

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
- What the Primary's 6-byte poll is for. The display doesn't need it, and a Secondary doesn't wait for it.
- The bytes that were 00 in every frame (block +2, +5, +8 and byte 50).
- Bits 1-4 of byte 2, which are set only in the display's frames (`0x1E`, `0x1F`) and never in the Limitimer's (`0x20`). A device type or address?
- What the rest of the display's byte 3 means.

## Second controller (Primary + Secondary)

Recorded 2026-12-05: Primary PRO (DIP 1 ON) -> Secondary PRO (DIP 1 OFF) -> USB adapter, buttons pressed on the Secondary only. DSAN's user guide: the Secondary "sends keystroke commands to control the Primary timer ... Count processing is always handled by the Primary timer."

The line carries the Primary's poll and status frames as usual, plus one 8-byte message per press from the Secondary:

```
81 30 PP KK 83 C1 C2 FF
```
- `PP` = program selected when the button was pressed, 0-3 (same as status byte 5)
- `KK` = button code
- `C1 C2` = CRC-16/MODBUS over `81 30 PP KK 83`, high byte first
- Example, Start/Stop on program 1: `81 30 00 08 83 7F 51 FF`

| Code | Button | Effect on the Primary's frame |
|---|---|---|
| `00` `01` `02` `03` | Program 4, 3, 2, 1 | selected program |
| `04` / `05` | Sum-up - / + | sum-up -1:00 / +1:00 |
| `06` / `07` | Total time - / + | set time -1:00 / +1:00 |
| `08` | Start/Stop | running bit |
| `09` | Repeat | stops and sets elapsed to 0; set time kept |
| `0A` / `0B` | Blink / Beep | status bits 02 / 04 |
| `0E` | Clear | set time 0:00 |
| `0F` | Set Seconds | set-seconds mode (08) with the 5..0 countdown |

Codes `0C`, `0D` and above `0F` were never seen. Every one in the table was seen acting on the Primary's frame within 50-150 ms.

**Timing and collisions.** The Secondary sends when the line looks quiet, 0-95 ms after a poll *or* a status frame. 3 of 27 presses landed on a status frame; that frame failed its CRC, the Primary ignored the press, and the Secondary did **not** resend it. The Primary acts on a press in its 2nd status frame after it (120-260 ms).

**The PC as a Secondary** (`timer.role = "secondary"`, proved 2026-12-05 with a PowerShell sender): a press sent at most 20 ms after the end of a poll, and only if nothing else has started on the line, went through 20 times out of 21. The app does the same, then watches the next 4 status frames and sends again (up to 3 tries) **only if the value did not change**. Start/Stop toggles, so a blind resend could undo a press that worked. A press that has nothing to change (Program 2 when P2 is already selected, Clear at 0:00) is sent once and not checked. Sending needs the Primary's line: a display's output jack has no poll, and the app refuses to send there.

## The PC as the Primary

`timer.role = "primary"`: the PC takes the Primary PRO's place. Proved 2026-12-02 for the display (it ran from PC frames alone with the PRO unplugged); the Secondary side follows from the 2026-12-05 recordings.

- Poll and status frame alternately, about 90 ms apart (one cycle about every 180 ms), like a PRO. The display falls back to its own time of day after **4-5 s** without a frame, so the sender never pauses that long.
- The PC counts the four programs itself and obeys a Secondary PRO's button messages with the effects in the table above. Repeat brings back the last set time after a Clear, as the PRO's Repeat does.
- Byte 4 ticks 0-9 every 100 ms; the display ignores it anyway.
- Bytes 2-3 are `timer.primary_dips` (default `20 3F` = all twelve switches ON). The display only takes MM:SS / HH:MM from them; it decides stop/continue at zero with its **own** DIP 5. DIP 9 (byte 2 `& 0x20`) is honoured: with it off, times can't be changed while running.
- Times go out as two bytes after a `00`, so 4:33:03 is the most the PC will send: the leading byte was `00` in every recording.
- There must be **no other Primary** on the line. If status frames that aren't the PC's own turn up, the app shows "ANOTHER PRIMARY ON THE LINE". Set that PRO's DIP 1 OFF to make it a Secondary.

# PerfectCue RJ45 bus

- Pinout (confirmed on a real PerfectCue): 1/8 = +12 V, 3/6 = D+ (A), **4/5 = D- (B), 2/7 = GND**. B- and GND are swapped compared with the Limitimer. The XLR jack carries 1 = +12 V, 2 = GND, 3 = B (D-).
- Line settings are 19200 8N1. The cue light sends **one byte per button press**: `0x0F` Next, `0x1F` Previous, `0x2F` Blank (yellow off), `0x3F` Blank (yellow on).
- At rest both data lines sit near 0 V, with no fail-safe bias, so the transmitter only drives the line while it is sending.
- Source: Bitfocus Companion DSAN PerfectCue module documentation. That source also says that sending Enter, arrow keys or letters to a cue light in master mode flashes its LEDs. This app never transmits on the PerfectCue line.
- Our first PerfectCue tests heard nothing because the adapter GND was on pin 1 (+12 V) instead of pins 2/7.
