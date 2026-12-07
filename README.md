# Czechit Clock

A Windows (and macOS) program that reads a **DSAN Limitimer** speaker timer and a **DSAN PerfectCue** cue light over RS-485, then shows a full-screen presenter clock and slide-advance indicator on any display output, such as the PC's HDMI port into a confidence monitor, switcher or LED processor. A built-in web page lets you control it and send messages to the presenter from a phone or laptop.

Czechit Clock is an independent project by Czechit Productions LLC. It is not made, endorsed or supported by DSAN Corp. "Limitimer" and "PerfectCue" are DSAN's names for their products.

![](shot.png)

## 1. Hardware

The recommended setup reads the RJ45 signal-light bus **directly**, with one cheap USB-RS485 adapter per device:

```
Limitimer  (RJ45 signal-light jack) --Cat5 / breakout--> Waveshare USB-RS485 --> PC  COMx
PerfectCue (RJ45)                   --Cat5 / breakout--> Waveshare USB-RS485 --> PC  COMy   (optional)
```

| Item | Qty | Notes |
|---|---|---|
| Waveshare industrial USB to RS485 (CH343G) | 1-2 | One for the Limitimer, one for the PerfectCue. Shows up as *USB-Enhanced-SERIAL CH343*. |
| RJ45 screw-terminal breakout + short Cat5 patch | 1-2 | |
| Windows PC with HDMI (e.g. Intel NUC) | 1 | Any hardware from the last 10 years is fast enough. |

**Wiring.** Pins 1 and 8 carry **+12 V. Never connect them to the adapter.**

| RJ45 pin | Limitimer PRO-2000 | PerfectCue |
|---|---|---|
| 3 and 6 | A+ | A+ |
| 2 and 7 | B- | GND |
| 4 and 5 | GND | B- |
| 1 and 8 | +12 V, **not connected** | +12 V, **not connected** |

Both run at **19200 8N1**. The Waveshare's RXD LED should flicker; if it is lit steadily, A and B are swapped. Full protocol details are in `LIMITIMER_RJ45_PROTOCOL.md`.

**Alternatives:**
- DSAN's **TP-2000X** touch-panel adapters convert the bus to a documented ASCII protocol (9600 8N1) over RS-232. The clock still reads that (section 5), but you don't need them any more.
- The **PRO-2000RM** rackmount Limitimer has the same ASCII protocol on its own RS-232 port.
- The PerfectCue can also be read as a **USB keyboard** with no adapter at all (section 8).

## 2. Build (once, on any Windows PC)

1. Install Python 3.10 or newer (3.14 works) from python.org and tick **Add python.exe to PATH**.
2. Double-click `build_exe.bat`.
3. Copy the whole **`dist\CzechitClock`** folder to the show PC. You don't need Python on the show PC.

The build is a **folder**, not a single .exe: `CzechitClock.exe`, `CzechitClockConsole.exe` and `RS485Capture.exe` share the `_internal` folder next to them, and `config.json` lives in the same folder. Single-file builds unpack themselves on every start, which antivirus often mistakes for malware; the folder build avoids most of those false alarms and starts faster. Rebuilding keeps your `config.json` and window position. If you had the older single-file build, its `dist\config.json` is carried into the new folder on the first build.

**GitHub build:** Actions → **Build Czechit Clock** → **Run workflow**, then download **Czechit_Clock_windows** under *Artifacts*. Its `config.json` has the default settings, so keep your own when you update the show PC.

**If Windows Defender still flags it:** Windows Security → Protection history → **Allow on device**, or add the program folder as an exclusion. You can also report the file to Microsoft as a false positive at microsoft.com/wdsi/filesubmission.

To run without building: `pip install -r requirements.txt` (this installs pygame-ce, the maintained fork of pygame, which has packages for current Python versions), then `python czechit_clock.py`.

## 3. Set up

1. Plug in the USB adapters and start `CzechitClock.exe`. If a configured COM port isn't found, a message at the bottom of the screen tells you.
2. Press **S** (or **F2**, or **right-click**) to open **Settings**. Every setting there is a **dropdown**: click it (or press **Space** on it) and the whole list opens, with a dot next to the one in use. Click an entry, or move with Up/Down and press **Enter**, to choose it; **Esc** closes the list without changing anything. Up/Down moves between rows, the mouse wheel scrolls, and Left/Right still step through a row's values without opening the list.
   - **Limitimer port / PerfectCue port:** the list holds every COM port Windows can see, each with its description, such as *USB-Enhanced-SERIAL CH343* for the Waveshare or *USB Serial Port* for an FTDI or DSAN KES-485 cable, plus **OFF** for a device you aren't using.
   - Next to each port, a status shows **RECEIVING DATA** (green), **open, no data yet** (yellow), or an error such as *not found* or *in use by another program*.
   - Plugged in an adapter after opening the panel? Press **R** to rescan.
   - **Baud** (9600 for the DSAN ASCII protocol), **PerfectCue buttons**, **BLANK button**, **Background**, **Traffic lights**, **Progress bar**, **Stop at zero**, **No timer data**, **On-screen text**, **Start in** (window or fullscreen), **Display** and **Web port** are set here too, each from its own list.
   - **SAVE (Enter)** applies the changes immediately, without a restart, and writes them to `config.json`. **CANCEL (Esc)** throws them away.
3. To see the raw data, run `CzechitClockConsole.exe --sniff COM5`, or press **D** in the clock for the debug overlay.
4. Test without hardware by running `CzechitClock.exe --sim`.
5. For a set-and-forget box, put a shortcut to `CzechitClock.exe` in `shell:startup` and turn on Windows auto-login.

You can still edit `config.json` by hand. `CzechitClockConsole.exe --list-ports` prints every COM port with its hardware ID.

## 4. What the screen shows

- **Main time** (remaining, elapsed or time of day). Its color follows the Limitimer's green/yellow/red lights. It turns grey with **TIMER SIGNAL LOST** if data stops for 3 seconds.
- **Program / Session** that is selected on the Limitimer.
- **BACK / BLANK / NEXT** tiles that light when the PerfectCue fires. BLANK is half width and optional, and stays lit until blank is turned off.
- A **yellow border flash** when the Limitimer sends BEEP.

### Window or fullscreen

- **The default is a normal window.** You can drag it by the title bar, resize it, minimize it and maximize it like any other window. It reopens where you left it; the position and size are saved in `window_state.json` next to the program. If that monitor is gone, it reopens centered.
- **Choose the startup mode** with `"mode": "window"` or `"mode": "fullscreen"` in `config.json`, or override it with `CzechitClock.exe --window` / `--fullscreen`.
- **Switch while running** with **F11**, **Alt+Enter** or a **double-click**. **Esc** leaves fullscreen and never quits.
- **Window mode:** the window can be resized and dragged to any monitor. The clock scales to fit. Switching to fullscreen and back returns it to the same place and size.
- **Fullscreen mode:** by default this is a *borderless* window covering the whole display set by `display.index`. It doesn't flicker or change the display mode when you switch. It stays on top of other windows on that output (`topmost_when_fullscreen`). Set `exclusive_fullscreen: true` if you want classic fullscreen instead.
- **F10** moves the clock to the next display.
- **Always on top** in window mode: set `always_on_top: true`. This is handy for a small clock in the corner of an operator screen.

**Keys:** `S` / `F2` / right-click opens Settings · `F11`/`Alt+Enter`/double-click switches window and fullscreen · `Esc` leaves fullscreen · `F10` next display · `Ctrl+Q` quit · `H` key hints · `D` debug overlay (port status, last raw messages, checksum errors) · `M` changes the main field · `K` background colour · `L` traffic lights on/off · `Z` stop at zero on/off · `P` PerfectCue on/off · `G` progress bar on/off · `[` / `]` PerfectCue buttons smaller / bigger · `T` all on-screen text on/off. The web control address is shown in the hint bar (press `H`).

### Traffic lights, overtime and chroma key

- **Traffic lights:** a red, yellow and green lamp column mirrors the lights on the DSAN controller exactly. Each lamp lights when the Limitimer sends it on and goes dark when the Limitimer sends it off, so blink mode is mirrored too. Put it on the `right` or `left` with `traffic_lights_position`, or press **L** to show or hide it.
- **Stop at zero:** with `stop_at_zero: true`, the main clock holds **00:00** in red and a small red **OVER** box keeps counting, for example `-01:23`. With it set to `false`, the main clock itself counts `-01:23`. Press **Z** to switch.
  - If the Limitimer holds 00:00 when time runs out, the clock times the overtime itself, starting from the moment 00:00 arrived. If the Limitimer sends its own overtime value, either negative or counting back up with the red light on, that value is used instead. **D** (debug) shows which method is active.
- **Sum-Up** on a Limitimer is the *warning time*, when the yellow light comes on. It is shown as "SUM-UP AT". **Elapsed** is calculated as total time minus remaining time, plus any overtime.
- **Chroma key background:** set `colors.background` in the config, or press **K** to cycle through black, chroma green (0,177,64), chroma blue (0,71,187) and magenta. Set `panel_backgrounds: false` to remove the dark tiles.
  - **Use chroma blue or magenta if you show the green light or the green NEXT tile.** A green key can remove them. You can also change `colors.green` to a shade your keyer ignores.
  - Lamp glow is turned off automatically on any background other than black, so there's no colored halo for the keyer to catch.

## 5. Protocol reference (DSAN ASCII API)

Frame: `>` BODY `space` CK `CR`. CK is the low byte of the sum of the BODY bytes plus 0x20, written as 2 hex digits.

- **Limitimer to PC:** `RTSTR=mm:ss` (remaining), `TTSTR=` (total), `STSTR=` (sum-up/elapsed), sent at about 4 Hz. Also `GRN/YEL/RED LEDON|LEDOF`, `P1/P2/P3/SES LEDON|LEDDM|LEDOF`, `BKLED..`, `BPLED..`, `SMON/SMOF`, `BEEP`.
- **PerfectCue to PC:** `FRWLEDON/OF`, `RVSLEDON/OF`, `BLKLEDON/OF`. Forward and back turn off by themselves after about 1.4 s.

Sources: DSAN *Touch Panel Integration – Timers* and *– Cue Lights* PDFs, dsan.com/touch-panel-interface.

**Checksums:** the parser accepts messages with or without a checksum. It counts mismatches in the debug overlay. Set `strict_checksum: true` to drop those messages instead. Leave it off until you've watched some real data.

## 6. RJ45 direct: setup

1. Wire the Waveshare as in section 1.
2. In **Settings** (press S), choose the Waveshare COM port for **Limitimer port** and set **Limitimer baud** to **19200**. Save.
3. The status should change to **RECEIVING DATA**, and the debug overlay (press D) shows `open (RJ45 direct)`.

The protocol is detected automatically. A port carrying TP-2000X text (9600) still works the same way.

**Test without hardware** by replaying one of the included captures:
```
CzechitClockConsole.exe --replay samples\pro2000_capture_2026-10-04.txt --window
```
Add `--replay-speed 4` to play it back faster.

With RJ45 direct, the clock shows:
- the selected program (P1, P2, P3 or Session) and whether it is running
- total, sum-up and remaining time
- overtime, as the Limitimer itself counts past zero
- green, yellow and red lights, worked out from the times exactly as the Limitimer does
- Beep, which flashes the border when the light changes
- Blink, which makes the red lamp flash at time-out

## 7. Capture tool (RS485Capture)

`RS485Capture.exe` records the raw bus so new Limitimer firmware or settings can be decoded. It only listens and never transmits.

```
RS485Capture.exe                        # interactive: pick the port, scan or capture
RS485Capture.exe COM5 --baud 19200      # records packets to capture_*.txt
```
While capturing, type what you are doing and press Enter (for example `start 2:00`, `stop`, `program 2`). Each note is written into the log next to the bytes.

The baud scan's scoring is a guess. On a PRO-2000 the right answer is **19200 8N1** even when the scan ranks something else first.

## 8. PerfectCue

### RJ45 direct (recommended, same Waveshare adapter as the Limitimer)
The PerfectCue RJ45 runs at **19200 8N1**, but its **B- and GND are swapped compared with the Limitimer**. It sends **one byte per button press**:

| Byte | Meaning |
|---|---|
| `0F` | NEXT (green) |
| `1F` | BACK (red) |
| `2F` | BLANK, yellow light off |
| `3F` | BLANK, yellow light on |

Source: the Bitfocus Companion DSAN PerfectCue module documentation.

Wiring, with the second Waveshare on the cue light's RJ45:

| PerfectCue RJ45 | Waveshare |
|---|---|
| 3 and 6 | A+ |
| 4 and 5 | B- |
| 2 and 7 | GND |
| 1 / 8 (+12 V) | **never connect** |

In **Settings**, set **PerfectCue** to ON, choose the second Waveshare's COM port for **PerfectCue port**, and set **PerfectCue baud** to **19200**. The clock recognises the bytes by itself. 9600 is used only for DSAN's TP-2000X-PC text adapter.

**BLANK:** some cue lights send only `3F` on every BLANK press. The PerfectCue tested on 2026-10-13 did this. Others alternate between `3F` and `2F`. With `"blank_mode": "auto"` (the default), the clock follows `2F`/`3F` once it has seen a `2F`. Until then, each press switches BLANK on and off. You can force a behavior with `"follow"` or `"toggle"`.

**Confirmed** on a real PerfectCue: 3/6 to A+, 4/5 to B-, 2/7 to GND, 19200 8N1. Presses arrive as single bytes `0F` (NEXT), `1F` (BACK) and `3F` (BLANK).

### USB keystrokes (no adapter needed)
1. The PerfectCue has **two USB ports** and can drive two computers at once. Connect one to the presentation computer and the **other to the clock PC**.
2. It shows up as an ordinary keyboard and sends **Right Arrow** (NEXT), **Left Arrow** (BACK) and **B** (BLANK). The clock lights the matching tile.
3. That works while the clock window has focus, which is normal on a dedicated clock PC. To catch the keys even when another program is in front, set `"cue_keys": {"global": true}` in `config.json` (Windows). The keys still reach the other program.
4. Leave the serial PerfectCue input off (`"cue": {"enabled": false}`, or **PerfectCue port = OFF** in Settings).

**Tip:** if the clock PC also runs software that responds to arrow keys, use DSAN's CueLightProgrammer to set that USB port to unused keys such as F13, F14 and F15. Then put the same names in `cue_keys`, for example `"forward": ["f13"]`.

Note: BLANK switches on and off with each B press, the same way PowerPoint's black screen does. If the clock starts out of step, press B once more.

### Timer only (no PerfectCue)

To use the clock without a PerfectCue, turn the PerfectCue off. You can do this in three ways:
- In **Settings** (S), set **PerfectCue** to **OFF (timer only)**. This setting is saved.
- In `config.json`, set `"perfectcue": {"enabled": false}`.
- Press **P** to switch it live for the current session. This is not saved.

With it off, the BACK / BLANK / NEXT panel disappears and the clock and lights use that space. PerfectCue USB keys and the PerfectCue COM port are also ignored.

### PerfectCue button size

The BACK / BLANK / NEXT buttons can be scaled from **50 %** to **250 %** of their normal size. The clock gives up or takes the space it needs, and the labels shrink automatically if a tile gets too narrow. The panel never takes more than 45 % of the screen height.
- **`[` / `]` keys:** smaller / bigger, live.
- **Settings (S) → PerfectCue buttons**, saved to `config.json`.
- **Web page → Display → PerfectCue button size** slider, live, and remembered.
- **`config.json`:** `display.cue_panel_scale` (1.0 = normal).

**BLANK button:** BLANK sits between BACK and NEXT at **half their width**. If you don't use blank, hide it and BACK and NEXT each take half the panel. Switch it in **Settings (S) → BLANK button**, on the web page under **Display → BLANK button**, or with `display.show_blank` in `config.json`.

### Progress bar

A bar under the clock shows how far the talk has gone:
- **Green** covers the time before the sum-up point, and **yellow** covers the sum-up period. Both are sized from the Limitimer's own total and sum-up times, so they line up with when the lights change.
- **The red end** fills as overtime builds. By default its length equals 15% of the total time; change that with `progress_overtime_scale`.
- **The bar fills in full color** as time passes, and a **white marker** shows the current position. The marker blinks once overtime runs past the end of the bar.

Turn the bar on or off in **Settings**, with `"progress_bar"` in `config.json`, or live with the **G** key. It's hidden when the main display is set to time of day.

## Mac version

The same code runs on macOS. A Mac app has to be built on a Mac (or on GitHub's Macs, see below). It can't be produced from Windows.

### Build it on your Mac
1. Install Python 3.10 or newer from python.org.
2. In Terminal, run `bash build_mac.sh` from this folder.
3. The `dist` folder then contains:
   - **Czechit Clock.app**: the clock. Drag it to Applications.
   - **CzechitClockConsole**: the same program for Terminal (`./CzechitClockConsole --list-ports`, `--replay samples/...`).
   - **RS485Capture**: the bus capture tool. Double-click it to open it in Terminal.

The app is built for the Mac you build on: Apple Silicon or Intel.

### Or let GitHub build it, with no Mac needed
Put this folder in a GitHub repository. Then open **Actions → Build Czechit Clock → Run workflow**. A few minutes later, download the **Windows**, **Mac Apple Silicon** and **Mac Intel** builds under *Artifacts*. The workflow is in `.github/workflows/build.yml`.

### Mac notes
- **Settings file:** the app keeps `config.json`, its log and its window position in `~/Library/Application Support/Czechit Clock/`. The first launch creates the folder from the defaults.
- **Serial ports** are named like `/dev/cu.usbserial-110` or `/dev/cu.wchusbserial110` instead of COM numbers. Pick them in **Settings** (S) as on Windows. If the Waveshare (CH343) doesn't show up, install WCH's macOS driver (`CH34xSER_MAC`) from wch-ic.com.
- **First launch:** self-built apps aren't signed by Apple. The build script clears the download-quarantine flag. If macOS still blocks the app, right-click it and choose **Open** once.
- **Quitting:** **Cmd+Q** works as well as Ctrl+Q. Fullscreen uses macOS's own fullscreen, so the menu bar and Dock stay hidden.
- **PerfectCue USB keys:** these work while the clock window has focus. The `"global"` option (catching keys when another app is in front) is Windows-only.

## Web control and presenter messages

The clock runs a small web page, so you can control it from any **phone, tablet or laptop on the same network**.

1. When the clock starts, the key-hint bar and the Settings panel show its address, for example `http://192.168.1.50:8080`.
2. Open that address in any browser. The page offers:
   - **Live:** the main window itself, mirrored. The clock works out what it is drawing and pushes it to the page as it happens, so the countdown, the time of day, the traffic lights, the progress bar, the NEXT / BACK / BLANK flashes and presenter messages appear here at the same moment they appear on screen. The preview uses the same layout, colours and window shape as the output, so what you see is what the room sees.
   - **Message to presenter:** type a message or tap a preset; pick a color; choose to show it until cleared or for 10 s, 30 s or 1 min; and optionally make it **flash** or fill the **full screen**. Then **Send**, and **Clear** when done. A normal message appears in a band above the clock and the clock keeps running underneath it. **Full screen** replaces the clock until you clear it.
   - **Display:** traffic lights, progress bar, stop at zero, PerfectCue, clock when no data, fullscreen, main display (remaining, elapsed or time of day), background color, and which output to use.
   - **Inputs:** Limitimer and PerfectCue port and baud, and port rescan.
   - **This web page:** the **web port** (see below).
3. Changes apply immediately.

**Remembered settings:** the clock saves its settings to `config.json` by itself, about a second after any change and again when it closes. So it always opens the way it was last left: background, every toggle, text items, main display, PerfectCue button size, fullscreen and output, ports and baud, Limitimer mode and web port. It doesn't matter whether the change came from the web page, the Settings panel (S) or a key on the clock (L, G, Z, M, K, T, P, [ ]). Start-up flags (`--fullscreen`, `--windowed`, `--display`, `--web-port`) apply to that run only and aren't saved. Runs with `--sim` or `--replay` never write `config.json`.

**How it keeps up:** the page holds an event stream open (server-sent events) and the clock pushes each change down it, so nothing waits for the next poll. If a browser or network can't keep a stream open, the page falls back to polling on its own and the header says `polling` instead of `live`.

To change the message presets, edit `display.message_presets` in `config.json`.

### Web port

The page is on **8080** unless you change it. Three ways to change it, all of which take effect at once:

- **Settings (S) → Web port:** pick one from the list, or just type the number you want. **SAVE** restarts the web server on it. If the port is already taken by something else, Settings says so and keeps the old one.
- **Web page → This web page → Web port:** type a port and press **Change port**. The clock moves its server and the page follows itself to the new address.
- **`config.json`:** `web.port`. Changing it anywhere writes it here.

The new address is shown in the hint bar (`H`), in the Settings panel and on the web page. `--web-port 9000` on the command line overrides the config for one run.

**Security:** the page is open to anyone on the same network. To require a login, set `"web": {"password": "something"}` (any user name works). To switch the page off, set `web.enabled: false` or start with `--no-web`.

**Firewall:** if the clock PC answers ping but the page won't load from another device, Windows Firewall is blocking port 8080. `build_exe.bat` offers to add the rule for you. To add it by hand, open Command Prompt **as administrator** and run:
```
netsh advfirewall firewall add rule name="Czechit Clock web" dir=in action=allow protocol=TCP localport=8080 profile=any
```
The rule is for the port, not the .exe, so it keeps working after you rebuild. Change `8080` if you changed `web.port`. Always type `http://` in front of the address.

## Following the Limitimer's DIP switches

On an **RJ45 direct** connection the Limitimer broadcasts its own DIP switch settings in every status frame, so the clock can match the timer instead of being set up twice. Turn it on with `"timer": {"follow_dip": true}` in `config.json`:

- **DIP 4** (count down / count up) sets the main field to **Remaining** or **Elapsed**.
- **DIP 5** (stop at zero / continue) sets **Stop at zero**.

Both are confirmed from bench captures: each switch clears exactly its own bit, and the Limitimer re-reads them live, with no power cycle.

It is edge-triggered: the clock follows a switch when it *moves*, so the `M` and `Z` keys, Settings and the web page still have the last word until it moves again. A change raises a toast saying what it followed.

**Plug the adapter into the Limitimer, not into a large display.** A display between the timer and the adapter is an active repeater: it regenerates the status frame with its **own** config bytes, so the switches you would be following are the display's. Captured with the timer unplugged altogether, the display keeps sending the same bytes, which settles whose they are. The clock spots this - only a direct feed carries the Limitimer's 6-byte heartbeat - and refuses to follow anything without it, saying so in the debug overlay and on the web page.

There is a second reason to wire to the timer: a display with **no** timer feeding it still sends perfectly valid frames. DSAN's displays have a "display clock when timer is off" switch of their own, and when it is on they put their **time of day** into the program fields. Downstream of a display, a dead or unplugged timer therefore looks like a timer frozen at some plausible value, instead of raising "no timer data".

**It is off by default on purpose.** Every switch has now been moved one at a time (see `LIMITIMER_RJ45_PROTOCOL.md`): DIP 2-9 each have their own bit, and DIP 10-12 aren't on the bus. **DIP 1 isn't in the bytes either.** A timer with DIP 1 OFF (Secondary) simply stops sending, so the clock reads DIP 1 from the line instead: a timer that sends polls and status frames is the Primary, and a Secondary shows up only when someone presses one of its buttons. Whatever the setting, the reading is always shown: press **D** for the debug overlay, which prints the raw bytes, where they came from and what they decode to. The web page shows the same under the preview. Check it against the switches on your own timer before trusting it to run a show.

This needs the RJ45 direct wiring: a TP-2000X adapter speaks the ASCII protocol, which doesn't carry the switches, and the overlay then says so.

## Controlling the Limitimer: Secondary and Primary modes

Besides reading the Limitimer, the clock can drive it. Pick the mode in **Settings (S) → Limitimer mode**, on the web page under **Limitimer control**, or with `timer.role` in `config.json`. All three need the RJ45 direct wiring (19200).

| Mode | What the PC does |
|---|---|
| **Listen only** (default) | Reads the timer, as before. Never sends anything. |
| **Secondary** | Acts like a second PRO-2000 set to Secondary (DIP 1 OFF). The buttons on the web page are sent to the Primary PRO on the line. |
| **Primary** | **The PC is the timer.** It counts the four programs and sends the frames that the displays follow. A real PRO set to Secondary can still be used as the button panel. |

**Web page buttons:** P1-P4, Start/Stop, Sum-up ±1:00, Repeat, Set Seconds, Blink, Beep and Clear (Clear asks first). They do exactly what the same buttons on the PRO do. The line under them says what happened to the last press.

**Total time field:** type the selected program's set time and press Enter or Set: `5` = 5:00, `5:30`, `1:05:00` (up to 4:33:03). As the Primary, the PC sets it at once. As a Secondary it can only press buttons, so it presses Total ±1:00 until it is within 0:30, then Set Seconds and ±0:01, reading the PRO's frame after each press. A long change takes a while (about a third of a second per press); any button pressed on the page meanwhile stops it. With DIP 9 OFF it refuses while the timer runs, as the PRO would.

**Secondary mode.** Wire the adapter to the Primary PRO's line, the same as for reading it. Each press goes out right after the Primary's poll, when the line is quiet. The clock then watches the next status frames and sends the press again (up to 3 tries) **only if nothing changed**, so a lost press gets retried but a Start/Stop that worked is never undone. If a press still doesn't take, the page says "NOT taken". A display's output jack has no poll and can't be sent to, and the page says so.

**Primary mode.** Unplug the PRO, or set its **DIP 1 OFF** so it becomes a Secondary. The PC sends a poll and a status frame every 90 ms, like a PRO, and obeys a Secondary PRO's buttons. If another Primary is talking on the same line, the clock shows **ANOTHER PRIMARY ON THE LINE**. The four programs (set time, sum-up, Blink/Beep) and the selected program live on the PC; a Secondary PRO only recalls and changes them with its buttons, and its own stored times are never used. They are written to `config.json` (`timer.primary_programs`) by themselves half a second after any change, and on exit, so a restart comes back with them; no other setting is saved that way. Elapsed time and running are not kept: after a restart every program is stopped at 0 elapsed. `timer.primary_dips` sets the DIP bytes the PC sends (default `20 3F`, all switches ON: count down, MM:SS). The display still decides stop/continue at zero with its own DIP 5.

The two-way wiring is the same as for reading: A+, B- and GND only, and never pins 1 and 8. **Try it on the bench before a show.** The protocol was proven on 2026-12-02/05 with a PRO-2000, a DSAN display and a test sender, but these two modes are new in the clock itself.

## Time of day when there's no timer data

If no Limitimer data arrives, because the timer is unplugged, switched off or still connecting, the clock shows the **time of day** with a small "no timer data" note. It doesn't sit on a dead clock or a red warning. The countdown comes back as soon as data arrives. This is on by default. Switch it in Settings with **No timer data**, on the web page with **Clock when no data**, or with `display.idle_show_clock` in `config.json`.

## Less clutter: switch text items on and off

Each piece of text on the clock can be shown or hidden:

| Item | Where on screen |
|---|---|
| **Field label** | top left: TIME REMAINING / ELAPSED / TIME OF DAY |
| **Program** | top center: PROGRAM 1 … SESSION |
| **Time of day** | top right |
| **Total time**, **Sum-up**, **Elapsed** | the row under the clock |
| **Status notes** | "no timer data", "WAITING FOR TIMER" |

There are four ways to switch them:
- **Web page → Text on screen:** a switch for each item, plus **Minimal (clock only)** and **Show everything** buttons.
- **T key:** hides or shows all text at once. Each item's own setting is kept for when you switch back.
- **Settings (S) → On-screen text:** the same all-on/all-off switch.
- **`config.json`:** set `display.text` and `display.show_text`. Your choices are written here automatically.

When the whole top row (label, program and time of day) is off, the clock grows into that space.

## NEXT / BACK animation

- **Every press flashes, even quick repeats.** Each press restarts the tile with a short white flash, so two or three fast clicks show as two or three separate flashes.
- **The direction is visible.** **NEXT** fills in from left to right with chevrons sweeping right. **BACK** fills in from right to left with chevrons sweeping left. The tile then holds and fades out over `cue_flash_seconds` (1.4 s by default).
- **Turning it off:** `"cue_animation": false` gives the plain solid flash. The flash still restarts on every press.
- **Web preview:** the preview on the web page runs the same wipe, at the same speed, as the press arrives.

## Repository layout

| Path | What it is |
|---|---|
| `czechit_clock.py` | the clock (display, serial decoders, settings, web server) |
| `webui.py` | the web control page |
| `rs485_capture.py` | the RS485Capture tool |
| `config.json` | default settings, copied into `dist\CzechitClock` on the first build |
| `build_exe.bat` / `build_mac.sh` | local builds; `.github/workflows/build.yml` builds on GitHub |
| `LIMITIMER_RJ45_PROTOCOL.md` | the decoded Limitimer and PerfectCue bus formats |
| `samples/` | real PRO-2000 captures for `--replay`, plus pinout pictures |

## License

Copyright © 2026 Czechit Productions LLC. All rights reserved. See `LICENSE`.
