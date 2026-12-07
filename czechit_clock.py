#!/usr/bin/env python3
"""
Czechit Clock
==========
Reads DSAN Limitimer (speaker timer) and PerfectCue (cue light) serial data and
draws a full-screen presenter clock + cue indicator on a chosen display/HDMI output.

Data path (documented DSAN ASCII API, 9600 8N1):
    Limitimer  --RJ45/RS-485--> TP-2000X-LT --DB9/RS-232--> USB-serial --> PC (COMx)
    PerfectCue --RJ45/RS-485--> TP-2000X-PC --DB9/RS-232--> USB-serial --> PC (COMy)

Message framing:  >BODY<SP>CK<CR>   CK = low byte of sum(BODY bytes + 0x20), 2 hex digits

Run:
    python czechit_clock.py                 # uses config.json
    python czechit_clock.py --sim           # built-in simulator, no hardware
    python czechit_clock.py --list-ports    # list COM ports
    python czechit_clock.py --sniff COM5    # hex/ascii dump of a port (for raw RS-485 exploration)

Window / fullscreen:
    python czechit_clock.py --window        # resizable window (drag to any monitor, resize freely)
    python czechit_clock.py --fullscreen    # fill the display set by display.index / --display N

Keys (on the clock window):
    F11, Alt+Enter or double-click   switch window <-> fullscreen
    Esc   leave fullscreen (never quits)     F10   move to next display
    Ctrl+Q quit   D debug overlay   M cycle main field   H show key hints
    K cycle background colour (black / chroma green / chroma blue / magenta)
    L show/hide traffic lights   Z toggle "stop at zero" (overtime box)
    P PerfectCue on/off (off = timer only: no cue panel, cue keys/port ignored)
    G progress bar on/off (green -> yellow -> red, sized from total and sum-up time)
    [ / ]  PerfectCue BACK / BLANK / NEXT buttons smaller / bigger (50 - 250 %)
    T all on-screen text on/off (pick individual items on the web page or in config "text")
    S / F2 / right-click   SETTINGS: pick COM ports, baud, background, display, web port (saved to config.json)
    Web control            http://<this PC>:8080  - live mirror of this window, every setting and presenter
                           messages, from a phone/tablet.  Port: Settings, the page itself, or web.port
    Right / Left / B       PerfectCue USB keystrokes: NEXT / BACK / BLANK (see "cue_keys" in config)
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import queue
import socket
import logging
import math
import os
import random
import re
import sys
import threading
import time
from collections import deque
from logging.handlers import RotatingFileHandler

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # simulator still works without pyserial
    serial = None
    list_ports = None

APP_NAME = "Czechit Clock"
VERSION = "1.16"


def _in_mac_bundle() -> bool:
    return sys.platform == "darwin" and getattr(sys, "frozen", False) and ".app/Contents/" in sys.executable


def app_dir() -> str:
    """Where config.json, the log and window_state.json live.

    Windows / scripts: next to the program.  Mac .app: ~/Library/Application Support/Czechit Clock
    (an app bundle must not write into itself)."""
    if _in_mac_bundle():
        d = os.path.join(os.path.expanduser("~/Library/Application Support"), APP_NAME)
        os.makedirs(d, exist_ok=True)
        return d
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def bundled_default_config():
    """config.json shipped inside a PyInstaller build (used to seed the Mac settings folder)."""
    base = getattr(sys, "_MEIPASS", None)
    p = os.path.join(base, "config.json") if base else None
    return p if p and os.path.exists(p) else None


# --------------------------------------------------------------------------- config

DEFAULT_CONFIG = {
    # follow_dip: take the count direction and stop/continue-at-zero from the Limitimer's
    # own DIP switches (RJ45 direct only).  Off by default: the bit layout is unconfirmed.
    # role: listen = only read the Limitimer; secondary = also send button presses to the
    # Primary PRO on the line; primary = this PC is the timer (no PRO Primary on the line).
    "timer": {"enabled": True, "port": "COM3", "baud": 19200, "protocol": "auto",
              "follow_dip": False, "role": "listen", "primary_dips": "20 3F"},
    # PerfectCue RJ45 direct = 19200 (one byte per press); TP-2000X-PC adapter = 9600 ASCII
    "cue": {"enabled": True, "port": "COM4", "baud": 19200, "protocol": "auto", "blank_mode": "auto"},
    # Master switch: false = timer only (no cue panel, cue keys and cue port ignored)
    "perfectcue": {"enabled": True},
    # PerfectCue as a USB keyboard: plug its 2nd USB port into this PC.
    # Defaults are the PerfectCue factory keystrokes (Right Arrow / Left Arrow / B).
    "cue_keys": {"enabled": True, "global": False,
                 "forward": ["right"], "back": ["left"], "blank": ["b"]},
    "display": {
        "index": 1,
        "mode": "window",           # "window" | "fullscreen"
        "fullscreen": True,
        "window_size": [1280, 720],
        "always_on_top": False,
        "topmost_when_fullscreen": True,
        "exclusive_fullscreen": False,
        "fps": 30,
        "hide_cursor": True,
        "primary_field": "remaining",
        "show_secondary_times": True,
        "show_time_of_day": True,          # legacy; see "text" below
        "show_text": True,                 # master switch for every text item (T key)
        "text": {"label": True, "program": True, "clock": True,
                 "total": True, "sumup": True, "elapsed": True, "notes": True},
        "time_of_day_24h": False,
        "show_cue_panel": True,
        "cue_panel_scale": 1.0,            # size of the BACK / BLANK / NEXT buttons, 0.5 - 2.5 ([ / ] keys)
        "show_blank": True,                # BLANK button (half width) between BACK and NEXT
        "panel_backgrounds": True,
        "traffic_lights": True,
        "traffic_lights_position": "right",
        "color_time_by_lights": True,
        "stop_at_zero": True,
        "show_overtime": True,
        "overtime_blink": False,
        "lamp_glow": True,
        "progress_bar": True,
        "idle_show_clock": True,           # no timer data -> show time of day
        "message_presets": ["WRAP UP", "1 MINUTE", "5 MINUTES", "SLOW DOWN", "SPEAK UP",
                            "TAKE QUESTIONS", "MIC CHECK", "LOOK AT CAMERA"],
        "progress_overtime_scale": 0.15,   # red end-cap = this fraction of total time
        "background_presets": [[0, 0, 0], [0, 177, 64], [0, 71, 187], [255, 0, 255]],
        "cue_flash_seconds": 1.4,
        "cue_animation": True,             # NEXT wipes left->right, BACK right->left
        "flash_background_on_cue": False,
        "signal_timeout_seconds": 3.0,
        "font": ["bahnschrift", "segoeuisemibold", "segoeui", "helveticaneue", "helvetica", "arial"],
        "colors": {
            "background": [0, 0, 0],
            "idle": [235, 235, 235],
            "green": [0, 220, 90],
            "yellow": [255, 196, 0],
            "red": [255, 45, 45],
            "dim": [70, 70, 70],
            "label": [140, 140, 140],
            "panel": [22, 22, 22],
            "lamp_off": [38, 38, 38],
        },
    },
    "web": {"enabled": True, "port": 8080, "password": ""},
    "strict_checksum": False,
    "log_raw": False,
}

FIELDS = ["remaining", "elapsed", "clock"]
TEXT_ITEMS = [("label", "Field label"), ("program", "Program"), ("clock", "Time of day"),
              ("total", "Total time"), ("sumup", "Sum-up"), ("elapsed", "Elapsed"), ("notes", "Status notes")]
FIELD_LABELS = {
    "remaining": "TIME REMAINING",
    "elapsed": "ELAPSED",
    "total": "TOTAL TIME",
    "sumup": "SUM-UP AT",     # Limitimer sum-up = warning time (yellow light)
    "clock": "TIME OF DAY",
}


def parse_time(val):
    """'mm:ss', 'h:mm:ss' or '-mm:ss' -> signed seconds, or None."""
    if not val:
        return None
    v = val.strip()
    neg = v.startswith("-")
    parts = v.lstrip("+-").split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    secs = 0
    for n in nums:
        secs = secs * 60 + n
    return -secs if neg else secs


def fmt_time(secs, sign=""):
    secs = int(abs(secs))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{sign}{h}:{m:02d}:{s:02d}" if h else f"{sign}{m:02d}:{s:02d}"


def parse_set_time(text):
    """A typed set time -> seconds, or (None, why).  "5" = 5:00, "5:30" = m:ss, "1:05:00" = h:mm:ss."""
    t = str(text or "").strip().replace(".", ":")
    if not t:
        return None, "type a time, e.g. 5 or 5:30 or 1:05:00"
    parts = t.split(":")
    if len(parts) > 3 or not all(x.isdigit() for x in parts):
        return None, f"'{t}' is not a time: use m, m:ss or h:mm:ss"
    nums = [int(x) for x in parts]
    if len(parts) == 1:
        secs = nums[0] * 60
    else:
        if any(n > 59 for n in nums[1:]):
            return None, f"'{t}': minutes and seconds after a colon go up to 59"
        secs = 0
        for n in nums:
            secs = secs * 60 + n
    if secs > LT_MAX_SECONDS:
        return None, f"{fmt_time(secs)} is too long: the Limitimer goes up to {fmt_time(LT_MAX_SECONDS)}"
    return secs, ""


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k.startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | None) -> dict:
    path = path or os.path.join(app_dir(), "config.json")
    if not os.path.exists(path) and bundled_default_config():
        import shutil
        shutil.copyfile(bundled_default_config(), path)      # first run of the Mac app
        logging.info("created %s from the bundled defaults", path)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return deep_merge(DEFAULT_CONFIG, json.load(f))
    logging.warning("No config at %s, using defaults", path)
    return copy.deepcopy(DEFAULT_CONFIG)


# --------------------------------------------------------------------------- protocol

def dsan_checksum(body: str) -> str:
    """Low byte of sum(body + space), as 2 uppercase hex digits (DSAN ASCII API)."""
    return f"{(sum(body.encode('ascii', 'replace')) + 0x20) & 0xFF:02X}"


def frame(body: str) -> str:
    return f">{body} {dsan_checksum(body)}\r"


_FRAME_RE = re.compile(r"^(?P<body>\S+)(?:\s+(?P<cs>[0-9A-Fa-f]{2}))?$")


def parse_line(line: str):
    """Return (body, checksum_ok) where checksum_ok is True/False/None (no checksum present)."""
    s = line.strip().lstrip(">").strip()
    if not s:
        return None, None
    m = _FRAME_RE.match(s)
    if not m:
        return s, None
    body, cs = m.group("body"), m.group("cs")
    if cs is None:
        return body, None
    return body, dsan_checksum(body) == cs.upper()


# --------------------------------------------------------------------------- RJ45 direct (RS-485)

def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


# Sending on the Limitimer bus (protocol notes of 2026-12-02 and 2026-12-05).
LT_POLL = bytes([0x81, 0x10, 0x83, 0x89, 0x6D, 0xFF])     # the Primary's 6-byte poll
# A Secondary PRO (DIP 1 OFF) sends one 8-byte message per button press:
#     81 30 PP KK 83 C1 C2 FF     PP = selected program 0-3, KK = button, C1 C2 = CRC
# Every code below was seen acting on a Primary's status frame within 50-150 ms.
LT_BUTTONS = {
    "program4": 0x00, "program3": 0x01, "program2": 0x02, "program1": 0x03,
    "sumup_down": 0x04, "sumup_up": 0x05, "total_down": 0x06, "total_up": 0x07,
    "start_stop": 0x08, "repeat": 0x09, "blink": 0x0A, "beep": 0x0B,
    "clear": 0x0E, "set_seconds": 0x0F,
}
LT_BUTTON_NAMES = {v: k for k, v in LT_BUTTONS.items()}
LT_BUTTON_LABELS = {
    "program1": "Program 1", "program2": "Program 2", "program3": "Program 3", "program4": "Program 4",
    "sumup_down": "Sum-up -", "sumup_up": "Sum-up +", "total_down": "Total time -",
    "total_up": "Total time +", "start_stop": "Start/Stop", "repeat": "Repeat", "blink": "Blink",
    "beep": "Beep", "clear": "Clear", "set_seconds": "Set Seconds",
}
# What the PC does on the Limitimer bus.  listen = only reads (as before); secondary = sends
# button presses to a real Primary PRO; primary = the PC is the timer (no PRO Primary on the line).
LT_ROLES = ("listen", "secondary", "primary")
LT_ROLE_LABELS = {"listen": "Listen only", "secondary": "Secondary (sends button presses)",
                  "primary": "Primary (this PC is the timer)"}
# Times go out as two 7-bit bytes after a 00: the byte in front was 00 in every recording,
# so the PC never sets it and stays at or below 4:33:03.
LT_MAX_SECONDS = 127 * 128 + 127


def lt_role(cfg: dict) -> str:
    role = str(cfg.get("timer", {}).get("role", "listen")).lower()
    return role if role in LT_ROLES else "listen"


def lt_seal(body) -> bytes:
    """81 ... 83 -> 81 ... 83 CRChi CRClo FF"""
    c = crc16_modbus(bytes(body))
    return bytes(body) + bytes([c >> 8, c & 0xFF, 0xFF])


def lt_button_message(program: int, code: int) -> bytes:
    return lt_seal([0x81, 0x30, program & 0x03, code & 0x7F, 0x83])


def lt_status_frame(program: int, blocks, dips=(0x20, 0x3F), tick: int = 0) -> bytes:
    """A 55-byte status frame as a PRO-2000 Primary sends it.
    blocks: four dicts (programs 1-4) with flags, setsec, total, sumup, elapsed (seconds)."""
    def w(v):
        v = max(0, min(int(v), LT_MAX_SECONDS))
        return [0x00, v >> 7 & 0x7F, v & 0x7F]
    f = [0x81, 0x00, dips[0] & 0x7F, dips[1] & 0x7F, tick % 10, program & 0x03]
    for b in blocks:
        f += [b.get("flags", 0) & 0x7F, b.get("setsec", 0) & 0x7F]
        f += w(b.get("total", 0)) + w(b.get("sumup", 0)) + w(b.get("elapsed", 0))
    f += [0x00, 0x83]
    return lt_seal(f)


def parse_dips(val, default=(0x20, 0x3F)):
    """'20 3F' -> (0x20, 0x3F) for the Primary's frame bytes 2-3."""
    try:
        hi, lo = (int(x, 16) for x in str(val).split())
        return hi & 0x7F, lo & 0x7F
    except (ValueError, TypeError):
        return default


class Limitimer485:
    """Decoder for the Limitimer RJ45 signal-light bus (19200 8N1, half-duplex RS-485).

    Reverse-engineered from a PRO-2000 capture (all frames CRC-verified):
        81 <payload ...> 83 <CRC16/MODBUS hi> <lo> FF
    CRC covers 0x81 through 0x83.  Payload bytes are 7-bit; numbers are hi*128 + lo.

    Status frame (55 bytes):
        [2],[3]  config: the Limitimer's own DIP switches (see dip())
        [4]  tenths ticker            [5]  selected program 0-3 (P1, P2, P3, Session)
        four program blocks at 8, 19, 30, 41 (11 bytes each):
            -2    status: bit0 = running, bit1 = blink on, bit2 = beep on  (bytes 6, 17, 28, 39)
            +0..2 total s   +3..5 sum-up s   +6..8 elapsed s (keeps counting past total)
    A 6-byte frame 81 10 83 xx xx FF is a poll/heartbeat and carries no data.
    An 8-byte frame 81 30 PP KK 83 xx xx FF is a button press from a Secondary PRO: those are
    collected in .buttons (callers that care drain it), not returned by feed().
    """

    BLOCKS = (8, 19, 30, 41)
    BEEP_TYPES = ("none", "buzz", "ring", "chime")

    def __init__(self):
        self.buf = bytearray()
        self.good = 0
        self.bad = 0
        self.beats = 0                   # 6-byte polls: only seen straight from the Limitimer
        self.buttons = deque(maxlen=32)  # Secondary presses: {"program", "code", "bytes"}
        self.poll_end = False            # the last thing fed was a whole poll, nothing after it

    def feed(self, data: bytes):
        """Return decoded status dicts for every complete, CRC-valid frame."""
        self.buf += data
        out = []
        if data:
            self.poll_end = False
        while True:
            start = self.buf.find(0x81)
            if start < 0:
                self.buf.clear()
                break
            if start:
                del self.buf[:start]
            # payload bytes are 7-bit, so 0x83 can only be the end marker; CRC (which may
            # contain 0xFF) and the 0xFF terminator follow it
            mark = self.buf.find(0x83, 1)
            if mark < 0 or len(self.buf) < mark + 4:
                if len(self.buf) > 256:
                    del self.buf[:1]
                break
            frame = bytes(self.buf[:mark + 4])
            if frame[-1] != 0xFF or any(b >= 0x80 for b in frame[1:mark]):
                del self.buf[:1]             # lost sync - resync on the next 0x81
                self.bad += 1
                continue
            del self.buf[:mark + 4]
            if crc16_modbus(frame[:-3]) != (frame[-3] << 8 | frame[-2]):
                self.bad += 1
                continue
            self.good += 1
            if len(frame) == 6 and frame[1] == 0x10:
                self.beats += 1
                self.poll_end = not self.buf     # the gap a Secondary may talk in
                continue
            if len(frame) == 8 and frame[1] == 0x30:
                self.buttons.append({"program": frame[2] & 0x03, "code": frame[3], "bytes": frame})
                continue
            st = self.decode(frame)
            if st:
                st["beats"] = self.beats
                st["bytes"] = frame
                out.append(st)
        return out

    @classmethod
    def dip(cls, hi: int, lo: int) -> dict:
        """The Limitimer's DIP switches, broadcast in bytes 2-3 of every status frame.

        Switch names and ON/OFF meanings are DSAN's own, from the label on the back of a
        PRO-2000 (photographed 2026-11-19).  It carries twelve switches:

            1 slave/master   2 P4 MM:SS      3 P1-3 MM:SS   4 count down
            5 continue past zero             6 sound high   7+8 beep sound
            9 allow changes while running   10 transmitter  11+12 wireless channel (BT)

        Confirmed by moving one switch at a time, 2026-11-19: DIP 4, 5 and 6 each clear
        exactly their own bit in the low byte, a set bit means ON, and the timer re-reads
        them live with no power cycle.  DIP 10 was moved as a negative control and changed
        nothing, as expected - it, 11 and 12 are not on the bus.

        DIP 7+8 is carried as the *sound number*, not as the two switch positions: moving
        both to OFF set both of its bits (20 3F -> 21 7F), which is 3 = chime on DSAN's
        table, where two switches ON is 0 = none.  That is also the only bit of the high
        byte ever seen to move.

        2026-12-02: all twelve were moved one at a time.  DIP 2, 3 and 9 are confirmed on the
        bits below.  DIP 1 is NOT in these bytes: bit 0 is 1 in every recording whatever DIP 1
        says.  DIP 1 OFF (Secondary) makes the PRO stop sending altogether, so a unit that
        sends polls and status frames is the Primary (DIP 1 ON); see the "role" readout.
        """
        return {"session_minutes": bool(lo & 0x02),      # DIP 2: P4 as MM:SS, else HH:MM
                "program_minutes": bool(lo & 0x04),      # DIP 3: P1-3 as MM:SS, else HH:MM
                "count_down": bool(lo & 0x08),           # DIP 4: count down, else count up
                "continue_after_zero": bool(lo & 0x10),  # DIP 5
                "beep_loud": bool(lo & 0x20),            # DIP 6: sound volume high
                "beep_type": cls.BEEP_TYPES[((lo & 0x40) >> 6) | ((hi & 0x01) << 1)],  # DIP 7+8
                "permit_changes": bool(hi & 0x20),       # DIP 9
                "raw": f"{hi:02X} {lo:02X}"}

    @classmethod
    def decode(cls, f: bytes):
        # Status frame = the 55-byte frame (the heartbeat is 6 bytes).  Bytes 2-3 differ
        # between units and settings (20 7F, 20 6F, 1F 4E seen), so they are reported, not
        # required.  Each program has its own status byte 2 before its block: the selected
        # program's byte says whether *it* is running.
        if len(f) != 55 or f[1] != 0x00:
            return None                      # heartbeat / unknown frame type
        # each time is three 7-bit bytes: anything over 4:33:03 needs the high one
        w = lambda i: f[i] * 16384 + f[i + 1] * 128 + f[i + 2]  # noqa: E731
        progs = [{"total": w(b), "sumup": w(b + 3), "elapsed": w(b + 6),
                  "running": bool(f[b - 2] & 1), "flags": f[b - 2], "setsec": f[b - 1]}
                 for b in cls.BLOCKS]
        sel = f[5] if f[5] < 4 else 0
        flags = f[cls.BLOCKS[sel] - 2]
        return {"program": sel, "running": bool(flags & 1), "programs": progs,
                "beep": bool(flags & 4), "blink": bool(flags & 2), "raw_flags": flags,
                "dip": cls.dip(f[2], f[3]), "cfg_hi": f[2],
                "mode_byte": f[3], "frame_id": f"{f[2]:02X} {f[3]:02X}"}


class PerfectCue485:
    """PerfectCue RJ45 bus: 19200 8N1, one byte per button press.
        0x0F = NEXT (green)   0x1F = BACK (red)   0x2F = BLANK off   0x3F = BLANK on
    Source: Bitfocus Companion DSAN PerfectCue module docs.  Wiring as the Limitimer
    (3 = D+/A, 2 = D-/B, 4 = GND, 1/8 = +12 V); if A/B gives nothing, use PerfectCue
    A -> adapter A and PerfectCue GND -> adapter B ("close to RS-485 but not quite")."""

    CODES = {0x0F: ("forward", None), 0x1F: ("back", None), 0x2F: ("blank", False), 0x3F: ("blank", True)}

    def __init__(self):
        self.good = 0
        self.other = 0

    def feed(self, data: bytes):
        out = []
        for b in data:
            hit = self.CODES.get(b)
            if hit:
                self.good += 1
                out.append(hit)
            else:
                self.other += 1
        return out


# --------------------------------------------------------------------------- state

class ShowState:
    def __init__(self):
        self.lock = threading.Lock()
        self.times = {"remaining": None, "total": None, "sumup": None}
        self.leds = {"green": False, "yellow": False, "red": False}
        self.programs = {}          # {1: "ON"/"DM"/"OF", ... 4}
        self.blink_mode = False
        self.beep_mode = False
        self.seconds_mode = False
        self.beep_at = 0.0
        self.timer_rx = 0.0
        self.cue_rx = 0.0
        self.fwd_at = 0.0
        self.rev_at = 0.0
        self.blank = False
        self.fwd_count = 0         # every NEXT / BACK press, so quick repeats re-trigger
        self.rev_count = 0
        # countdown / overtime tracking
        self.rem_secs = None       # last remaining seconds from the Limitimer
        self.zero_at = 0.0         # when remaining first reached 00:00
        self.over_device = None    # overtime seconds if the Limitimer itself reports it
        self.running = None        # RJ45-direct only: Limitimer start/stop state
        self.dip = None            # RJ45-direct only: the Limitimer's DIP switches
        self.dip_direct = False    # heartbeat seen = the Limitimer itself, not a repeater
        # Limitimer control (timer.role = secondary / primary)
        self.lt_ctl = {"text": "", "ok": None, "at": 0.0}   # result of the last button press
        self.secondary_at = 0.0    # last button message heard from a Secondary PRO (DIP 1 OFF)
        self.foreign_at = 0.0      # PC is Primary and someone else's status frames are on the line
        self.cue_enabled = True    # PerfectCue master switch
        self.checksum_errors = {"timer": 0, "cue": 0}
        self.unknown = {"timer": 0, "cue": 0}
        self.raw = deque(maxlen=14)
        self.port_status = {}
        # set whenever anything above changes, so the web push goes out at once
        self.pulse = threading.Event()

    def bump(self):
        """Wake anything waiting for a state change (the web push)."""
        self.pulse.set()


TIME_KEYS = {"RTSTR": "remaining", "TTSTR": "total", "STSTR": "sumup"}
LED_KEYS = {"GRN": "green", "YEL": "yellow", "RED": "red"}
PROGRAM_KEYS = {"P1": 1, "P2": 2, "P3": 3, "SES": 4}


class Dispatcher:
    """Turns raw lines from either port into state changes."""

    def __init__(self, state: ShowState, cfg: dict):
        self.state = state
        self.strict = bool(cfg.get("strict_checksum", False))
        self.blank_mode = str(cfg.get("cue", {}).get("blank_mode", "auto")).lower()
        self.saw_blank_off = False
        self.log_raw = bool(cfg.get("log_raw", False))

    def __call__(self, role: str, line: str):
        body, ok = parse_line(line)
        if not body:
            return
        now = time.time()
        if self.log_raw:
            logging.info("[%s] %r", role, line)
        with self.state.lock:
            self.state.raw.append(f"{time.strftime('%H:%M:%S')} {role:5s} {body}"
                                  + ("" if ok is not False else "  <CK!>"))
            if ok is False:
                self.state.checksum_errors[role] += 1
                if self.strict:
                    return
            if role == "cue" and not self.state.cue_enabled:
                return
            handled = (self._timer(body, now) if role == "timer" else self._cue(body, now))
            if not handled:
                self.state.unknown[role] += 1
        self.state.bump()

    # Limitimer, RJ45 direct ------------------------------------------------
    def limitimer_status(self, d: dict):
        """Apply one decoded RS-485 status frame (see Limitimer485)."""
        now = time.time()
        st = self.state
        p = d["programs"][d["program"]]
        total, sumup, elapsed = p["total"], p["sumup"], p["elapsed"]
        rem = total - elapsed
        active = d["running"] or elapsed > 0
        red = active and total > 0 and rem <= 0
        yellow = active and not red and sumup > 0 and rem <= sumup
        green = active and not red and not yellow
        with self.state.lock:
            st.timer_rx = now
            st.raw.append(f"{time.strftime('%H:%M:%S')} rs485 P{d['program'] + 1} "
                          f"{'RUN ' if d['running'] else 'STOP'} total={fmt_time(total)} "
                          f"sumup={fmt_time(sumup)} elapsed={fmt_time(elapsed)} flags={d['raw_flags']} "
                          f"b3={d.get('mode_byte', 0):02X}")
            old = dict(st.leds)
            st.leds.update(green=green, yellow=yellow, red=red)
            # Limitimer beeps on yellow / red when beep is enabled - mirror that as the border flash
            if d["beep"] and ((yellow and not old["yellow"]) or (red and not old["red"])):
                st.beep_at = now
            st.beep_mode, st.blink_mode = d["beep"], d["blink"]
            st.programs = {n + 1: ("ON" if n == d["program"] else "OF") for n in range(4)}
            st.times["total"] = fmt_time(total)
            st.times["sumup"] = fmt_time(sumup)
            st.times["remaining"] = fmt_time(max(rem, 0))
            st.running = d["running"]
            # overtime straight from the device: elapsed keeps counting past total
            if total > 0 and rem < 0:
                st.over_device = -rem
                st.zero_at = st.zero_at or now
            elif total > 0 and rem == 0 and active:
                st.over_device = 0
                st.zero_at = st.zero_at or now
            else:
                st.over_device = None
                st.zero_at = 0.0
            st.rem_secs = rem
            st.dip = d.get("dip")
            st.dip_direct = bool(d.get("beats"))
        st.bump()

    def limitimer_button(self, press: dict, note: str = ""):
        """A Secondary PRO's button message heard on the bus (81 30 PP KK ...)."""
        name = LT_BUTTON_LABELS.get(LT_BUTTON_NAMES.get(press["code"], ""), f"code {press['code']:02X}")
        with self.state.lock:
            self.state.secondary_at = time.time()
            self.state.raw.append(f"{time.strftime('%H:%M:%S')} rs485 SECONDARY P{press['program'] + 1} "
                                  f"{name}{note}")
        self.state.bump()

    def control_result(self, text: str, ok):
        """What happened to a press the PC sent (Secondary) or applied (Primary)."""
        with self.state.lock:
            self.state.lt_ctl = {"text": text, "ok": ok, "at": time.time()}
            self.state.raw.append(f"{time.strftime('%H:%M:%S')} ctl   {text}")
        self.state.bump()

    # Limitimer ------------------------------------------------------------
    def _timer(self, body: str, now: float) -> bool:
        st = self.state
        st.timer_rx = now
        if "=" in body:
            key, val = body.split("=", 1)
            if key in TIME_KEYS:
                st.times[TIME_KEYS[key]] = val.strip()
                if key == "RTSTR":
                    self._track_zero(val, now)
                return True
            return False
        for pre, name in LED_KEYS.items():
            if body == pre + "LEDON":
                st.leds[name] = True
                return True
            if body == pre + "LEDOF":
                st.leds[name] = False
                return True
        for pre, num in PROGRAM_KEYS.items():
            if body.startswith(pre + "LED") and len(body) == len(pre) + 5:
                st.programs[num] = body[-2:]          # ON / DM / OF
                return True
        simple = {
            "BKLEDON": ("blink_mode", True), "BKLEDOF": ("blink_mode", False),
            "BPLEDON": ("beep_mode", True), "BPLEDOF": ("beep_mode", False),
            "SMON": ("seconds_mode", True), "SMOF": ("seconds_mode", False),
        }
        if body in simple:
            attr, val = simple[body]
            setattr(st, attr, val)
            return True
        if body == "BEEP":
            st.beep_at = now
            return True
        return False

    def _track_zero(self, val, now):
        """Detect reaching 00:00 and measure overtime.

        Works whether the Limitimer holds 00:00 (we time the overtime ourselves), reports a
        negative value, or counts back up past zero while the red light is on.
        """
        st = self.state
        secs = parse_time(val)
        prev = st.rem_secs
        if secs is None:
            return
        if secs < 0:                                   # device reports overtime directly
            st.over_device = -secs
            st.zero_at = st.zero_at or now
        elif secs == 0:
            st.zero_at = st.zero_at or now
            st.over_device = None
        elif st.zero_at and st.leds.get("red") and prev is not None and prev <= secs <= prev + 2 \
                and (st.over_device is not None or prev == 0):
            st.over_device = secs                      # counting up past zero with red on
        else:                                          # normal countdown or a reset
            st.zero_at = 0.0
            st.over_device = None
        st.rem_secs = secs

    def _blank_after(self, current: bool, blank_state):
        """BLANK handling.  cue_blank_mode:
           auto   - follow 2F/3F once the cue light has ever sent 2F (it reports its yellow LED),
                    otherwise toggle on each press (units that only ever send 3F)
           follow - always follow 2F = off / 3F = on
           toggle - every BLANK press flips it (like PowerPoint's B key)"""
        if blank_state is None:                       # USB 'B' key: always a toggle
            return not current
        if blank_state is False:
            self.saw_blank_off = True
        mode = self.blank_mode
        if mode == "follow" or (mode == "auto" and self.saw_blank_off):
            return bool(blank_state)
        return not current

    # PerfectCue via USB keystrokes ----------------------------------------
    def cue_event(self, kind: str, source: str = "usb", blank_state=None):
        """kind: 'forward' | 'back' | 'blank'.  Mirrors what the cue light shows.
        blank_state: True/False from the RJ45 bus (exact); None = toggle (USB 'B' key)."""
        now = time.time()
        with self.state.lock:
            st = self.state
            if not st.cue_enabled:
                return
            st.cue_rx = now
            if kind == "forward":
                st.fwd_at = now
                st.fwd_count += 1
            elif kind == "back":
                st.rev_at = now
                st.rev_count += 1
            elif kind == "blank":
                st.blank = self._blank_after(st.blank, blank_state)
            extra = "" if blank_state is None else (" ON" if blank_state else " OFF")
            st.raw.append(f"{time.strftime('%H:%M:%S')} cue   {kind.upper()}{extra} ({source})")
        self.state.bump()

    # PerfectCue -----------------------------------------------------------
    def _cue(self, body: str, now: float) -> bool:
        st = self.state
        st.cue_rx = now
        if body == "FRWLEDON":
            st.fwd_at = now
            st.fwd_count += 1
        elif body == "FRWLEDOF":
            pass                        # let the on-screen animation finish on its own
        elif body == "RVSLEDON":
            st.rev_at = now
            st.rev_count += 1
        elif body == "RVSLEDOF":
            pass
        elif body == "BLKLEDON":
            st.blank = True
        elif body == "BLKLEDOF":
            st.blank = False
        else:
            return False
        return True


# --------------------------------------------------------------------------- serial

class SerialLink(threading.Thread):
    """Reads one COM port forever, reconnecting on unplug/errors.

    On the Limitimer port with timer.role = "secondary" it also sends button presses to the
    Primary PRO on the line, the way a Secondary PRO (DIP 1 OFF) does:
      - one press at a time, sent straight after a poll (the Primary's next frame is then
        still ~80 ms away) and only if nothing else has started on the line;
      - the Primary acts on it in its 2nd status frame (~120-260 ms), so the next frames
        are checked, and the press is sent again only if nothing changed - a blind resend
        could undo a Start/Stop that did work.
    """

    SEND_TRIES = 3          # a press that collides is ignored by the Primary, so try again
    VERIFY_FRAMES = 4       # status frames to wait for the press to show (~720 ms)

    def __init__(self, role, port, baud, on_line, state: ShowState, protocol: str = "auto",
                 lt_mode: str = "listen"):
        super().__init__(daemon=True, name=f"serial-{role}")
        self.role, self.port, self.baud = role, port, baud
        self.on_line, self.state = on_line, state
        self.protocol = protocol
        self.on_status = getattr(on_line, "limitimer_status", lambda d: None)
        self.on_cue = getattr(on_line, "cue_event", lambda *a: None)
        self.on_button = getattr(on_line, "limitimer_button", lambda *a: None)
        self.on_result = getattr(on_line, "control_result", lambda *a: None)
        self.stop_evt = threading.Event()
        self.lt_mode = lt_mode if role == "timer" else "listen"
        self.presses = queue.Queue()
        self.cue_out = queue.Queue()  # PerfectCue bytes to send (cue port, RJ45 direct)
        self.pending = None          # the press being sent / checked
        self.set_job = None          # a typed set time being reached press by press
        self.last_status = None      # newest status frame from the Primary
        self.last_status_at = 0.0
        self.sent = deque(maxlen=8)  # (time, bytes) of our own messages, to spot an echo

    def _status(self, text):
        with self.state.lock:
            self.state.port_status[self.role] = text
        self.state.bump()

    def run(self):
        while not self.stop_evt.is_set():
            try:
                with serial.Serial(self.port, self.baud, bytesize=8, parity="N",
                                   stopbits=1, timeout=0.2) as ser:
                    self._status(f"{self.port} open")
                    logging.info("%s: opened %s @ %d (%s)", self.role, self.port, self.baud, self.lt_mode)
                    self._session(ser)
            except Exception as e:  # noqa: BLE001 - keep retrying whatever happens
                if self.stop_evt.is_set():
                    break
                msg = str(e)
                if "FileNotFoundError" in msg or "cannot find the file" in msg.lower() \
                        or "No such file" in msg:
                    self._status(f"{self.port} not found")
                elif "Access is denied" in msg or "PermissionError" in msg or "busy" in msg.lower():
                    self._status(f"{self.port} in use by another program")
                else:
                    self._status(f"{self.port}: {type(e).__name__}")
                logging.warning("%s: %s (%s) - retrying", self.role, self.port, e)
                self.stop_evt.wait(2.0)

    def _session(self, ser):
        splitter = re.compile(r"[\r\n>]")
        buf = ""
        # "auto": RJ45-direct binary frames win as soon as one CRC-valid frame arrives,
        # otherwise the TP-2000X ASCII protocol is used.  Sending needs RJ45 direct.
        mode = self.protocol if self.protocol in ("ascii", "rs485") else "auto"
        if self.lt_mode == "secondary":
            mode = "rs485"
            self._status(f"{self.port} SECONDARY: waiting for the Primary")
        decoder = Limitimer485() if self.role == "timer" and mode != "ascii" else None
        # PerfectCue: "auto" means RJ45-direct bytes at 19200, TP-2000X ASCII at 9600
        cue_dec = None
        if self.role == "cue" and (mode == "rs485" or (mode == "auto" and self.baud != 9600)):
            cue_dec = PerfectCue485()
            self._status(f"{self.port} open (RJ45 direct)")
        while not self.stop_evt.is_set():
            if cue_dec is not None:
                self._cue_send(ser)
            data = ser.read(ser.in_waiting or 1)
            if not data:
                if self.lt_mode == "secondary":
                    self._expire()
                continue
            if cue_dec is not None:
                for kind, state in cue_dec.feed(data):
                    self.on_cue(kind, "rj45", state)
                continue
            if decoder is not None:
                frames = decoder.feed(data)
                if decoder.good and mode == "auto":
                    mode = "rs485"
                    self._status(f"{self.port} open (RJ45 direct)")
                    logging.info("%s: RJ45-direct Limitimer frames detected", self.role)
                for fr in frames:
                    self.on_status(fr)
                    if self.lt_mode == "secondary":
                        if not self.last_status:
                            self._status(f"{self.port} SECONDARY: Primary found")
                        self.last_status, self.last_status_at = fr, time.time()
                        self._check(fr)
                self._buttons(decoder)
                if self.lt_mode == "secondary" and decoder.poll_end and not ser.in_waiting:
                    self._send(ser)
                if mode == "rs485":
                    continue
            buf += data.decode("ascii", "replace")
            parts = splitter.split(buf)
            buf = parts.pop()
            for p in parts:
                if p.strip():
                    self.on_line(self.role, p)
            if len(buf) > 512:
                buf = ""

    # ---- PerfectCue: sending a press (proved 2026-12-05 on a real PerfectCue)
    # The cue light acts on the same byte it sends: 0F = NEXT, 1F = BACK (LED + arrow key out
    # of its USB), 3F / 2F = BLANK on / off.  One unit ignored NEXT unless a computer was
    # plugged into its USB (BACK and BLANK lit without one); another unit lit NEXT with no
    # USB at all - so it differs between units (firmware or settings).
    # It sends nothing back, so a press can't be checked.  The bus has no poll: send when
    # the line has been quiet, i.e. no byte arrived in the last read.
    CUE_SEND = {"next": (0x0F, "forward", None), "back": (0x1F, "back", None),
                "blank_on": (0x3F, "blank", True), "blank_off": (0x2F, "blank", False)}

    def cue_press(self, name: str):
        """Queue a PerfectCue press.  Returns (accepted, message)."""
        if self.role != "cue":
            return False, "not the PerfectCue port"
        if name == "blank":
            name = "blank_off" if self.state.blank else "blank_on"
        if name not in self.CUE_SEND:
            return False, f"unknown cue button {name}"
        if self.cue_out.qsize() >= 10:
            return False, "too many cue presses waiting"
        self.cue_out.put(name)
        return True, f"cue {name} queued"

    def _cue_send(self, ser):
        while not self.cue_out.empty() and not ser.in_waiting:
            name = self.cue_out.get_nowait()
            code, kind, blank = self.CUE_SEND[name]
            ser.write(bytes([code]))
            ser.flush()
            logging.info("cue: sent %02X (%s)", code, name)
            self.on_cue(kind, "pc", blank)        # light the clock's own tile, as for a press
            time.sleep(0.05)

    # ---- button messages heard on the line
    def _buttons(self, decoder):
        while decoder.buttons:
            b = decoder.buttons.popleft()
            now = time.time()
            if any(now - t < 0.5 and b["bytes"] == m for t, m in self.sent):
                continue                                  # our own press, echoed by the adapter
            self.on_button(b)
            self._heard(b)

    def _heard(self, press):
        """A real Secondary's press (only the Primary link acts on it)."""

    # ---- Secondary: sending a press
    def press(self, name: str):
        """Queue a button press.  Returns (accepted, message)."""
        if self.lt_mode != "secondary":
            return False, "Limitimer mode is Listen only"
        if name not in LT_BUTTONS:
            return False, f"unknown button {name}"
        if time.time() - self.last_status_at > 2.0:
            return False, "no Primary on the line: nothing to send to"
        if not (self.last_status or {}).get("beats"):
            return False, ("no poll on this line: it looks like a display's output. "
                           "Connect to the Primary PRO's line to send presses")
        if self.presses.qsize() >= 10:
            return False, "too many presses waiting"
        if self.set_job is not None:
            self.set_job = None
            self.on_result("Set time: stopped by a button press", False)
        self.presses.put(name)
        return True, f"{LT_BUTTON_LABELS[name]} queued"

    def set_time(self, secs: int):
        """Bring the selected program's set time to `secs` with Total +/- presses: 1:00 steps
        until within 0:30, then Set Seconds and 0:01 steps.  Every step is chosen from the
        Primary's newest frame, so a lost press is simply made up by the next one."""
        if self.lt_mode != "secondary":
            return False, "Limitimer mode is Listen only"
        if time.time() - self.last_status_at > 2.0 or not self.last_status:
            return False, "no Primary on the line: nothing to send to"
        if not self.last_status.get("beats"):
            return False, ("no poll on this line: it looks like a display's output. "
                           "Connect to the Primary PRO's line to send presses")
        b = self.last_status
        if b["running"] and not b["dip"]["permit_changes"]:
            return False, "the timer is running and its DIP 9 (changes while running) is OFF"
        cur = b["programs"][b["program"]]["total"]
        # presses needed: the 1:00 steps, then up to 59 of 0:01 (plus Set Seconds again
        # if its countdown runs out); each takes ~0.4 s, so allow well over that
        est = abs(secs - cur) // 60 + 62
        self.set_job = {"target": secs, "program": b["program"], "presses": 0,
                        "limit": est * 2, "until": time.time() + 10 + est * 0.8}
        msg = f"Set time: P{b['program'] + 1} {fmt_time(cur)} -> {fmt_time(secs)}"
        self.on_result(msg, None)
        return True, msg

    def _job_step(self, b):
        """The next press for the set-time job, or None to wait a frame (or when it ended)."""
        j = self.set_job
        k = j["program"]
        p = b["programs"][k]
        cur, goal = p["total"], j["target"]
        diff = goal - cur
        stop = None
        if b["program"] != k:
            stop = "the program was changed"
        elif b["running"] and not b["dip"]["permit_changes"]:
            stop = "the timer started and DIP 9 (changes while running) is OFF"
        elif diff != 0 and (j["presses"] >= j["limit"] or time.time() > j["until"]):
            stop = f"gave up at {fmt_time(cur)}"
        if stop or diff == 0:
            self.set_job = None
            if stop:
                self.on_result(f"Set time {fmt_time(goal)}: stopped, {stop}", False)
            else:
                self.on_result(f"Set time: P{k + 1} = {fmt_time(goal)}"
                               f" ({j['presses']} presses)", True)
            return None
        minute = "total_up" if diff > 30 else ("total_down" if diff < -30 and cur >= 60 else None)
        if not p["flags"] & 0x08:                      # normal mode: Total +/- is 1:00
            return minute or "set_seconds"
        # set-seconds mode: Total +/- is 0:01, until its 5..0 countdown runs out.  Don't
        # press on its last second (the press could land as a 1:00 step), and leave the
        # 1:00 steps for when the mode is over
        if p["setsec"] < 2 or minute:
            return None
        return "total_up" if diff > 0 else "total_down"

    @staticmethod
    def _expected(name, b):
        """Would the press visibly change frame b?  False = nothing to check (already so)."""
        p = b["programs"][b["program"]]
        if name.startswith("program"):
            return b["program"] != int(name[-1]) - 1
        return {"total_down": p["total"] > 0, "sumup_down": p["sumup"] > 0,
                "total_up": p["total"] < LT_MAX_SECONDS - 60 or bool(p["flags"] & 0x08),
                "sumup_up": p["sumup"] < LT_MAX_SECONDS - 60,
                "repeat": p["running"] or p["elapsed"] > 0,
                "clear": p["total"] > 0}.get(name, True)

    @staticmethod
    def _took(name, b, a):
        """Did the press show up?  b = frame before sending, a = a frame after."""
        if name.startswith("program"):
            return a["program"] == int(name[-1]) - 1
        k = b["program"]
        pb, pa = b["programs"][k], a["programs"][k]
        return {"start_stop": pa["running"] != pb["running"],
                "total_up": pa["total"] > pb["total"], "total_down": pa["total"] < pb["total"],
                "sumup_up": pa["sumup"] > pb["sumup"], "sumup_down": pa["sumup"] < pb["sumup"],
                "repeat": pa["elapsed"] == 0 and not pa["running"],
                "clear": pa["total"] == 0,
                "blink": bool((pa["flags"] ^ pb["flags"]) & 0x02),
                "beep": bool((pa["flags"] ^ pb["flags"]) & 0x04),
                "set_seconds": bool(pa["flags"] & 0x08)}.get(name, False)

    def _send(self, ser):
        p = self.pending
        if p is None:
            if self.last_status is None:
                return
            job = False
            try:
                name = self.presses.get_nowait()
            except queue.Empty:
                if self.set_job is None:
                    return
                name = self._job_step(self.last_status)
                if name is None:
                    return
                job = True
                self.set_job["presses"] += 1
            p = self.pending = {"name": name, "tries": 0, "sent_at": None, "frames": 0, "job": job,
                                "check": self._expected(name, self.last_status)}
        if p["sent_at"] is not None or self.last_status is None:
            return                                    # waiting to see whether it took
        b = self.last_status
        msg = lt_button_message(b["program"], LT_BUTTONS[p["name"]])
        ser.write(msg)
        ser.flush()
        now = time.time()
        self.sent.append((now, msg))
        p.update(sent_at=now, frames=0, before=b)
        p["tries"] += 1
        logging.info("secondary: sent %s (try %d) %s", p["name"], p["tries"], msg.hex(" "))

    def _check(self, fr):
        p = self.pending
        if p is None or p["sent_at"] is None:
            return
        p["frames"] += 1
        label = LT_BUTTON_LABELS[p["name"]]
        if p["check"] and self._took(p["name"], p["before"], fr):
            self.pending = None
            if p.get("job") and self.set_job is not None:
                self.on_result(f"Set time {fmt_time(self.set_job['target'])}: now "
                               f"{fmt_time(fr['programs'][self.set_job['program']]['total'])}", None)
            elif not p.get("job"):
                self.on_result(f"{label}: taken" + (f" (try {p['tries']})" if p["tries"] > 1 else ""), True)
        elif p["frames"] >= self.VERIFY_FRAMES:
            if not p["check"]:
                self.pending = None
                self.on_result(f"{label}: sent (nothing to change)", True)
            elif p.get("job"):
                self.pending = None                   # the job's next step is worked out afresh
            elif p["tries"] < self.SEND_TRIES:
                p["sent_at"] = None                   # lost in a collision: send it again
            else:
                self.pending = None
                self.on_result(f"{label}: NOT taken after {p['tries']} tries", False)

    def _expire(self):
        """The Primary went quiet: don't keep a press hanging forever."""
        if self.last_status_at and time.time() - self.last_status_at > 2.0:
            if self.pending is not None:
                self.on_result(f"{LT_BUTTON_LABELS[self.pending['name']]}: Primary went quiet", False)
                self.pending = None
            while not self.presses.empty():
                self.presses.get_nowait()
            if self.set_job is not None:
                self.set_job = None
                self.on_result("Set time: Primary went quiet", False)
            if self.last_status is not None:
                self.last_status = None
                self._status(f"{self.port} SECONDARY: waiting for the Primary")


class LimitimerEngine:
    """The PC as the Primary: counts the four programs and builds what a PRO-2000 sends.

    Button behaviour, from the 2026-12-02/05 recordings:
      Start/Stop  toggles running; elapsed holds while stopped and keeps counting past 0:00
      Total +/-   set time +/- 1:00 (+/- 0:01 in set-seconds mode)
      Sum-up +/-  +/- 1:00
      Set Seconds set-seconds mode with a 5..0 countdown; it switches itself off at 0
      Repeat      stop, elapsed -> 0, set time back to the last one set (survives Clear)
      Clear       stop; set time, sum-up and elapsed -> 0
      Blink/Beep  status bits 02 / 04
      Program 1-4 selects the program the frame (and every display) shows
    """

    SET_SECONDS = 5

    def __init__(self, tcfg: dict):
        self.tcfg = tcfg
        self.lock = threading.Lock()
        saved = tcfg.get("primary_programs") or []
        self.progs = []
        for i in range(4):
            s = saved[i] if i < len(saved) and isinstance(saved[i], dict) else {}
            total = self._clamp(s.get("total", 0))
            self.progs.append({"total": total, "stored": total, "sumup": self._clamp(s.get("sumup", 0)),
                               "base": 0.0, "since": None, "blink": bool(s.get("blink")),
                               "beep": bool(s.get("beep")), "setsec_until": 0.0})
        self.sel = int(tcfg.get("primary_program", 0) or 0) % 4
        self.dips = parse_dips(tcfg.get("primary_dips", "20 3F"))
        self.on_change = lambda: None     # the programs changed: PortManager saves them

    @staticmethod
    def _clamp(v):
        try:
            return max(0, min(int(v), LT_MAX_SECONDS))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _elapsed(p, now):
        e = p["base"] + (now - p["since"] if p["since"] is not None else 0.0)
        return min(int(e), LT_MAX_SECONDS)

    def _stop(self, p, now):
        if p["since"] is not None:
            p["base"] += now - p["since"]
            p["since"] = None

    def press(self, code: int) -> str:
        """Apply one button.  Returns what it did, for the log and the web page."""
        name = LT_BUTTON_NAMES.get(code)
        if name is None:
            return f"code {code:02X} ignored"
        now = time.monotonic()
        with self.lock:
            if name.startswith("program"):
                self.sel = int(name[-1]) - 1
                self.tcfg["primary_program"] = self.sel
                self.on_change()
                return f"{LT_BUTTON_LABELS[name]} selected"
            p = self.progs[self.sel]
            running = p["since"] is not None
            setsec = now < p["setsec_until"]
            locked = running and not (self.dips[0] & 0x20)          # DIP 9 OFF: no changes while running
            if name in ("total_up", "total_down", "sumup_up", "sumup_down") and locked:
                return f"{LT_BUTTON_LABELS[name]} ignored: running and DIP 9 (changes) is off"
            if name == "start_stop":
                if running:
                    self._stop(p, now)
                else:
                    p["since"] = now
            elif name in ("total_up", "total_down"):
                step = 1 if setsec else 60
                p["total"] = self._clamp(p["total"] + (step if name == "total_up" else -step))
                p["stored"] = p["total"]
                if setsec:
                    p["setsec_until"] = now + self.SET_SECONDS
            elif name in ("sumup_up", "sumup_down"):
                p["sumup"] = self._clamp(p["sumup"] + (60 if name == "sumup_up" else -60))
            elif name == "set_seconds":
                p["setsec_until"] = now + self.SET_SECONDS
            elif name == "repeat":
                self._stop(p, now)
                p["base"], p["total"] = 0.0, p["stored"]
            elif name == "clear":
                self._stop(p, now)
                p["base"], p["total"], p["sumup"] = 0.0, 0, 0
            elif name in ("blink", "beep"):
                p[name] = not p[name]
            self._remember()
            return (f"{LT_BUTTON_LABELS[name]}: P{self.sel + 1} total {fmt_time(p['total'])}, "
                    f"sum-up {fmt_time(p['sumup'])}, {'running' if p['since'] is not None else 'stopped'}")

    def set_total(self, secs: int) -> tuple:
        """A typed set time for the selected program.  Like Total +/-, it becomes the time
        Repeat goes back to."""
        with self.lock:
            p = self.progs[self.sel]
            if p["since"] is not None and not (self.dips[0] & 0x20):
                return False, "Set time ignored: running and DIP 9 (changes) is off"
            p["total"] = p["stored"] = self._clamp(secs)
            p["setsec_until"] = 0.0
            self._remember()
            return True, (f"Set time: P{self.sel + 1} = {fmt_time(p['total'])}, "
                          f"{'running' if p['since'] is not None else 'stopped'}")

    def _remember(self):
        """Keep the set times in cfg, so "Save all settings" carries them to the next start."""
        self.tcfg["primary_programs"] = [{"total": p["stored"], "sumup": p["sumup"],
                                          "blink": p["blink"], "beep": p["beep"]} for p in self.progs]
        self.on_change()

    def snapshot(self):
        with self.lock:
            return copy.deepcopy({k: self.tcfg[k] for k in ("primary_programs", "primary_program")
                                  if k in self.tcfg})

    def frame(self) -> bytes:
        now = time.monotonic()
        blocks = []
        with self.lock:
            for p in self.progs:
                left = p["setsec_until"] - now
                flags = ((1 if p["since"] is not None else 0) | (2 if p["blink"] else 0)
                         | (4 if p["beep"] else 0) | (8 if left > 0 else 0))
                blocks.append({"flags": flags, "setsec": max(0, math.ceil(left)) if left > 0 else 0,
                               "total": p["total"], "sumup": p["sumup"],
                               "elapsed": self._elapsed(p, now)})
            return lt_status_frame(self.sel, blocks, self.dips, int(time.time() * 10) % 10)


class LimitimerPrimaryLink(SerialLink):
    """timer.role = "primary": the PC takes the Primary PRO's place on the bus.

    Sends the poll and a status frame alternately, ~90 ms apart (one cycle ~180 ms, as a PRO
    does), listens in the gaps for a Secondary PRO's button messages and obeys them, and
    feeds its own frames to the clock.  Displays fall back to their own time-of-day clock
    after 4 s without a frame, so the loop never pauses that long.

    There must be no other Primary on the line: a PRO with DIP 1 ON would talk over us.  If
    status frames that aren't ours turn up, the port status says so.
    """

    GAP = 0.09

    def __init__(self, port, on_line, state: ShowState, engine: LimitimerEngine):
        super().__init__("timer", port, 19200, on_line, state, protocol="rs485", lt_mode="primary")
        self.engine = engine

    def press(self, name: str):
        if name not in LT_BUTTONS:
            return False, f"unknown button {name}"
        what = self.engine.press(LT_BUTTONS[name])
        self.on_result(what, True)
        return True, what

    def set_time(self, secs: int):
        ok, what = self.engine.set_total(secs)
        self.on_result(what, ok)
        return ok, what

    def _heard(self, press):
        what = self.engine.press(press["code"])
        logging.info("primary: Secondary pressed %s", what)

    def _session(self, ser):
        ser.timeout = 0.005
        self._status(f"{self.port} PRIMARY: sending")
        dec = Limitimer485()
        mine = deque(maxlen=6)
        warned = False
        nxt = time.monotonic()
        send_poll = True
        while not self.stop_evt.is_set():
            out = LT_POLL if send_poll else self.engine.frame()
            ser.write(out)
            ser.flush()
            if not send_poll:
                mine.append(out)
                d = Limitimer485.decode(out)
                d["beats"], d["bytes"] = 1, out
                self.on_status(d)
            send_poll = not send_poll
            nxt += self.GAP
            if nxt < time.monotonic() - 1.0:           # fell far behind (PC was busy): catch up
                nxt = time.monotonic() + self.GAP
            while not self.stop_evt.is_set() and time.monotonic() < nxt:
                data = ser.read(ser.in_waiting or 1)
                if not data:
                    continue
                for fr in dec.feed(data):
                    if fr["bytes"] in mine:
                        continue                       # our own frame, echoed by the adapter
                    with self.state.lock:
                        self.state.foreign_at = time.time()
                    if not warned:
                        warned = True
                        self._status(f"{self.port} PRIMARY: ANOTHER PRIMARY ON THE LINE - "
                                     "set that PRO's DIP 1 OFF")
                        logging.warning("primary: status frames that aren't ours: %s", fr["bytes"].hex(" "))
                self._buttons(dec)
            if warned and time.time() - self.state.foreign_at > 5.0:
                warned = False
                self._status(f"{self.port} PRIMARY: sending")


# --------------------------------------------------------------------------- PerfectCue USB keys

VK_NAMES = {"right": 0x27, "left": 0x25, "up": 0x26, "down": 0x28, "page down": 0x22, "pagedown": 0x22,
            "page up": 0x21, "pageup": 0x21, "space": 0x20, "return": 0x0D, "enter": 0x0D,
            ".": 0xBE, ",": 0xBC, "home": 0x24, "end": 0x23, "tab": 0x09, "backspace": 0x08}


def vk_for(name: str):
    n = name.strip().lower()
    if n in VK_NAMES:
        return VK_NAMES[n]
    if len(n) == 1 and (n.isalpha() or n.isdigit()):
        return ord(n.upper())
    if n.startswith("f") and n[1:].isdigit() and 1 <= int(n[1:]) <= 24:
        return 0x70 + int(n[1:]) - 1          # F1..F24
    return None


class GlobalCueKeys(threading.Thread):
    """Windows low-level keyboard hook: catches the PerfectCue keystrokes even when another
    program has focus.  Keys still pass through to that program (e.g. PowerPoint)."""

    def __init__(self, keymap: dict, dispatch):
        super().__init__(daemon=True, name="cue-keys")
        self.vk_to_kind = {}
        for kind in ("forward", "back", "blank"):
            for name in keymap.get(kind, []):
                vk = vk_for(name)
                if vk is not None:
                    self.vk_to_kind[vk] = kind
        self.dispatch = dispatch
        self.ok = False

    def run(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            LRESULT = ctypes.c_ssize_t

            class KBDLLHOOKSTRUCT(ctypes.Structure):
                _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                            ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                            ("dwExtraInfo", ctypes.c_size_t)]

            HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
            user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
            user32.CallNextHookEx.restype = LRESULT
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
            user32.SetWindowsHookExW.restype = wintypes.HHOOK
            WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
            held = set()

            def proc(n_code, w_param, l_param):
                if n_code == 0:
                    kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    kind = self.vk_to_kind.get(kb.vkCode)
                    if kind:
                        if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            if kb.vkCode not in held:          # ignore auto-repeat
                                held.add(kb.vkCode)
                                self.dispatch.cue_event(kind, "usb-global")
                        else:
                            held.discard(kb.vkCode)
                return user32.CallNextHookEx(None, n_code, w_param, l_param)

            self._proc = HOOKPROC(proc)                      # keep a reference alive
            hook = user32.SetWindowsHookExW(13, self._proc, None, 0)   # WH_KEYBOARD_LL
            if not hook:
                logging.warning("global cue keys: hook failed (error %s)", ctypes.get_last_error())
                return
            self.ok = True
            logging.info("global cue keys active: %s", self.vk_to_kind)
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:  # noqa: BLE001 - never take the clock down
            logging.warning("global cue keys unavailable: %s", e)


# --------------------------------------------------------------------------- web control

MSG_COLORS = {"white": (255, 255, 255), "yellow": (255, 196, 0), "red": (255, 45, 45),
              "green": (0, 220, 90), "cyan": (60, 200, 255)}


def local_ip() -> str:
    """Best guess at this machine's LAN address (no traffic is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))
            return sk.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class StateHub(threading.Thread):
    """Watches the clock and pushes every change straight out to the open event streams.
    The serial threads set state.pulse, so a cue press or a new time leaves here at once;
    a short tick in between keeps the countdown and the time of day moving."""

    TICK = 0.1

    def __init__(self, renderer, state: ShowState):
        super().__init__(daemon=True, name="web-push")
        self.r, self.state = renderer, state
        self.clients: set[queue.Queue] = set()
        self.lock = threading.Lock()
        self.stop_evt = threading.Event()
        self.watched = threading.Event()          # at least one page has the stream open
        self.last_obj = None
        self.last_json = None

    def subscribe(self) -> queue.Queue:
        q = queue.Queue(maxsize=16)
        with self.lock:
            self.clients.add(q)
            self.watched.set()
        if self.last_json is not None:
            q.put_nowait(self.last_json)          # hand the newcomer the current picture
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.clients.discard(q)
            if not self.clients:
                self.watched.clear()

    def _broadcast(self, data):
        with self.lock:
            clients = list(self.clients)
        for q in clients:
            try:
                q.put_nowait(data)
            except queue.Full:                    # a stuck client never holds up the show
                try:
                    q.get_nowait()
                    q.put_nowait(data)
                except (queue.Empty, queue.Full):
                    pass

    def stop(self):
        self.stop_evt.set()
        self.watched.set()
        self.state.pulse.set()
        self._broadcast(None)                     # tells the open streams to close

    def run(self):
        while not self.stop_evt.is_set():
            if not self.watched.is_set():         # no page is listening: nothing to work out
                self.watched.wait(1.0)
                continue
            self.state.pulse.clear()
            try:
                payload = self.r.web_state()
            except Exception as e:  # noqa: BLE001 - never take the clock down
                logging.debug("web push: %s", e)
                self.state.pulse.wait(0.5)
                continue
            compare = {k: v for k, v in payload.items() if k != "now"}
            if compare != self.last_obj:
                self.last_obj = compare
                self.last_json = json.dumps(payload)
                self._broadcast(self.last_json)
            self.state.pulse.wait(self.TICK)


class WebControl(threading.Thread):
    """Tiny HTTP server: GET / (control page), GET /api/events (live push), GET /api/state,
    GET /api/ports, POST /api/cmd.  Commands are queued and executed on the clock's own
    thread between frames."""

    def __init__(self, renderer, port: int, password: str = ""):
        super().__init__(daemon=True, name="web")
        self.r, self.port, self.password = renderer, int(port), password or ""
        self.httpd = None
        self.hub = None
        self.error = None

    # ---- the socket is opened here, on the caller's thread, so "port in use" is reported
    def bind(self):
        from http.server import ThreadingHTTPServer
        self.hub = StateHub(self.r, self.r.state)
        self.httpd = ThreadingHTTPServer(("0.0.0.0", self.port), self._handler())
        self.httpd.daemon_threads = True
        return self.httpd

    def stop(self):
        if self.hub is not None:
            self.hub.stop()
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
            except Exception:  # noqa: BLE001
                pass
            try:
                self.httpd.server_close()
            except Exception:  # noqa: BLE001
                pass

    def run(self):
        if self.httpd is None:
            try:
                self.bind()
            except OSError as e:
                self.error = str(e)
                logging.warning("web control could not start on port %d: %s", self.port, e)
                return
        self.hub.start()
        logging.info("web control on http://%s:%d/", local_ip(), self.port)
        try:
            self.httpd.serve_forever(poll_interval=0.5)
        except OSError as e:
            self.error = str(e)
            logging.warning("web control stopped: %s", e)
        finally:
            self.hub.stop()

    def _handler(self):
        from http.server import BaseHTTPRequestHandler
        from webui import WEB_UI
        ctl = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):          # keep the console quiet
                pass

            def _auth(self):
                if not ctl.password:
                    return True
                h = self.headers.get("Authorization", "")
                if h.startswith("Basic "):
                    try:
                        _, pw = base64.b64decode(h[6:]).decode("utf-8", "replace").split(":", 1)
                        if pw == ctl.password:
                            return True
                    except ValueError:
                        pass
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="Czechit Clock"')
                self.end_headers()
                return False

            def _send(self, code, body, ctype="application/json"):
                data = body if isinstance(body, bytes) else body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _events(self):
                """Server-sent events: one 'data:' line per change, for as long as the page is open."""
                hub = ctl.hub
                if hub is None:
                    self._send(503, json.dumps({"ok": False, "error": "not ready"}))
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Connection", "close")
                self.end_headers()
                q = hub.subscribe()
                try:
                    self.wfile.write(b"retry: 1000\n\n")
                    self.wfile.flush()
                    while not hub.stop_evt.is_set():
                        try:
                            data = q.get(timeout=15)
                        except queue.Empty:
                            self.wfile.write(b": ping\n\n")   # keeps proxies from timing out
                            self.wfile.flush()
                            continue
                        if data is None:
                            break
                        self.wfile.write(b"data: " + data.encode("utf-8") + b"\n\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
                    pass                                     # page closed / network dropped
                finally:
                    hub.unsubscribe(q)

            def do_GET(self):
                if not self._auth():
                    return
                path = self.path.split("?")[0].rstrip("/") or "/"
                if path in ("/", "/index.html"):
                    self._send(200, WEB_UI, "text/html; charset=utf-8")
                elif path == "/api/events":
                    self._events()
                elif path == "/api/state":
                    self._send(200, json.dumps(ctl.r.web_state()))
                elif path == "/api/ports":
                    self._send(200, json.dumps({"ports": PortManager.available()}))
                else:
                    self._send(404, json.dumps({"ok": False, "error": "not found"}))

            def do_POST(self):
                if not self._auth():
                    return
                if self.path.split("?")[0].rstrip("/") != "/api/cmd":
                    self._send(404, json.dumps({"ok": False, "error": "not found"}))
                    return
                try:
                    n = int(self.headers.get("Content-Length", "0") or 0)
                    body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
                    if not isinstance(body, dict) or "cmd" not in body:
                        raise ValueError("missing cmd")
                except (ValueError, json.JSONDecodeError) as e:
                    self._send(400, json.dumps({"ok": False, "error": f"bad request: {e}"}))
                    return
                ctl.r.web_cmds.put(body)
                self._send(200, json.dumps({"ok": True}))

        return Handler


# --------------------------------------------------------------------------- ports + settings

class PortManager:
    """Owns the two serial readers so ports can be changed while the clock is running."""

    ROLES = ("timer", "cue")

    def __init__(self, cfg: dict, dispatch, state: ShowState, simulated: bool = False,
                 config_path: str | None = None):
        self.cfg, self.dispatch, self.state = cfg, dispatch, state
        self.simulated = simulated
        self.links: dict[str, SerialLink] = {}
        # Primary mode's timer lives here, so it keeps counting across port changes
        self.engine = LimitimerEngine(cfg["timer"])
        # ...and its four programs are written to config.json by themselves, shortly after
        # any change, so a restart never loses them (other settings still wait for Save)
        self.config_path = config_path
        self._dirty = threading.Event()
        if not simulated:
            self.engine.on_change = self._dirty.set
            threading.Thread(target=self._program_saver, daemon=True, name="program-saver").start()

    def _program_saver(self):
        while True:
            self._dirty.wait()
            time.sleep(0.5)                   # a run of presses becomes one write
            self.flush_programs()

    def flush_programs(self):
        """Write the Primary programs now, if anything changed since the last write."""
        if not self._dirty.is_set():
            return
        self._dirty.clear()
        try:
            save_primary_programs(self.engine.snapshot(), self.config_path)
        except Exception as e:  # noqa: BLE001 - never take the clock down over a save
            logging.warning("could not save the Primary programs: %s", e)

    @staticmethod
    def available():
        """[(device, description)] for every COM port Windows currently sees."""
        if list_ports is None:
            return []
        out = []
        for p in sorted(list_ports.comports(), key=lambda p: (len(p.device), p.device)):
            if sys.platform == "darwin":
                # macOS lists every port twice (tty.* and cu.*); cu.* is the one to open
                if p.device.startswith("/dev/tty.") or "Bluetooth-Incoming" in p.device \
                        or "debug-console" in p.device:
                    continue
            desc = p.description or ""
            if desc.startswith(p.device):          # "COM5 (COM5)" style descriptions
                desc = desc[len(p.device):].strip(" -()")
            out.append((p.device, desc.replace(f"({p.device})", "").strip()))
        return out

    def start_all(self):
        if self.simulated:
            with self.state.lock:
                self.state.port_status = {"timer": "SIMULATOR", "cue": "SIMULATOR"}
            return
        for role in self.ROLES:
            self.apply(role)

    def apply(self, role: str):
        """(Re)start one reader from the current cfg[role]."""
        old = self.links.pop(role, None)
        if old is not None:
            old.stop_evt.set()
            old.join(timeout=2.5)
        pc = self.cfg[role]
        with self.state.lock:
            if role == "timer":
                self.state.timer_rx = 0.0
            else:
                self.state.cue_rx = 0.0
        if self.simulated:
            return
        if serial is None:
            with self.state.lock:
                self.state.port_status[role] = "pyserial missing"
            return
        cue_off = role == "cue" and not self.cfg.get("perfectcue", {}).get("enabled", True)
        if cue_off or not pc.get("enabled") or not pc.get("port"):
            with self.state.lock:
                self.state.port_status[role] = "off"
            return
        mode = lt_role(self.cfg) if role == "timer" else "listen"
        if mode == "primary":
            link = LimitimerPrimaryLink(pc["port"], self.dispatch, self.state, self.engine)
        else:
            # sending as a Secondary needs the RJ45 bus itself: 19200, binary frames
            baud = 19200 if mode == "secondary" else int(pc.get("baud", 9600))
            link = SerialLink(role, pc["port"], baud, self.dispatch, self.state,
                              protocol=str(pc.get("protocol", "auto")).lower(), lt_mode=mode)
        self.links[role] = link
        link.start()

    def press(self, name: str):
        """A Limitimer button from the web page.  Returns (ok, message)."""
        mode = lt_role(self.cfg)
        if mode == "listen":
            return False, "Limitimer mode is Listen only: pick Secondary or Primary first"
        if self.simulated:
            return False, "not available with --sim / --replay"
        link = self.links.get("timer")
        if link is None or not link.is_alive():
            return False, "the Limitimer port is off"
        return link.press(name)

    def cue_press(self, name: str):
        """A PerfectCue button from the web API.  Returns (ok, message)."""
        if self.simulated:
            return False, "not available with --sim / --replay"
        link = self.links.get("cue")
        if link is None or not link.is_alive():
            return False, "the PerfectCue port is off"
        if link.baud == 9600 or str(self.cfg["cue"].get("protocol", "auto")).lower() == "ascii":
            return False, "sending needs the PerfectCue RJ45 direct (19200), not the TP-2000X adapter"
        return link.cue_press(name)

    def set_time(self, text):
        """A typed set time from the web page.  Returns (ok, message)."""
        secs, why = parse_set_time(text)
        if secs is None:
            return False, why
        mode = lt_role(self.cfg)
        if mode == "listen":
            return False, "Limitimer mode is Listen only: pick Secondary or Primary first"
        if self.simulated:
            return False, "not available with --sim / --replay"
        link = self.links.get("timer")
        if link is None or not link.is_alive():
            return False, "the Limitimer port is off"
        return link.set_time(secs)


CONFIG_WRITE_LOCK = threading.Lock()


def _write_config(raw: dict, path: str):
    """Write config.json whole or not at all: a crash mid-write never leaves half a file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=2)
    os.replace(tmp, path)


def save_primary_programs(progs: dict, path: str | None):
    """Write only timer.primary_programs / primary_program into config.json."""
    path = path or os.path.join(app_dir(), "config.json")
    with CONFIG_WRITE_LOCK:
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            raw = {}
        raw.setdefault("timer", {}).update(progs)
        _write_config(raw, path)


def save_settings(cfg: dict, path: str | None):
    """Write the settings the in-app panel changes back to config.json (other keys untouched)."""
    with CONFIG_WRITE_LOCK:
        _save_settings(cfg, path)


def _save_settings(cfg: dict, path: str | None):
    path = path or os.path.join(app_dir(), "config.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    _put_settings(raw, cfg)
    _write_config(raw, path)
    logging.info("settings saved to %s", path)


def settings_snapshot(cfg: dict) -> dict:
    """Exactly what save_settings would write, for telling whether anything changed."""
    return copy.deepcopy(_put_settings({}, cfg))


def _put_settings(raw: dict, cfg: dict) -> dict:
    """Copy the remembered settings from cfg into raw (a config.json dict); returns raw."""
    for role in ("timer", "cue"):
        raw.setdefault(role, {})
        for k in ("enabled", "port", "baud"):
            raw[role][k] = cfg[role][k]
    raw["timer"]["role"] = lt_role(cfg)
    for k in ("primary_programs", "primary_program"):
        if k in cfg["timer"]:
            raw["timer"][k] = copy.deepcopy(cfg["timer"][k])
    disp = raw.setdefault("display", {})
    raw.setdefault("perfectcue", {})["enabled"] = bool(cfg.get("perfectcue", {}).get("enabled", True))
    for k in ("traffic_lights", "stop_at_zero", "progress_bar", "idle_show_clock", "primary_field",
              "show_text", "index", "mode", "cue_panel_scale", "show_blank"):
        disp[k] = cfg["display"][k]
    raw.setdefault("web", {})["port"] = clamp_web_port(cfg.get("web", {}).get("port", DEFAULT_WEB_PORT))
    disp.setdefault("colors", {})["background"] = list(cfg["display"]["colors"]["background"])
    if "text" in cfg["display"]:
        disp["text"] = dict(cfg["display"]["text"])
    return raw


BAUD_CHOICES = [9600, 19200, 38400, 57600, 115200, 4800, 2400]
CUE_SCALES = [0.5, 0.6, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5]
# the Settings dropdown offers these; any other port can be typed in (Settings or web page)
WEB_PORT_CHOICES = [80, 1080, 8000, 8080, 8081, 8088, 8090, 8800, 8888, 9000, 9090]
DEFAULT_WEB_PORT = 8080


def clamp_web_port(v) -> int:
    """Any usable TCP port, or the default if it is not a number."""
    try:
        v = int(v)
    except (TypeError, ValueError):
        return DEFAULT_WEB_PORT
    return min(65535, max(1, v))


def clamp_cue_scale(v) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 1.0
    return round(min(2.5, max(0.5, v)), 2)


def step_cue_scale(cur: float, step: int) -> float:
    """Next / previous entry in CUE_SCALES from the current value (which may be off-list)."""
    if step > 0:
        return next((x for x in CUE_SCALES if x > cur + 1e-6), CUE_SCALES[-1])
    return next((x for x in reversed(CUE_SCALES) if x < cur - 1e-6), CUE_SCALES[0])


class SettingsPanel:
    """In-window settings: COM ports, baud, display options.  S / F2 / right-click opens it."""

    def __init__(self, renderer):
        self.r = renderer
        self.open = False
        self.sel = 0
        self.ports = []
        self.draft = None
        self.hits = []
        self.msg = ""
        self.typing = None          # row key being typed into (the web port)
        self.menu = None            # open dropdown: {row, opts, pick, scroll}
        self.menu_hits = []
        self._menu_anchor = None

    # ---- rows: (key, label)
    ROWS = [("timer_port", "Limitimer port"), ("timer_baud", "Limitimer baud"),
            ("timer_role", "Limitimer mode"),
            ("perfectcue", "PerfectCue"),
            ("cue_port", "PerfectCue port"), ("cue_baud", "PerfectCue baud"),
            ("cue_scale", "PerfectCue buttons"), ("blank_btn", "BLANK button"),
            ("background", "Background"), ("lights", "Traffic lights"), ("bar", "Progress bar"),
            ("stop", "Stop at zero"), ("idle", "No timer data"), ("text", "On-screen text"),
            ("mode", "Start in"), ("display", "Display"), ("web_port", "Web port")]

    def show(self):
        r = self.r
        self.refresh_ports()
        self.draft = {
            "timer_port": r.cfg["timer"]["port"] if r.cfg["timer"].get("enabled") else "",
            "timer_baud": int(r.cfg["timer"].get("baud", 9600)),
            "timer_role": lt_role(r.cfg),
            "cue_port": r.cfg["cue"]["port"] if r.cfg["cue"].get("enabled") else "",
            "cue_baud": int(r.cfg["cue"].get("baud", 9600)),
            "background": tuple(r.c["background"]),
            "lights": r.show_lights,
            "stop": r.stop_at_zero,
            "bar": r.show_progress,
            "idle": r.idle_clock,
            "text": r.show_text,
            "perfectcue": r.cue_enabled,
            "cue_scale": r.cue_scale,
            "blank_btn": r.show_blank,
            "mode": "fullscreen" if r.fullscreen else "window",
            "display": r.display_index,
            "web_port": r.web_port,
        }
        self.sel, self.msg, self.open = 0, "", True
        self.typing, self.menu = None, None
        r.pg.mouse.set_visible(True)

    def close(self):
        self.open = False
        self.menu = None
        r = self.r
        r.pg.mouse.set_visible(not (r.fullscreen and r.d["hide_cursor"]))

    def refresh_ports(self):
        self.ports = PortManager.available()

    def _options(self, key):
        """[(value, label)] - everything this row can be set to.  The dropdown lists these and
        the row shows the label of the one in the draft."""
        dr = self.draft or {}
        cur = dr.get(key)
        if key in ("timer_port", "cue_port"):
            opts = [("", "OFF")]
            for p, desc in self.ports:
                opts.append((p, f"{p}  -  {desc}" if desc else p))
            if cur and cur not in [v for v, _ in opts]:
                opts.append((cur, f"{cur}  (not connected)"))   # configured but unplugged
            return opts
        if key in ("timer_baud", "cue_baud"):
            return [(b, str(b)) for b in BAUD_CHOICES]
        if key == "timer_role":
            return [(m, LT_ROLE_LABELS[m].upper()) for m in LT_ROLES]
        if key == "background":
            return [(p, self.r._bg_name(p)) for p in self.r.bg_presets]
        if key == "perfectcue":
            return [(True, "ON"), (False, "OFF  (timer only)")]
        if key in ("lights", "bar", "stop"):
            return [(True, "ON"), (False, "OFF")]
        if key == "blank_btn":
            return [(True, "SHOWN (half width)"), (False, "HIDDEN")]
        if key == "idle":
            return [(True, "SHOW TIME OF DAY"), (False, "SHOW 'WAITING FOR TIMER'")]
        if key == "text":
            return [(True, "SHOWN (pick items on the web page)"), (False, "ALL HIDDEN")]
        if key == "cue_scale":
            vals = sorted(set(CUE_SCALES) | {clamp_cue_scale(cur)})
            return [(v, f"{round(v * 100)} %") for v in vals]
        if key == "mode":
            return [("window", "WINDOW"), ("fullscreen", "FULLSCREEN")]
        if key == "display":
            sizes = self.r.pg.display.get_desktop_sizes()
            return [(i, f"{i}   ({w} x {h})" + ("   main" if i == 0 else ""))
                    for i, (w, h) in enumerate(sizes)]
        if key == "web_port":
            vals = sorted(set(WEB_PORT_CHOICES) | {int(cur or DEFAULT_WEB_PORT), self.r.web_port})
            return [(v, f"{v}" + ("   (running now)" if v == self.r.web_port else "")) for v in vals]
        return []

    def _cycle(self, key, step):
        """Left / Right: step to the next entry without opening the list."""
        opts = [v for v, _ in self._options(key)]
        if not opts:
            return
        cur = self.draft[key]
        i = opts.index(cur) if cur in opts else 0
        self.draft[key] = opts[(i + step) % len(opts)]
        self.msg = ""

    def _label_for(self, key):
        cur = self.draft[key]
        for v, label in self._options(key):
            if v == cur and type(v) is type(cur):
                return label
        return str(cur)

    def _value_text(self, key):
        if key == "web_port":
            port = self.draft[key] or ""
            if self.typing == "web_port":
                return f"{port}_"                    # typing a port number
            if self.r.web is None:
                return f"{port}   (web control off)"
            return f"{port}" + ("   (running now)" if port == self.r.web_port else "   (not applied yet)")
        return self._label_for(key)

    # ---- dropdown
    def open_menu(self, i):
        key = self.ROWS[i][0]
        opts = self._options(key)
        if not opts:
            return
        vals = [v for v, _ in opts]
        cur = self.draft[key]
        self.sel, self.typing, self.msg = i, None, ""
        self.menu = {"row": i, "opts": opts, "pick": vals.index(cur) if cur in vals else 0, "scroll": 0}

    def close_menu(self, pick=False):
        m, self.menu = self.menu, None
        if m and pick:
            self.draft[self.ROWS[m["row"]][0]] = m["opts"][m["pick"]][0]
            self.msg = ""

    def wheel(self, dy):
        if self.menu is not None:
            self.menu["scroll"] -= dy
        else:
            self.sel = (self.sel - dy) % len(self.ROWS)

    def _status(self, key):
        """Live status next to the port rows."""
        role = "timer" if key.startswith("timer") else "cue"
        st = self.r.state
        with st.lock:
            text = st.port_status.get(role, "")
            rx = st.timer_rx if role == "timer" else st.cue_rx
        if rx and time.time() - rx < 3:
            return "RECEIVING DATA", self.r.c["green"]
        if "open" in text:
            return "open, no data yet", self.r.c["yellow"]
        if text in ("", "off"):
            return "", self.r.c["label"]
        return text, self.r.c["red"]

    def apply_and_save(self):
        r, dr = self.r, self.draft
        if dr["timer_port"] and dr["timer_port"] == dr["cue_port"]:
            self.msg = "Limitimer and PerfectCue can't use the same COM port"
            return
        self.typing = None
        port = clamp_web_port(dr["web_port"] or DEFAULT_WEB_PORT)
        dr["web_port"] = port
        if port != r.web_port:
            ok, why = r.start_web(port)
            if not ok and r.web is not None:
                self.msg = why          # the page is running and can't move: nothing is saved
                return
            if ok:
                r._toast = (f"WEB CONTROL  {r.web_url}", time.time() + 4.0)
            else:                        # web control is off: just remember the port for next start
                r.web_port = r.cfg.setdefault("web", {})["port"] = port
        changed = []
        for role in ("timer", "cue"):
            new = {"enabled": bool(dr[f"{role}_port"]),
                   "port": dr[f"{role}_port"] or r.cfg[role].get("port", ""),
                   "baud": dr[f"{role}_baud"]}
            if role == "timer":
                new["role"] = dr["timer_role"]
            if any(r.cfg[role].get(k) != v for k, v in new.items()):
                r.cfg[role].update(new)
                changed.append(role)
        for role in changed:
            r.ports.apply(role)
        r.c["background"] = dr["background"]
        r.cfg["display"]["colors"]["background"] = list(dr["background"])
        r.show_lights = r.cfg["display"]["traffic_lights"] = dr["lights"]
        r.stop_at_zero = r.cfg["display"]["stop_at_zero"] = dr["stop"]
        r.show_progress = r.cfg["display"]["progress_bar"] = dr["bar"]
        r.idle_clock = r.cfg["display"]["idle_show_clock"] = dr["idle"]
        r.show_text = r.cfg["display"]["show_text"] = dr["text"]
        r.set_cue_scale(dr["cue_scale"])
        r.show_blank = r.cfg["display"]["show_blank"] = dr["blank_btn"]
        if dr["perfectcue"] != r.cue_enabled:
            r.set_cue_enabled(dr["perfectcue"])
        r.cfg["display"]["mode"] = dr["mode"]
        r.cfg["display"]["index"] = dr["display"]
        try:
            save_settings(r.cfg, r.args.config)
            r._toast = ("SETTINGS SAVED", time.time() + 2.0)
        except OSError as e:
            r._toast = (f"Could not save config.json: {e}", time.time() + 4.0)
        self.close()
        moved = dr["display"] != r.display_index
        if moved or (dr["mode"] == "fullscreen") != r.fullscreen:
            if not r.fullscreen:
                r._remember_window()
            if moved:
                r.window_pos = None          # centre on the new display
            r.display_index = dr["display"]
            r.fullscreen = dr["mode"] == "fullscreen"
            r._open()

    # ---- input
    def key(self, ev):
        pg = self.r.pg
        k = ev.key
        key = self.ROWS[self.sel][0]
        typed = getattr(ev, "unicode", "")
        if self.menu is not None:                    # the dropdown has the keyboard
            m = self.menu
            if key == "web_port" and typed.isdigit():
                self.close_menu()                    # typing a port closes the list
            else:
                if k in (pg.K_ESCAPE, pg.K_LEFT):
                    self.close_menu()
                elif k in (pg.K_RETURN, pg.K_KP_ENTER, pg.K_SPACE, pg.K_RIGHT):
                    self.close_menu(pick=True)
                elif k == pg.K_UP:
                    m["pick"] = (m["pick"] - 1) % len(m["opts"])
                elif k in (pg.K_DOWN, pg.K_TAB):
                    m["pick"] = (m["pick"] + 1) % len(m["opts"])
                elif k == pg.K_HOME:
                    m["pick"] = 0
                elif k == pg.K_END:
                    m["pick"] = len(m["opts"]) - 1
                elif k in (pg.K_F5, pg.K_r) and key in ("timer_port", "cue_port"):
                    self.close_menu()
                    self.refresh_ports()
                    self.open_menu(self.sel)
                    self.msg = f"Found {len(self.ports)} COM port(s)"
                return
        if key == "web_port" and k not in (pg.K_ESCAPE, pg.K_RETURN, pg.K_KP_ENTER):
            ch = getattr(ev, "unicode", "")
            if ch.isdigit():                       # type any port number
                cur = str(self.draft[key]) if self.typing == key else ""
                self.draft[key] = min(65535, int((cur + ch)[:5]))
                self.typing, self.msg = key, ""
                return
            if k == pg.K_BACKSPACE:
                cur = str(self.draft[key])[:-1] if self.typing == key else ""
                self.draft[key] = int(cur or 0)
                self.typing, self.msg = key, ""
                return
        self.typing = None
        if k == pg.K_ESCAPE:
            self.close()
        elif k in (pg.K_RETURN, pg.K_KP_ENTER):
            self.apply_and_save()
        elif k == pg.K_UP:
            self.sel = (self.sel - 1) % len(self.ROWS)
        elif k in (pg.K_DOWN, pg.K_TAB):
            self.sel = (self.sel + 1) % len(self.ROWS)
        elif k == pg.K_LEFT:
            self._cycle(key, -1)
        elif k == pg.K_RIGHT:
            self._cycle(key, +1)
        elif k == pg.K_SPACE:
            self.open_menu(self.sel)
        elif k in (pg.K_F5, pg.K_r):
            self.refresh_ports()
            self.msg = f"Found {len(self.ports)} COM port(s)"

    def click(self, pos):
        if self.menu is not None:                    # a click goes to the open list, or closes it
            for rect, idx in self.menu_hits:
                if rect.collidepoint(pos):
                    self.menu["pick"] = idx
                    self.close_menu(pick=True)
                    return
            self.close_menu()
            return
        for rect, action in reversed(self.hits):     # buttons are drawn after their row
            if rect.collidepoint(pos):
                kind, arg = action
                self.typing = None
                if kind == "row":
                    self.sel = arg
                elif kind == "open":
                    self.open_menu(arg)
                elif kind == "save":
                    self.apply_and_save()
                elif kind == "cancel":
                    self.close()
                elif kind == "refresh":
                    self.refresh_ports()
                    self.msg = f"Found {len(self.ports)} COM port(s)"
                return

    def _draw_menu(self, panel, u, fs):
        """The open dropdown: the whole list, over the panel, scrolled to the current choice."""
        r, pg = self.r, self.r.pg
        m, anchor = self.menu, self._menu_anchor
        key = self.ROWS[m["row"]][0]
        opts, n = m["opts"], len(m["opts"])
        bw = 2
        item_h = max(20, min(int(anchor.height * 1.05), int(58 * u)))
        gap = max(4, int(6 * u))
        room_below = panel.bottom - gap - (anchor.bottom + gap)
        room_above = (anchor.top - gap) - (panel.top + gap)
        vis = max(1, min(n, max(room_below, room_above) // item_h))
        menu_h = vis * item_h + 2 * bw
        width = min(max(anchor.width, int(300 * u)), panel.width - 4 * gap)
        x = max(panel.left + gap, min(anchor.left, panel.right - gap - width))
        below = room_below >= menu_h or room_below >= room_above
        y = (anchor.bottom + gap) if below else (anchor.top - gap - menu_h)
        y = max(panel.top + gap, min(y, panel.bottom - gap - menu_h))
        # keep the highlighted entry on screen
        m["scroll"] = max(0, min(m["scroll"], n - vis))
        if m["pick"] < m["scroll"]:
            m["scroll"] = m["pick"]
        elif m["pick"] >= m["scroll"] + vis:
            m["scroll"] = m["pick"] - vis + 1

        box = pg.Rect(x, y, width, menu_h)
        shadow = pg.Surface(box.inflate(16, 16).size, pg.SRCALPHA)
        pg.draw.rect(shadow, (0, 0, 0, 120), shadow.get_rect(), border_radius=14)
        r.screen.blit(shadow, box.inflate(16, 16).topleft)
        pg.draw.rect(r.screen, (36, 38, 45), box, border_radius=10)
        pg.draw.rect(r.screen, (125, 130, 145), box, bw, border_radius=10)

        self.menu_hits = []
        cur = self.draft[key]
        for j in range(m["scroll"], min(n, m["scroll"] + vis)):
            val, label = opts[j]
            it = pg.Rect(box.left + bw, box.top + bw + (j - m["scroll"]) * item_h,
                         box.width - 2 * bw, item_h)
            self.menu_hits.append((it, j))
            if j == m["pick"]:
                pg.draw.rect(r.screen, (56, 94, 150), it.inflate(-6, -3), border_radius=7)
            tx = it.left + 14
            if val == cur and type(val) is type(cur):     # a dot marks the current setting
                pg.draw.circle(r.screen, (120, 225, 160), (tx + 3, it.centery), max(3, int(5 * u)))
            tx += max(10, int(16 * u))
            if key == "background":
                sw = pg.Rect(0, 0, int(item_h * 0.5), int(item_h * 0.5))
                sw.midleft = (tx, it.centery)
                pg.draw.rect(r.screen, val, sw, border_radius=4)
                pg.draw.rect(r.screen, (120, 120, 120), sw, 1, border_radius=4)
                tx = sw.right + 12
            r.text(self._ellipsis(label, fs, it.right - tx - 16), fs, (255, 255, 255),
                   midleft=(tx, it.centery))
        if n > vis:                                        # slim scrollbar
            track = pg.Rect(box.right - max(5, int(8 * u)), box.top + bw + 4,
                            max(3, int(4 * u)), menu_h - 2 * bw - 8)
            pg.draw.rect(r.screen, (70, 72, 82), track, border_radius=3)
            kh = max(12, int(track.height * vis / n))
            ky = track.top + int((track.height - kh) * m["scroll"] / max(1, n - vis))
            pg.draw.rect(r.screen, (150, 155, 170), pg.Rect(track.left, ky, track.width, kh),
                         border_radius=3)

    def _ellipsis(self, txt, size, maxw):
        """Trim text to fit a width, with a trailing ... """
        f = self.r.font(size)
        if f.size(txt)[0] <= maxw:
            return txt
        while len(txt) > 4 and f.size(txt + "...")[0] > maxw:
            txt = txt[:-1]
        return txt.rstrip() + "..."

    # ---- drawing
    def draw(self):
        r, pg, c = self.r, self.r.pg, self.r.c
        W, H = r.screen.get_size()
        u = min(W / 1920.0, H / 1080.0)
        ov = pg.Surface((W, H), pg.SRCALPHA)
        ov.fill((0, 0, 0, 225))
        r.screen.blit(ov, (0, 0))
        pw, ph = int(min(W - 40, 1500 * u + 200)), int(min(H - 30, 930 * u + 60))
        panel = pg.Rect(0, 0, pw, ph)
        panel.center = (W // 2, H // 2)
        pg.draw.rect(r.screen, (28, 28, 30), panel, border_radius=int(22 * u) + 4)
        pg.draw.rect(r.screen, (80, 80, 86), panel, 2, border_radius=int(22 * u) + 4)
        self.hits = []
        self._menu_anchor = None
        fs = max(14, int(34 * u))
        small = max(12, int(24 * u))
        x0 = panel.left + int(40 * u) + 8
        y = panel.top + int(30 * u) + 6
        r.text("SETTINGS", max(18, int(52 * u)), (255, 255, 255), topleft=(x0, y))
        rb = r.text("Refresh ports (R)", small, c["label"], topright=(panel.right - int(40 * u) - 8, y + 8))
        self.hits.append((rb.inflate(16, 10), ("refresh", None)))
        y += max(30, int(90 * u))
        # ---- footer: one line each for warnings, help and the web address, then the buttons.
        # Measured before the rows are drawn so nothing is laid on top of anything else.
        notes = []
        if not self.ports:
            notes.append(("No COM ports found - plug in the USB adapter and press R", c["red"]))
        if r.ports.simulated:
            notes.append(("Simulator running: port changes are saved but not opened", c["yellow"]))
        if self.menu is not None:
            hint = "Up/Down: pick   Enter or click: choose   Esc: back to the settings"
        else:
            hint = ("Up/Down: row   Space or click: open the list   Left/Right: quick change   "
                    "R: rescan ports   digits: type a web port")
        notes.append((self.msg or hint, c["yellow"] if self.msg else c["label"]))
        if r.web_url:
            notes.append((f"Web control: {r.web_url}", c["label"]))
        line_h = small + max(5, int(9 * u))
        bw, bh = max(120, int(300 * u)), max(34, int(72 * u))
        margin = max(14, int(30 * u))
        footer_h = margin + bh + max(10, int(18 * u)) + line_h * len(notes)
        avail = panel.bottom - footer_h - y
        row_h = max(18, min(int(70 * u), avail // len(self.ROWS)))
        fs = min(fs, max(11, int(row_h * 0.5)))
        label_w = int(pw * 0.24)
        val_w = int(pw * 0.50)
        for i, (key, label) in enumerate(self.ROWS):
            row = pg.Rect(panel.left + 12, y, pw - 24, row_h - 6)
            if i == self.sel:
                pg.draw.rect(r.screen, (50, 54, 64), row, border_radius=10)
            self.hits.append((row, ("row", i)))
            cy = row.centery
            r.text(label, fs, (215, 215, 215), midleft=(x0, cy))
            vx = x0 + label_w
            vbox = pg.Rect(vx, row.top + 4, val_w, row.height - 8)
            opened = self.menu is not None and self.menu["row"] == i
            pg.draw.rect(r.screen, (24, 25, 30) if opened else (16, 16, 18), vbox, border_radius=8)
            pg.draw.rect(r.screen, (125, 130, 145) if (opened or i == self.sel) else (56, 58, 66),
                         vbox, 2, border_radius=8)
            self.hits.append((vbox, ("open", i)))
            if opened:
                self._menu_anchor = vbox
            ar = max(5, int(vbox.height * 0.17))          # the chevron that says "this opens a list"
            ax = vbox.right - 2 * ar - 8
            pg.draw.polygon(r.screen, (175, 180, 195),
                            [(ax - ar, cy - ar), (ax + ar, cy - ar), (ax, cy + ar)])
            tleft = vbox.left + 12
            if key == "background":
                sw = pg.Rect(0, 0, int(vbox.height * 0.6), int(vbox.height * 0.6))
                sw.midleft = (vbox.left + 10, cy)
                pg.draw.rect(r.screen, self.draft[key], sw, border_radius=4)
                pg.draw.rect(r.screen, (120, 120, 120), sw, 1, border_radius=4)
                tleft = sw.right + 12
            tright = ax - ar - 10
            txt = self._ellipsis(self._value_text(key), fs, max(30, tright - tleft))
            r.text(txt, fs, (255, 255, 255), center=((tleft + tright) // 2, cy))
            if key in ("cue_port", "cue_baud", "cue_scale", "blank_btn") and not self.draft["perfectcue"]:
                r.text("(ignored - PerfectCue OFF)", small, c["label"], midleft=(vbox.right + 20, cy))
            elif key in ("timer_port", "cue_port") and self.draft[key]:
                s_txt, s_col = self._status(key)
                if s_txt:
                    r.text(s_txt, small, s_col, midleft=(vbox.right + 20, cy))
            y += row_h
        # ---- footer lines, then the buttons on the bottom row of their own
        save = pg.Rect(0, 0, bw, bh)
        save.bottomright = (panel.right - int(40 * u) - 8, panel.bottom - margin)
        cancel = pg.Rect(0, 0, bw, bh)
        cancel.bottomright = (save.left - 20, save.bottom)
        ny = save.top - max(10, int(18 * u)) - line_h * len(notes)
        maxw = panel.width - 2 * (x0 - panel.left)
        for text_, col_ in notes:
            r.text(self._ellipsis(text_, small, maxw), small, col_, topleft=(x0, ny))
            ny += line_h
        pg.draw.rect(r.screen, (0, 150, 70), save, border_radius=10)
        pg.draw.rect(r.screen, (70, 70, 76), cancel, border_radius=10)
        r.text("SAVE  (Enter)", fs, (255, 255, 255), center=save.center)
        r.text("CANCEL  (Esc)", fs, (255, 255, 255), center=cancel.center)
        self.hits += [(save, ("save", None)), (cancel, ("cancel", None))]
        if self.menu is not None and self._menu_anchor is not None:
            self._draw_menu(panel, u, fs)


# --------------------------------------------------------------------------- simulator

class Replay(threading.Thread):
    """Play back an RS485Capture.exe file through the decoder at real speed (loops)."""

    def __init__(self, path, dispatch, speed=1.0):
        super().__init__(daemon=True, name="replay")
        self.path, self.dispatch, self.speed = path, dispatch, speed

    def run(self):
        rx = re.compile(r"(\d\d):(\d\d):(\d\d)\.(\d{3})\s+\d+\s+\d+\s+([0-9A-Fa-f ]+)\|")
        rows = []
        with open(self.path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = rx.match(ln)
                if m:
                    h, mi, se, ms = (int(m.group(i)) for i in range(1, 5))
                    rows.append((h * 3600 + mi * 60 + se + ms / 1000, bytes.fromhex(m.group(5))))
        if not rows:
            logging.error("replay: no packets in %s", self.path)
            return
        dec = Limitimer485()
        while True:
            t0, w0 = rows[0][0], time.time()
            for t, data in rows:
                delay = (t - t0) / self.speed - (time.time() - w0)
                if delay > 0:
                    time.sleep(delay)
                for fr in dec.feed(data):
                    self.dispatch.limitimer_status(fr)


class Simulator(threading.Thread):
    """Fakes both devices (framed + checksummed) so the display can be tested without hardware."""

    def __init__(self, dispatch):
        super().__init__(daemon=True, name="simulator")
        self.dispatch = dispatch

    def emit(self, role, body):
        self.dispatch(role, frame(body))

    def run(self):
        total, sumup = 5 * 60, 2 * 60           # 5:00 talk, yellow light at 2:00 remaining
        start = time.time() - 262               # start near the end so the demo reaches zero fast
        self.emit("timer", "P1LEDON")
        for p in ("P2LEDOF", "P3LEDOF", "SESLEDOF", "SMON", "BPLEDON"):
            self.emit("timer", p)
        phase = None
        next_cue = time.time() + 2.0
        pending_off = []
        while True:
            now = time.time()
            elapsed = int(now - start)
            rem = total - elapsed
            if rem < -25:                        # 25 s of overtime, then start a new talk
                start = now - 262
                continue
            r = max(rem, 0)                      # Limitimer holds 00:00 at the end
            self.emit("timer", f"RTSTR={r // 60:02d}:{r % 60:02d}")
            self.emit("timer", f"TTSTR={total // 60:02d}:{total % 60:02d}")
            self.emit("timer", f"STSTR={sumup // 60:02d}:{sumup % 60:02d}")
            new_phase = "GRN" if rem > sumup else ("YEL" if rem > 0 else "RED")
            if new_phase != phase:
                for p in LED_KEYS:
                    self.emit("timer", p + ("LEDON" if p == new_phase else "LEDOF"))
                if new_phase != "GRN":
                    self.emit("timer", "BEEP")
                phase = new_phase
            if now >= next_cue:
                roll = random.random()
                if roll < 0.78:
                    self.emit("cue", "FRWLEDON")
                    pending_off.append((now + 1.4, "FRWLEDOF"))
                elif roll < 0.92:
                    self.emit("cue", "RVSLEDON")
                    pending_off.append((now + 1.4, "RVSLEDOF"))
                else:
                    self.emit("cue", "BLKLEDON")
                    pending_off.append((now + 4.0, "BLKLEDOF"))
                next_cue = now + random.uniform(2.5, 6.0)
            for item in list(pending_off):
                if now >= item[0]:
                    self.emit("cue", item[1])
                    pending_off.remove(item)
            time.sleep(0.25)


# --------------------------------------------------------------------------- display

class Renderer:
    def __init__(self, cfg: dict, state: ShowState, args, ports: "PortManager | None" = None):
        os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")
        import pygame  # imported here so --list-ports/--sniff work without a display
        self.pg = pygame
        pygame.init()
        pygame.display.set_caption(APP_NAME)
        self.cfg = cfg
        self.d = cfg["display"]
        self.c = {k: tuple(v) for k, v in self.d["colors"].items()}
        self.state = state
        self.args = args
        # mode: "fullscreen" or "window". CLI flags override config.
        mode = str(self.d.get("mode") or "window").lower()
        if args.windowed:
            mode = "window"
        elif args.fullscreen:
            mode = "fullscreen"
        self.fullscreen = mode == "fullscreen"
        self.window_size = tuple(self.d.get("window_size") or (1280, 720))
        self.window_pos = None                      # remembered top-left of the normal window
        self._state_path = os.path.join(app_dir(), "window_state.json")
        self._load_window_state()
        self.display_index = self.args.display if self.args.display is not None else int(self.d["index"])
        self.primary = self.d["primary_field"] if self.d["primary_field"] in FIELDS else "remaining"
        self.show_lights = bool(self.d.get("traffic_lights", True))
        self.stop_at_zero = bool(self.d.get("stop_at_zero", True))
        self.show_progress = bool(self.d.get("progress_bar", True))
        self.cue_scale = clamp_cue_scale(self.d.get("cue_panel_scale", 1.0))
        self.show_blank = bool(self.d.get("show_blank", True))
        self.idle_clock = bool(self.d.get("idle_show_clock", True))
        self.follow_dip = bool(cfg.get("timer", {}).get("follow_dip", False))
        self._dip_applied = None
        self.show_text = bool(self.d.get("show_text", True))
        txt = dict(self.d.get("text") or {})
        txt.setdefault("clock", bool(self.d.get("show_time_of_day", True)))
        self.text_opts = {k: bool(txt.get(k, True)) for k, _ in TEXT_ITEMS}
        self.web_cmds = queue.Queue()
        self.web_url = None
        self.web = None                             # the running WebControl, if any
        self.web_port = clamp_web_port(cfg.get("web", {}).get("port", DEFAULT_WEB_PORT))
        self._saved_snap = None                     # settings as last saved (autosave)
        self._config_web_port = self.web_port       # --web-port is for one run: never saved
        self._autosave_at = 0.0
        self.message = {"text": "", "color": "white", "flash": False, "until": 0.0, "big": False}
        self.cue_enabled = bool(cfg.get("perfectcue", {}).get("enabled", True))
        with state.lock:
            state.cue_enabled = self.cue_enabled
        self.bg_presets = [tuple(x) for x in self.d.get("background_presets") or [[0, 0, 0]]]
        self._toast = ("", 0.0)
        self.ports = ports or PortManager(cfg, None, state, simulated=True)
        ck = cfg.get("cue_keys", {})
        self.cue_dispatch = getattr(self.ports, "dispatch", None)
        self.cue_keymap = {}
        if ck.get("enabled", True) and not (ck.get("global") and sys.platform == "win32"):
            for kind in ("forward", "back", "blank"):
                for name in ck.get(kind, []):
                    try:
                        self.cue_keymap[pygame.key.key_code(name)] = kind
                    except (ValueError, AttributeError):
                        logging.warning("cue_keys: unknown key name %r", name)
        self.settings = SettingsPanel(self)
        self.debug = False
        self.fonts = {}
        self.cells = {}
        self.inks = {}
        self._main_box = (0, 0, 0)                     # size of the drawn main number, for the web page
        self._msg_box = None                        # how the presenter message was wrapped
        self.font_names = ",".join(self.d["font"])
        self._last_click = 0.0
        self._hint_until = time.time() + 6.0
        self._open()

    def _open(self):
        """(Re)create the window for the current mode and display."""
        pg = self.pg
        sizes = pg.display.get_desktop_sizes()
        idx = self.display_index
        if idx >= len(sizes) or idx < 0:
            logging.warning("Display %d not found (%d displays) - using 0", idx, len(sizes))
            idx = 0
        self.display_index = idx
        if self.fullscreen:
            if self.d.get("exclusive_fullscreen", False) or sys.platform == "darwin":
                flags = pg.FULLSCREEN
            else:
                # Borderless window covering the whole display: no video mode change, no flicker,
                # stays put when you alt-tab, and works on any output (HDMI, DisplayPort, capture).
                flags = pg.NOFRAME
            self.screen = pg.display.set_mode(sizes[idx], flags, display=idx)
            self._move_window_to_display(idx)
        else:
            w, h = self.window_size
            self.screen = pg.display.set_mode((int(w), int(h)), pg.RESIZABLE, display=idx)
            if self.window_pos and self._pos_is_visible(self.window_pos):
                win = self._window()
                if win is not None:
                    try:
                        win.position = tuple(int(v) for v in self.window_pos)
                    except Exception as e:  # noqa: BLE001
                        logging.debug("set position failed: %s", e)
        pg.display.set_caption(f"{APP_NAME}  -  display {idx}  -  F11 fullscreen, F10 next display, Ctrl+Q quit")
        pg.mouse.set_visible(not (self.fullscreen and self.d["hide_cursor"]))
        self._set_topmost(bool(self.d.get("always_on_top", False))
                          or (self.fullscreen and bool(self.d.get("topmost_when_fullscreen", True))))
        self.fonts.clear()
        self.cells.clear()
        self.inks.clear()

    def _move_window_to_display(self, idx):
        """Pin the borderless window to the display's top-left corner (Windows)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            hwnd = self.pg.display.get_wm_info().get("window")
            rects = []
            cb = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                    ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

            def _collect(_h, _dc, r, _lp):
                rc = r.contents
                rects.append((rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top))
                return 1
            ctypes.windll.user32.EnumDisplayMonitors(0, 0, cb(_collect), 0)
            target = self.screen.get_size()
            # SDL display order usually matches EnumDisplayMonitors; fall back to size matching.
            rect = rects[idx] if idx < len(rects) and rects[idx][2:] == target else \
                next((r for r in rects if r[2:] == target), None)
            if hwnd and rect:
                ctypes.windll.user32.SetWindowPos(hwnd, 0, rect[0], rect[1], rect[2], rect[3], 0x0040)
        except Exception as e:  # noqa: BLE001 - cosmetic, never fatal
            logging.debug("move window failed: %s", e)

    def _set_topmost(self, on: bool):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = self.pg.display.get_wm_info().get("window")
            if hwnd:
                HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
                ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST,
                                                  0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        except Exception as e:  # noqa: BLE001
            logging.debug("topmost failed: %s", e)

    def _window(self):
        """pygame-ce Window object for the display-module window (None on classic pygame)."""
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return self.pg.Window.from_display_module()
        except Exception:  # noqa: BLE001
            return None

    def _remember_window(self):
        """Store the normal window's size and position (call while in window mode)."""
        if self.fullscreen:
            return
        self.window_size = self.screen.get_size()
        win = self._window()
        if win is not None:
            try:
                self.window_pos = tuple(win.position)
            except Exception:  # noqa: BLE001
                pass

    def _monitor_rects(self):
        if sys.platform != "win32":
            return []
        try:
            import ctypes
            from ctypes import wintypes
            rects = []
            cb = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                    ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

            def _collect(_h, _dc, r, _lp):
                rc = r.contents
                rects.append((rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top))
                return 1
            ctypes.windll.user32.EnumDisplayMonitors(0, 0, cb(_collect), 0)
            return rects
        except Exception:  # noqa: BLE001
            return []

    def _pos_is_visible(self, pos):
        """Don't restore a window onto a monitor that's no longer connected."""
        rects = self._monitor_rects()
        if not rects:
            return sys.platform != "win32"
        x, y = int(pos[0]) + 60, int(pos[1]) + 10     # a point on the title bar
        return any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in rects)

    def _load_window_state(self):
        try:
            with open(self._state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
            if st.get("size"):
                self.window_size = tuple(int(v) for v in st["size"])
            if st.get("position"):
                self.window_pos = tuple(int(v) for v in st["position"])
        except (OSError, ValueError, TypeError):
            pass

    def save_window_state(self):
        self._remember_window()
        try:
            with open(self._state_path, "w", encoding="utf-8") as f:
                json.dump({"size": list(self.window_size),
                           "position": list(self.window_pos) if self.window_pos else None,
                           "mode": "fullscreen" if self.fullscreen else "window",
                           "display": self.display_index}, f)
        except OSError as e:
            logging.debug("could not save window state: %s", e)

    def toggle_fullscreen(self):
        if not self.fullscreen:
            self._remember_window()  # remember size + position for coming back
        self.fullscreen = not self.fullscreen
        self._open()
        self._hint_until = time.time() + 4.0

    def next_display(self):
        n = len(self.pg.display.get_desktop_sizes())
        self.display_index = (self.display_index + 1) % max(n, 1)
        self.window_pos = None
        self._open()
        self._hint_until = time.time() + 4.0

    # ---- text helpers
    def font(self, size: int):
        size = max(8, int(size))
        f = self.fonts.get(size)
        if f is None:
            f = self.pg.font.SysFont(self.font_names, size, bold=True)
            self.fonts[size] = f
        return f

    def text(self, s, size, color, **pos):
        surf = self.font(size).render(str(s), True, color)
        rect = surf.get_rect(**pos)
        self.screen.blit(surf, rect)
        return rect

    def _cell_w(self, size):
        if size not in self.cells:
            f = self.font(size)
            self.cells[size] = max(f.size(ch)[0] for ch in "0123456789")
        return self.cells[size]

    def digit_ink(self, size):
        """(height, dy) of the digits themselves at this size: how tall the printed digits are,
        and how far their middle sits from the middle of the drawn surface.  The web preview
        uses this to put its own font in exactly the same place."""
        size = max(8, int(size))
        got = self.inks.get(size)
        if got is None:
            f = self.font(size)
            m = f.metrics("8")
            if m and m[0]:
                miny, maxy = m[0][2], m[0][3]
                got = (maxy - miny, round(f.get_ascent() - f.get_height() / 2 - (maxy + miny) / 2, 1))
            else:
                got = (int(size * 0.72), 0.0)
            self.inks[size] = got
        return got

    def fixed_width(self, s, size):
        f, cw = self.font(size), self._cell_w(size)
        return sum(cw if ch.isdigit() else f.size(ch)[0] for ch in s)

    def draw_fixed(self, s, size, color, center):
        """Digits in equal-width cells so the clock never jitters."""
        f, cw = self.font(size), self._cell_w(size)
        total = self.fixed_width(s, size)
        x = center[0] - total // 2
        h = f.get_height()
        y = center[1] - h // 2
        for ch in s:
            glyph = f.render(ch, True, color)
            w = cw if ch.isdigit() else glyph.get_width()
            self.screen.blit(glyph, (x + (w - glyph.get_width()) // 2, y))
            x += w

    def fit_size(self, s, max_w, max_h):
        size = int(max_h)
        for _ in range(3):  # font height isn't exactly point size; refine
            w = self.fixed_width(s, size)
            h = self.font(size).get_height()
            size = int(size * min(max_w / max(w, 1), max_h / max(h, 1)))
        return max(size, 10)

    # ---- drawing
    def time_of_day(self):
        if self.d["time_of_day_24h"]:
            return time.strftime("%H:%M:%S")
        t = time.strftime("%I:%M:%S %p")
        return t[1:] if t.startswith("0") else t

    def _apply_dip(self, dip, direct):
        """Follow the Limitimer's own DIP switches (config: timer.follow_dip).

        Only on a feed straight from the Limitimer, which is the one that carries the
        6-byte heartbeat.  A large display between the timer and the adapter regenerates
        the status frame with its *own* config bytes (captured 2026-11-19: the timer kept
        running across the re-wire, no switch was touched, and the bytes still changed),
        so following those would follow the display's settings instead of the timer's.

        Edge-triggered: only a change on the bus moves the setting, so the M and Z keys,
        Settings and the web page still have the last word until the switches move again.
        """
        if not dip or not direct:
            return
        key = (dip["count_down"], dip["continue_after_zero"])
        if key == self._dip_applied:
            return
        first, self._dip_applied = self._dip_applied is None, key
        want = "remaining" if dip["count_down"] else "elapsed"
        if self.primary != "clock" and self.primary != want:
            self.primary = self.cfg["display"]["primary_field"] = want
        stop = not dip["continue_after_zero"]
        if self.stop_at_zero != stop:
            self.stop_at_zero = self.cfg["display"]["stop_at_zero"] = stop
        if not first:                            # a switch moved while the show is running
            self._toast = ("TIMER DIP:  " + ("COUNT DOWN" if dip["count_down"] else "COUNT UP")
                           + (",  CONTINUE PAST ZERO" if dip["continue_after_zero"] else ",  STOP AT ZERO"),
                           time.time() + 3.0)
        logging.info("DIP switches %s -> primary=%s stop_at_zero=%s", dip["raw"], self.primary,
                     self.stop_at_zero)

    # ---- one source of truth for the window and the web preview
    def _derive(self, now=None):
        """Everything the main window shows, worked out once.  draw() renders it and the
        web page is handed the same thing, so the preview matches the window."""
        c = self.c
        now = now or time.time()
        with self.state.lock:
            st = self.state
            times = dict(st.times)
            leds = dict(st.leds)
            programs = dict(st.programs)
            beep_at, timer_rx, cue_rx = st.beep_at, st.timer_rx, st.cue_rx
            fwd_at, rev_at, blank = st.fwd_at, st.rev_at, st.blank
            fwd_n, rev_n = st.fwd_count, st.rev_count
            rem_secs, zero_at, over_device = st.rem_secs, st.zero_at, st.over_device
            blink_mode, running, dip = st.blink_mode, st.running, st.dip
            dip_direct = st.dip_direct
            raw = list(st.raw)
            ck, unk, ports = dict(st.checksum_errors), dict(st.unknown), dict(st.port_status)

        flash = float(self.d["cue_flash_seconds"])
        timer_ok = bool(timer_rx and now - timer_rx < self.d["signal_timeout_seconds"])
        cue_seen = cue_rx > 0
        fwd_age = (now - fwd_at) if (fwd_at and now - fwd_at < flash) else None
        rev_age = (now - rev_at) if (rev_at and now - rev_at < flash) else None
        # no timer data (or timer input off) -> show time of day instead of a dead clock
        idle_clock = self.primary != "clock" and self.idle_clock and \
            (not self.cfg["timer"]["enabled"] or not timer_ok)
        prim = "clock" if idle_clock else self.primary
        if self.message["until"] and now >= self.message["until"]:
            self.message = dict(self.message, text="", until=0.0)
        msg = dict(self.message)

        # ---- derived times
        total_secs = parse_time(times.get("total"))
        sumup_secs = parse_time(times.get("sumup"))
        overtime = None
        if self.d.get("show_overtime", True) and zero_at:
            if over_device is not None:
                overtime = over_device
            else:  # Limitimer holds 00:00: time the overrun ourselves (freeze if signal is lost)
                overtime = max(0, int((now if timer_ok else timer_rx) - zero_at))
        elapsed = None
        if total_secs is not None and rem_secs is not None:
            elapsed = max(0, total_secs - max(rem_secs, 0)) + (overtime or 0)

        bg = tuple(c["background"])
        if self.d["flash_background_on_cue"] and (fwd_age is not None or rev_age is not None):
            tint = c["green"] if fwd_age is not None else c["red"]
            bg = tuple(int(b * 0.75 + t * 0.25) for b, t in zip(bg, tint))

        prog = next((n for n, s_ in sorted(programs.items()) if s_ == "ON"), None) \
            or next((n for n, s_ in sorted(programs.items()) if s_ == "DM"), None)
        prog_text = ("SESSION" if prog == 4 else f"PROGRAM {prog}") if prog else ""
        prog_on = bool(prog and programs.get(prog) == "ON")

        # traffic lights: what the three lamps actually show right now
        lamps = {}
        for name in ("red", "yellow", "green"):
            on = bool(leds.get(name)) and timer_ok
            if on and name == "red" and blink_mode and int(now * 2) % 2:
                on = False                     # Limitimer "Blink": red flashes at time-out
            lamps[name] = on

        # ---- main time
        light_color = (c["red"] if leds["red"] else c["yellow"] if leds["yellow"]
                       else c["green"] if leds["green"] else c["idle"])
        if prim == "clock":
            value, color = self.time_of_day(), c["idle"]
        else:
            if prim == "elapsed":
                value = fmt_time(elapsed) if elapsed is not None else "--:--"
            else:
                value = times.get("remaining") or "--:--"
                if overtime is not None:
                    value = "00:00" if self.stop_at_zero else fmt_time(overtime, "-")
            color = light_color if self.d.get("color_time_by_lights", True) else c["idle"]
            if not timer_ok:
                color = c["dim"]

        note = None
        if not self.show("notes"):
            pass
        elif prim != "clock" and self.cfg["timer"]["enabled"] and not timer_ok:
            note = {"text": "WAITING FOR TIMER" if not timer_rx else "TIMER SIGNAL LOST",
                    "size": 48, "color": c["red"]}
        elif idle_clock and self.cfg["timer"]["enabled"]:
            note = {"text": "no timer data" if not timer_rx else "timer signal lost",
                    "size": 30, "color": c["dim"]}

        # ---- which blocks are on screen
        show_panel = bool(self.d["show_cue_panel"] and self.cue_enabled)
        overtime_slot = bool(self.stop_at_zero and self.d.get("show_overtime", True)
                             and prim == "remaining")
        sec_any = self.show("total") or self.show("sumup") or self.show("elapsed")
        times_row = bool(self.d["show_secondary_times"] and prim != "clock")
        show_sec = bool((times_row and sec_any) or overtime_slot)
        show_bar = bool(self.show_progress and prim != "clock")
        sec_items = []
        if times_row:
            if self.show("total"):
                sec_items.append(("TOTAL TIME", times.get("total") or "--:--"))
            if self.show("sumup"):
                sec_items.append(("SUM-UP AT", times.get("sumup") or "--:--"))
            if self.show("elapsed"):
                if prim == "elapsed":
                    sec_items.append(("REMAINING", times.get("remaining") or "--:--"))
                else:
                    sec_items.append(("ELAPSED", fmt_time(elapsed) if elapsed is not None else "--:--"))
        sec_kind = "over" if (overtime_slot and overtime is not None) else ("times" if times_row else None)

        return {"now": now, "timer_ok": timer_ok, "cue_seen": cue_seen, "idle_clock": idle_clock,
                "prim": prim, "times": times, "leds": leds, "lamps": lamps, "blink_mode": blink_mode,
                "running": running, "total": total_secs, "sumup": sumup_secs, "rem": rem_secs,
                "overtime": overtime, "elapsed": elapsed, "bg": bg, "value": value, "color": color,
                "label": FIELD_LABELS[prim], "prog": prog, "prog_text": prog_text, "prog_on": prog_on,
                "note": note, "flash": flash, "fwd_at": fwd_at, "rev_at": rev_at,
                "fwd_age": fwd_age, "rev_age": rev_age, "fwd_count": fwd_n, "rev_count": rev_n,
                "blank": blank, "show_panel": show_panel, "show_bar": show_bar, "show_sec": show_sec,
                "sec_kind": sec_kind, "sec_items": sec_items, "overtime_slot": overtime_slot,
                "msg": msg, "beep_at": beep_at, "timer_rx": timer_rx, "cue_rx": cue_rx,
                "zero_at": zero_at, "over_device": over_device, "dip": dip,
                "dip_direct": dip_direct,
                "ports": ports, "raw": raw, "ck": ck, "unk": unk}

    def draw(self):
        pg, c = self.pg, self.c
        W, H = self.screen.get_size()
        v = self._derive()
        if self.follow_dip:
            self._apply_dip(v["dip"], v["dip_direct"])
        now = v["now"]
        lamps, timer_ok, prim = v["lamps"], v["timer_ok"], v["prim"]
        overtime, elapsed, total_secs = v["overtime"], v["elapsed"], v["total"]
        flash = v["flash"]
        has_msg = bool(v["msg"]["text"])

        self.screen.fill(v["bg"])

        u = H / 1080.0
        pad = int(40 * u)
        panel_bg = self.d.get("panel_backgrounds", True)

        # ---- top bar
        top_items = self.show("label") or self.show("program") or (self.show("clock") and prim != "clock")
        top_h = int(100 * u) if top_items else int(24 * u)     # nothing on top -> clock grows
        ty = top_h // 2 + int(10 * u)
        if self.show("label"):
            self.text(v["label"], 44 * u, c["label"], midleft=(pad, ty))
        if v["prog_text"] and self.show("program"):
            self.text(v["prog_text"], 44 * u, c["idle"] if v["prog_on"] else c["dim"], center=(W // 2, ty))
        if self.show("clock") and prim != "clock":
            self.text(self.time_of_day(), 52 * u, c["idle"], midright=(W - pad, ty))

        # ---- layout
        show_panel = v["show_panel"]
        show_sec = v["show_sec"]
        panel_h = min(int(170 * u * self.cue_scale), int(H * 0.45)) if show_panel else 0
        sec_h = int(120 * u) if show_sec else 0
        main_top = top_h + int(10 * u)
        main_bot = H - panel_h - sec_h - int(20 * u)
        sec_top = main_bot                         # secondary row stays where it was
        show_bar = v["show_bar"]
        bar_h = int(44 * u) if show_bar else 0
        if show_bar:
            main_bot -= bar_h + int(26 * u)
        main_left, main_right = pad, W - pad

        # ---- presenter message (from the web page)
        if has_msg:
            if v["msg"].get("big"):
                box = pg.Rect(pad, main_top, W - 2 * pad, H - main_top - pad)
                self._draw_message(box, u, now)
                return                              # full-screen message replaces the clock
            mh = int((main_bot - main_top) * 0.42)
            box = pg.Rect(pad, main_top, W - 2 * pad, mh)
            self._draw_message(box, u, now)
            main_top += mh + int(18 * u)

        # ---- traffic lights (mirror the Limitimer's green / yellow / red)
        if self.show_lights:
            pos = str(self.d.get("traffic_lights_position", "right")).lower()
            main_h = main_bot - main_top
            col_w = int(min(W * 0.16, main_h / 3.0))
            r = int(col_w * 0.42)
            gap_y = (main_h - 6 * r) / 4.0
            cx = (W - pad - col_w // 2) if pos != "left" else (pad + col_w // 2)
            if pos == "left":
                main_left = pad + col_w + int(50 * u)
            else:
                main_right = W - pad - col_w - int(50 * u)
            housing = pg.Rect(0, 0, col_w, main_h)
            housing.center = (cx, (main_top + main_bot) // 2)
            if panel_bg:
                pg.draw.rect(self.screen, c["panel"], housing, border_radius=int(col_w * 0.25))
            for i, name in enumerate(("red", "yellow", "green")):   # real signal-light order
                cy = int(main_top + gap_y * (i + 1) + r * (2 * i + 1))
                on = lamps[name]
                lamp = c[name] if on else c.get("lamp_off", (38, 38, 38))
                # soft glow only on black: on a chroma key it would leave a tinted halo
                if on and self.d.get("lamp_glow", True) and tuple(c["background"]) == (0, 0, 0):
                    glow = pg.Surface((r * 4, r * 4), pg.SRCALPHA)
                    pg.draw.circle(glow, (*c[name], 60), (r * 2, r * 2), int(r * 1.12))
                    self.screen.blit(glow, (cx - r * 2, cy - r * 2))
                pg.draw.circle(self.screen, lamp, (cx, cy), r)
                if not on:
                    pg.draw.circle(self.screen, tuple(min(255, v_ + 25) for v_ in lamp), (cx, cy), r, max(2, int(3 * u)))

        # ---- main time
        value = v["value"]
        sample = value if len(value) > 5 else "88:88"
        size = self.fit_size(sample, main_right - main_left, (main_bot - main_top) * 1.15)
        ink_h, ink_dy = self.digit_ink(size)
        self._main_box = (self.fixed_width(value, size), ink_h, ink_dy)
        self.draw_fixed(value, size, v["color"], ((main_left + main_right) // 2, (main_top + main_bot) // 2))

        if v["note"]:
            self.text(v["note"]["text"], v["note"]["size"] * u, v["note"]["color"],
                      midtop=((main_left + main_right) // 2, main_top))

        # ---- progress bar: green -> yellow (sum-up) -> red end-cap (overtime)
        if show_bar:
            bar = pg.Rect(pad, sec_top - bar_h - int(8 * u), W - 2 * pad, bar_h)
            self._draw_progress(bar, total_secs, v["sumup"] or 0, elapsed, overtime, timer_ok, u, now)

        # ---- secondary row: overtime box, or total / sum-up / elapsed
        if show_sec:
            y = sec_top + sec_h // 2
            if v["sec_kind"] == "over":
                box = pg.Rect(0, 0, int(W * 0.42), sec_h - int(14 * u))
                box.center = (W // 2, y)
                blink = self.d.get("overtime_blink", False) and int(now * 2) % 2
                pg.draw.rect(self.screen, c["red"], box, border_radius=int(16 * u))
                if blink:
                    pg.draw.rect(self.screen, (0, 0, 0), box, max(3, int(6 * u)), border_radius=int(16 * u))
                self.text("OVER", 42 * u, (255, 255, 255), midleft=(box.left + int(28 * u), y))
                self.draw_fixed(fmt_time(overtime, "-"), int(84 * u), (255, 255, 255),
                                (box.right - int(28 * u) - self.fixed_width("-00:00", int(84 * u)) // 2, y))
            elif v["sec_kind"] == "times":
                items = v["sec_items"]
                for i, (lab, val) in enumerate(items):
                    cx2 = int(W * (i + 1) / (len(items) + 1))
                    self.text(lab, 34 * u, c["label"], midright=(cx2 - int(12 * u), y))
                    self.text(val, 58 * u, c["idle"] if timer_ok else c["dim"], midleft=(cx2 + int(12 * u), y))

        # ---- cue panel: BACK / BLANK / NEXT  (BLANK optional, half the width of the others)
        if show_panel:
            top = H - panel_h
            gap = int(20 * u)
            bh = panel_h - int(30 * u)
            span = W - 2 * pad
            if self.show_blank:                    # widths 2 : 1 : 2
                unit = (span - 2 * gap) / 5.0
                widths = [("back", int(unit * 2)), ("blank", int(unit)), ("next", int(unit * 2))]
            else:
                half = (span - gap) // 2
                widths = [("back", half), ("next", half)]
            bw = widths[0][1]
            # su = the panel's own size unit: scales with cue_panel_scale, then shrinks if the
            # label + arrow would not fit the tile width (narrow windows, very large scale)
            su = panel_h / 170.0
            need = self.font(60 * su).size("NEXT")[0] + 54 * su
            if need > bw * 0.85:
                su *= bw * 0.85 / need
            x = pad
            for kind, w in widths:
                rect = pg.Rect(x, top, w, bh)
                x += w + gap
                if kind in ("next", "back"):
                    age = v["fwd_age"] if kind == "next" else v["rev_age"]
                    self._draw_cue_tile(rect, kind, age, flash, su, panel_bg)
                    continue
                # BLANK: solid yellow while blank is on
                rad = int(18 * su)
                if v["blank"]:
                    pg.draw.rect(self.screen, c["yellow"], rect, border_radius=rad)
                elif panel_bg:
                    pg.draw.rect(self.screen, c["panel"], rect, border_radius=rad)
                else:
                    pg.draw.rect(self.screen, c["dim"], rect, max(2, int(3 * su)), border_radius=rad)
                fs = 60 * su
                tw = self.font(fs).size("BLANK")[0]
                if tw > w * 0.85:                  # half-width tile: shrink the word, not the panel
                    fs *= w * 0.85 / tw
                self.text("BLANK", fs, (0, 0, 0) if v["blank"] else c["dim"], center=rect.center)
            if self.cfg["cue"]["enabled"] and not v["cue_seen"]:
                self.text("no PerfectCue data yet  (serial or USB keys)", 26 * u, c["dim"],
                          midtop=(W // 2, top + bh + int(2 * u)))

        # ---- beep flash
        beep_at = v["beep_at"]
        if beep_at and now - beep_at < 0.8 and int((now - beep_at) * 6) % 2 == 0:
            pg.draw.rect(self.screen, c["yellow"], self.screen.get_rect(), max(4, int(18 * u)))

        # ---- debug overlay
        if self.debug:
            ck, unk, ports = v["ck"], v["unk"], v["ports"]
            ov = pg.Surface((W, H), pg.SRCALPHA)
            ov.fill((0, 0, 0, 215))
            self.screen.blit(ov, (0, 0))
            lines = [f"{APP_NAME} v{VERSION}  display {self.display_index}  {W}x{H}",
                     f"timer: {ports.get('timer', 'sim/off')}   ck-err {ck['timer']}  unknown {unk['timer']}",
                     f"cue:   {ports.get('cue', 'sim/off')}   ck-err {ck['cue']}  unknown {unk['cue']}",
                     f"remaining={v['rem']}  zero_at={'yes' if v['zero_at'] else 'no'}  "
                     f"overtime={overtime}  (device-reported={v['over_device'] is not None})",
                     ] + self._dip_lines(v["dip"], v["dip_direct"]) + [
                     "", "last messages:"] + v["raw"]
            y = pad
            for ln in lines:
                rr = self.text(ln, 30 * u, (200, 255, 200), topleft=(pad, y))
                y = rr.bottom + int(4 * u)

        # ---- toast / hint bar
        msg = None
        if now < self._toast[1]:
            msg = self._toast[0]
        elif now < self._hint_until and not self.args.run_seconds:
            mode = "FULLSCREEN" if self.fullscreen else "WINDOW"
            msg = (f"{mode} on display {self.display_index}  |  F11: window/fullscreen  |  F10: next display"
                   f"  |  S: SETTINGS"
                   + (f"  |  web: {self.web_url}" if self.web_url else "") + "  |  Ctrl+Q: quit")
        if msg:
            hs = max(14, int(22 * u))
            surf = self.font(hs).render(msg, True, (230, 230, 230))
            box = surf.get_rect(midbottom=(W // 2, H - int(8 * u)))
            pg.draw.rect(self.screen, (40, 40, 40), box.inflate(int(24 * u), int(12 * u)), border_radius=int(10 * u))
            self.screen.blit(surf, box)

    def _dip_lines(self, dip, direct) -> list:
        """Two lines of DIP readout for the debug overlay: the confirmed switches and
        where the bytes came from, then the still-unconfirmed reading."""
        if not dip:
            return ["DIP: no RJ45 status frame yet (ASCII adapters don't carry it)"]
        if direct:
            src, follow = "Limitimer", ("following" if self.follow_dip else "not followed")
        else:
            src = "no heartbeat: these may be a display's own bytes"
            follow = "NOT followed" if self.follow_dip else "not followed"
        return ["DIP {raw} ({src})   4:{cd}  5:{cont}  6:{loud}  7+8:{beep}   [{follow}]".format(
                    raw=dip["raw"], src=src, follow=follow,
                    cd="DOWN" if dip["count_down"] else "UP",
                    cont="CONTINUE" if dip["continue_after_zero"] else "STOP@0",
                    loud="HIGH" if dip["beep_loud"] else "low",
                    beep=dip["beep_type"].upper()),
                "    1:{mst}  2:P4 {sfmt}  3:P1-3 {pfmt}  9:{chg}".format(
                    mst=("PRIMARY (it sends)" if direct else "?") + (
                        "  + a SECONDARY is on the line" if time.time() - self.state.secondary_at < 600 else ""),
                    sfmt="MM:SS" if dip["session_minutes"] else "HH:MM",
                    pfmt="MM:SS" if dip["program_minutes"] else "HH:MM",
                    chg="changes allowed" if dip["permit_changes"] else "LOCKED")]

    def _control_state(self, now) -> dict:
        """Limitimer control for the web page: the mode, and what the last press did."""
        st = self.state
        with st.lock:
            ctl, sec, foreign = dict(st.lt_ctl), st.secondary_at, st.foreign_at
        return {"role": lt_role(self.cfg), "roles": [[m, LT_ROLE_LABELS[m]] for m in LT_ROLES],
                "buttons": [[k, LT_BUTTON_LABELS[k]] for k in LT_BUTTONS],
                "last": ctl["text"], "ok": ctl["ok"], "age": (now - ctl["at"]) if ctl["at"] else None,
                "secondary_seen": (now - sec) if sec else None,
                "foreign": bool(foreign and now - foreign < 5)}

    def show(self, item: str) -> bool:
        """Is this on-screen text item switched on?"""
        return self.show_text and self.text_opts.get(item, True)

    # ---------------------------------------------------------------- web control
    def start_web(self, port=None):
        """(Re)start the web control page on `port`.  Returns (ok, message); the address in
        the hint bar and in Settings follows it."""
        wc = self.cfg.setdefault("web", {})
        if getattr(self.args, "no_web", False) or not wc.get("enabled", True):
            return False, "web control is switched off"
        port = clamp_web_port(self.web_port if port is None else port)
        old = self.web
        reusing = old is not None and old.port == port
        if reusing:                                  # free the port before asking for it again
            old.stop()
            self.web = None
        new = WebControl(self, port, wc.get("password", ""))
        try:
            new.bind()
        except OSError as e:
            msg = f"web port {port} is not available ({e.strerror or e})"
            logging.warning("%s", msg)
            if reusing:                              # put the old server back on its own port
                back = WebControl(self, old.port, wc.get("password", ""))
                try:
                    back.bind()
                    back.start()
                    self.web = back
                except OSError:
                    self.web_url = None
            return False, msg
        if self.web is not None:
            self.web.stop()
        new.start()
        self.web = new
        self.web_port = wc["port"] = port
        self.web_url = f"http://{local_ip()}:{port}"
        return True, self.web_url

    def apply_cmd(self, c: dict):
        kind = c.get("cmd")
        if kind == "message":
            text = str(c.get("text", ""))[:160].strip()
            secs = float(c.get("seconds") or 0)
            self.message = {"text": text, "color": c.get("color", "white") if c.get("color") in MSG_COLORS else "white",
                            "flash": bool(c.get("flash")), "big": bool(c.get("big")),
                            "until": (time.time() + secs) if secs > 0 else 0.0}
            logging.info("message: %r", text)
        elif kind == "clear_message":
            self.message = dict(self.message, text="", until=0.0)
        elif kind == "set":
            key, val = c.get("key"), c.get("value")
            if key == "lights":
                self.show_lights = self.cfg["display"]["traffic_lights"] = bool(val)
            elif key == "bar":
                self.show_progress = self.cfg["display"]["progress_bar"] = bool(val)
            elif key == "stop":
                self.stop_at_zero = self.cfg["display"]["stop_at_zero"] = bool(val)
            elif key == "show_text":
                self.show_text = self.cfg["display"]["show_text"] = bool(val)
            elif isinstance(key, str) and key.startswith("text.") and key[5:] in self.text_opts:
                self.text_opts[key[5:]] = bool(val)
                self.cfg["display"]["text"] = dict(self.text_opts)
            elif key == "idle_clock":
                self.idle_clock = self.cfg["display"]["idle_show_clock"] = bool(val)
            elif key == "perfectcue":
                self.set_cue_enabled(bool(val))
            elif key == "cue_scale":
                self.set_cue_scale(val)
            elif key == "blank_btn":
                self.show_blank = self.cfg["display"]["show_blank"] = bool(val)
            elif key == "timer_role" and val in LT_ROLES:
                if val != lt_role(self.cfg):
                    self.cfg["timer"]["role"] = val
                    if not self.ports.simulated:
                        self.ports.apply("timer")
                    self._toast = (f"LIMITIMER MODE:  {LT_ROLE_LABELS[val].upper()}", time.time() + 3.0)
            elif key == "primary" and val in FIELDS:
                self.primary = self.cfg["display"]["primary_field"] = val
            elif key == "background" and isinstance(val, (list, tuple)) and len(val) == 3:
                self.c["background"] = tuple(int(x) for x in val)
                self.cfg["display"]["colors"]["background"] = list(self.c["background"])
            elif key == "fullscreen":
                if bool(val) != self.fullscreen:
                    self.toggle_fullscreen()
                self.cfg["display"]["mode"] = "fullscreen" if self.fullscreen else "window"
            elif key == "web_port":
                port = clamp_web_port(val)
                if port != self.web_port:
                    ok, msg = self.start_web(port)
                    self._toast = ((f"WEB CONTROL  {self.web_url}" if ok else msg),
                                   time.time() + (4.0 if ok else 6.0))
            elif key == "display":
                n = len(self.pg.display.get_desktop_sizes())
                idx = int(val)
                if 0 <= idx < n and idx != self.display_index:
                    if not self.fullscreen:
                        self._remember_window()
                    self.display_index = self.cfg["display"]["index"] = idx
                    self.window_pos = None
                    self._open()
        elif kind == "ports":
            for role in ("timer", "cue"):
                port = c.get(f"{role}_port")
                if port is None:
                    continue
                new = {"enabled": bool(port), "port": port or self.cfg[role].get("port", ""),
                       "baud": int(c.get(f"{role}_baud") or self.cfg[role].get("baud", 19200))}
                if any(self.cfg[role].get(k) != v for k, v in new.items()):
                    self.cfg[role].update(new)
                    if not self.ports.simulated:
                        self.ports.apply(role)
        elif kind == "timer_button":
            # the page sees the outcome in its next state push (timer.control)
            ok, why = self.ports.press(str(c.get("button", "")))
            if not ok and self.ports.dispatch is not None:
                self.ports.dispatch.control_result(why, False)
        elif kind == "cue_button":
            # next / back / blank (toggle) / blank_on / blank_off, sent on the PerfectCue port
            ok, why = self.ports.cue_press(str(c.get("button", "")))
            logging.info("web cue_button %s: %s", c.get("button"), why)
            self.cue_last = (why, ok, time.time())          # shown on the web page
            if not ok:
                self._toast = (f"PERFECTCUE: {why}", time.time() + 3.0)
        elif kind == "timer_set":
            ok, why = self.ports.set_time(c.get("value", ""))
            if not ok and self.ports.dispatch is not None:
                self.ports.dispatch.control_result(why, False)
        elif kind == "save":
            save_settings(self.cfg, self.args.config)
            self._toast = ("SETTINGS SAVED (web)", time.time() + 2.0)

    def web_state(self) -> dict:
        """What the web page gets.  "view" is the main window itself, worked out by the same
        code that draws it, so the page's preview can mirror the window one for one."""
        v = self._derive()
        now, c = v["now"], self.c
        rgb = lambda t: [int(x) for x in t]           # noqa: E731
        W, H = self.screen.get_size()
        total = v["total"] or 0
        sumup = max(0, min(v["sumup"] or 0, total)) if total else 0
        scale = float(self.d.get("progress_overtime_scale", 0.15))
        span = total * (1.0 + scale) if total else 0
        zones = []
        if total:
            zones = [{"a": 0, "b": total - sumup, "color": rgb(c["green"])},
                     {"a": total - sumup, "b": total, "color": rgb(c["yellow"])},
                     {"a": total, "b": span, "color": rgb(c["red"])}]
        msg = v["msg"]
        note = v["note"]
        view = {
            # geometry: the preview lays itself out with the same numbers the window uses
            "window": [W, H], "bg": rgb(v["bg"]), "idle_clock": v["idle_clock"],
            "primary": v["prim"],
            "colors": {k: rgb(val) for k, val in c.items()},
            "opts": {"panel_bg": bool(self.d.get("panel_backgrounds", True)),
                     "lamp_glow": bool(self.d.get("lamp_glow", True)),
                     "lights_pos": str(self.d.get("traffic_lights_position", "right")).lower(),
                     "cue_scale": self.cue_scale, "show_blank": bool(self.show_blank),
                     "cue_anim": bool(self.d.get("cue_animation", True)),
                     "flash": v["flash"], "overtime_scale": scale},
            "label": {"show": self.show("label"), "text": v["label"]},
            "program": {"show": bool(self.show("program") and v["prog_text"]),
                        "text": v["prog_text"], "on": v["prog_on"]},
            "clock": {"show": bool(self.show("clock") and v["prim"] != "clock"),
                      "text": self.time_of_day()},
            "main": {"text": v["value"], "color": rgb(v["color"]), "box": list(self._main_box)},
            "note": ({"text": note["text"], "size": note["size"], "color": rgb(note["color"])}
                     if note else None),
            "lights": {"show": bool(self.show_lights), "red": v["lamps"]["red"],
                       "yellow": v["lamps"]["yellow"], "green": v["lamps"]["green"]},
            "bar": {"show": v["show_bar"], "zones": zones, "span": span, "total": total,
                    "sumup": sumup, "elapsed": v["elapsed"], "live": v["timer_ok"],
                    "overtime": v["overtime"]},
            "secondary": {"show": v["show_sec"], "kind": v["sec_kind"],
                          "items": [list(x) for x in v["sec_items"]], "live": v["timer_ok"],
                          "over": fmt_time(v["overtime"], "-") if v["overtime"] is not None else "",
                          "blink": bool(self.d.get("overtime_blink", False))},
            "cue": {"show": v["show_panel"], "blank": bool(v["blank"]),
                    "next_at": v["fwd_at"], "back_at": v["rev_at"],
                    "next_count": v["fwd_count"], "back_count": v["rev_count"],
                    "note": ("no PerfectCue data yet  (serial or USB keys)"
                             if (self.cfg["cue"]["enabled"] and not v["cue_seen"]) else "")},
            "message": {"show": bool(msg["text"]), "text": msg["text"], "flash": bool(msg["flash"]),
                        "big": bool(msg["big"]), "color": rgb(MSG_COLORS.get(msg["color"], (255, 255, 255))),
                        "box": self._msg_box if msg["text"] else None},
            "beep_at": v["beep_at"],
        }
        return {
            "version": VERSION,
            "now": now,
            "view": view,
            "timer": {"ok": v["timer_ok"], "leds": v["leds"], "program": v["prog"],
                      "running": v["running"], "total": total, "sumup": sumup,
                      "elapsed": v["elapsed"], "overtime": v["overtime"],
                      "total_s": v["total"], "sumup_s": v["sumup"],
                      "dip": v["dip"], "follow_dip": self.follow_dip,
                      "dip_direct": v["dip_direct"],
                      "port_status": v["ports"].get("timer", ""),
                      "control": self._control_state(now)},
            "cue": {"next": v["fwd_age"] is not None, "back": v["rev_age"] is not None,
                    "blank": bool(v["blank"]), "port_status": v["ports"].get("cue", ""),
                    "next_count": v["fwd_count"], "back_count": v["rev_count"],
                    # sending needs the RJ45-direct port (CzechitClock opens it at 19200)
                    "can_send": "RJ45 direct" in v["ports"].get("cue", ""),
                    "last": getattr(self, "cue_last", ("", None, 0.0))[0],
                    "last_ok": getattr(self, "cue_last", ("", None, 0.0))[1],
                    "last_age": (now - self.cue_last[2]) if getattr(self, "cue_last", None) else None},
            "settings": {"lights": self.show_lights, "bar": self.show_progress, "stop": self.stop_at_zero,
                         "perfectcue": self.cue_enabled, "idle_clock": self.idle_clock,
                         "cue_scale": self.cue_scale, "blank_btn": self.show_blank,
                         "show_text": self.show_text, "text": dict(self.text_opts),
                         "text_items": TEXT_ITEMS,
                         "primary": self.primary, "fullscreen": self.fullscreen,
                         "background": list(c["background"]), "bg_presets": [list(p) for p in self.bg_presets],
                         "display": self.display_index,
                         "displays": [list(x) for x in self.pg.display.get_desktop_sizes()],
                         "timer_port": self.cfg["timer"]["port"] if self.cfg["timer"].get("enabled") else "",
                         "timer_baud": int(self.cfg["timer"].get("baud", 19200)),
                         "cue_port": self.cfg["cue"]["port"] if self.cfg["cue"].get("enabled") else "",
                         "cue_baud": int(self.cfg["cue"].get("baud", 19200)),
                         "web_port": self.web_port, "web_url": self.web_url or ""},
            "message": {"text": msg["text"], "color": msg["color"], "flash": msg["flash"], "big": msg["big"],
                        "remaining": math.ceil(max(0.0, msg["until"] - now)) if msg["until"] else 0},
            "presets": list(self.d.get("message_presets", [])),
        }

    def _wrap(self, text, size, maxw):
        f = self.font(size)
        lines = []
        for para in text.split("\n"):
            words, cur = para.split(), ""
            for w in words:
                t = (cur + " " + w).strip()
                if f.size(t)[0] <= maxw or not cur:
                    cur = t
                else:
                    lines.append(cur)
                    cur = w
            lines.append(cur)
        return lines

    def _draw_message(self, rect, u, now):
        """Presenter message: dark box, coloured text, optional flash; text sized to fit."""
        pg, m = self.pg, self.message
        col = MSG_COLORS.get(m["color"], (255, 255, 255))
        rad = int(18 * u)
        pg.draw.rect(self.screen, (14, 14, 14), rect, border_radius=rad)
        on = not m["flash"] or int(now * 2.5) % 2 == 0
        pg.draw.rect(self.screen, col if on else (60, 60, 60), rect, max(3, int(8 * u)), border_radius=rad)
        pad = int(30 * u) + 6
        maxw, maxh = rect.width - 2 * pad, rect.height - 2 * pad
        size = int(min(maxh, 260 * u))
        while size > 14:
            lines = self._wrap(m["text"], size, maxw)
            lh = self.font(size).get_linesize()
            if lh * len(lines) <= maxh and all(self.font(size).size(ln)[0] <= maxw for ln in lines):
                break
            size = int(size * 0.9)
        lines = self._wrap(m["text"], size, maxw)
        f = self.font(size)
        lh = f.get_linesize()
        met = f.metrics("H")
        ink = (met[0][3] - met[0][2]) if met and met[0] else int(size * 0.72)
        self._msg_box = {"lines": lines, "size": size, "line_h": lh, "ink": ink,
                         "width": max((f.size(ln)[0] for ln in lines), default=1)}
        y = rect.centery - lh * len(lines) // 2
        for ln in lines:
            if on or not m["flash"]:
                self.text(ln, size, col, midtop=(rect.centerx, y))
            y += lh

    def _draw_cue_tile(self, rect, kind, age, dur, u, panel_bg):
        """NEXT / BACK tile.  age = seconds since the last press (None = idle).
        Each press restarts the animation: a quick white punch, then the colour wipes in
        (NEXT left->right, BACK right->left) with chevrons sweeping the same way, holds, fades."""
        pg, c = self.pg, self.c
        rad = int(18 * u)
        hue = c["green"] if kind == "next" else c["red"]
        idle_col = c["panel"]
        fwd = kind == "next"
        if panel_bg:
            pg.draw.rect(self.screen, idle_col, rect, border_radius=rad)
        else:
            pg.draw.rect(self.screen, c["dim"], rect, max(2, int(3 * u)), border_radius=rad)
        lit_amount = 0.0
        if age is not None:
            anim = self.d.get("cue_animation", True)
            WIPE, PUNCH, FADE = 0.28, 0.10, 0.35
            p = min(1.0, age / WIPE) if anim else 1.0
            ease = 1 - (1 - p) ** 3
            fade = 1.0 if age < dur - FADE else max(0.0, (dur - age) / FADE)
            col = tuple(int(h * fade + k * (1 - fade)) for h, k in zip(hue, idle_col))
            layer = pg.Surface(rect.size, pg.SRCALPHA)
            w = int(rect.width * ease)
            fill = pg.Rect(0, 0, w, rect.height) if fwd else pg.Rect(rect.width - w, 0, w, rect.height)
            pg.draw.rect(layer, (*col, 255), fill)
            # chevrons sweeping in the direction of travel
            if anim and age < 0.75:
                q = age / 0.75
                ch = int(rect.height * 0.28)
                alpha = int(150 * (1 - q))
                for n in range(3):
                    off = (q * 1.25 - n * 0.16) * rect.width
                    x = int(off) if fwd else int(rect.width - off)
                    cy = rect.height // 2
                    pts = ([(x, cy - ch), (x + ch, cy), (x, cy + ch), (x - ch // 2, cy + ch), (x + ch // 2, cy),
                            (x - ch // 2, cy - ch)] if fwd else
                           [(x, cy - ch), (x - ch, cy), (x, cy + ch), (x + ch // 2, cy + ch), (x - ch // 2, cy),
                            (x + ch // 2, cy - ch)])
                    pg.draw.polygon(layer, (255, 255, 255, alpha), pts)
            # white punch on every press, so quick repeats are visible
            if age < PUNCH:
                punch = pg.Surface(rect.size, pg.SRCALPHA)
                punch.fill((255, 255, 255, int(210 * (1 - age / PUNCH))))
                layer.blit(punch, (0, 0))
            mask = pg.Surface(rect.size, pg.SRCALPHA)
            pg.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=rad)
            layer.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MIN)
            self.screen.blit(layer, rect.topleft)
            lit_amount = ease * fade
        fg = (0, 0, 0) if lit_amount > 0.5 else c["dim"]
        cy = rect.centery
        tri = int(34 * u)
        label = "NEXT" if fwd else "BACK"
        lw = self.font(60 * u).size(label)[0]
        lx = rect.centerx - (lw + tri + int(20 * u)) // 2
        if not fwd:
            pg.draw.polygon(self.screen, fg, [(lx, cy), (lx + tri, cy - tri), (lx + tri, cy + tri)])
            self.text(label, 60 * u, fg, midleft=(lx + tri + int(20 * u), cy))
        else:
            self.text(label, 60 * u, fg, midleft=(lx, cy))
            ax = lx + lw + int(20 * u)
            pg.draw.polygon(self.screen, fg, [(ax + tri, cy), (ax, cy - tri), (ax, cy + tri)])

    def _draw_progress(self, rect, total, sumup, elapsed, overtime, live, u, now):
        """Track = the talk laid out in zones (green | yellow | red end-cap for overtime).
        Filled = how much has elapsed.  A white marker shows 'now'."""
        pg, c = self.pg, self.c
        rad = rect.height // 2
        track_bg = c.get("lamp_off", (38, 38, 38))
        pg.draw.rect(self.screen, track_bg, rect, border_radius=rad)
        if not total or total <= 0:
            return
        sumup = max(0, min(sumup, total))
        scale = float(self.d.get("progress_overtime_scale", 0.15))
        span = total * (1.0 + scale)                       # bar length in seconds
        x0, w = rect.left, rect.width
        to_x = lambda sec: x0 + int(w * max(0.0, min(sec, span)) / span)  # noqa: E731
        zones = [(0, total - sumup, c["green"]), (total - sumup, total, c["yellow"]),
                 (total, span, c["red"])]
        el = elapsed if elapsed is not None else 0
        clip = rect.inflate(-2, -2)
        dim = 0.28
        layer = pg.Surface(rect.size, pg.SRCALPHA)
        for a, b, col in zones:
            if b <= a:
                continue
            xa, xb = to_x(a) - x0, to_x(b) - x0
            # unfilled part of the zone: dim tint;  filled part: full colour
            tint = tuple(int(t * dim + k * (1 - dim)) for t, k in zip(col, track_bg))
            pg.draw.rect(layer, (*tint, 255), (xa, 0, xb - xa, rect.height))
            fill_to = min(max(to_x(el) - x0, xa), xb)
            if fill_to > xa and live:
                pg.draw.rect(layer, (*col, 255), (xa, 0, fill_to - xa, rect.height))
            elif fill_to > xa:
                grey = tuple(int(v * 0.55) for v in col)
                pg.draw.rect(layer, (*grey, 255), (xa, 0, fill_to - xa, rect.height))
        # round the ends by masking with a rounded rect
        mask = pg.Surface(rect.size, pg.SRCALPHA)
        pg.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=rad)
        layer.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MIN)
        self.screen.blit(layer, rect.topleft)
        # zone dividers
        for sec in (total - sumup, total):
            if 0 < sec < span and not (sec == total - sumup and sumup == 0):
                x = to_x(sec)
                pg.draw.line(self.screen, c["background"], (x, clip.top), (x, clip.bottom), max(2, int(4 * u)))
        # 'now' marker (blinks while over time)
        if elapsed is not None and elapsed > 0:
            x = to_x(el)
            over = overtime is not None and overtime > 0
            if not (over and el >= span and int(now * 2) % 2):
                mw = max(3, int(6 * u))
                pg.draw.rect(self.screen, (255, 255, 255),
                             (x - mw // 2, rect.top - int(6 * u), mw, rect.height + int(12 * u)),
                             border_radius=mw // 2)

    def handle_key(self, ev):
        pg = self.pg
        mods = pg.key.get_mods()
        if ev.key == pg.K_q and mods & (pg.KMOD_CTRL | pg.KMOD_META):   # Ctrl+Q, or Cmd+Q on Mac
            return False
        if self.settings.open:
            self.settings.key(ev)
            return True
        kind = self.cue_keymap.get(ev.key) if self.cue_enabled else None
        if kind and self.cue_dispatch is not None:     # PerfectCue USB keystroke
            self.cue_dispatch.cue_event(kind)
            return True
        if ev.key in (pg.K_s, pg.K_F2):
            self.settings.show()
            return True
        if ev.key == pg.K_ESCAPE:
            if self.fullscreen:          # Esc leaves fullscreen; it never quits by accident
                self.toggle_fullscreen()
            return True
        if ev.key == pg.K_F11 or (ev.key == pg.K_RETURN and mods & pg.KMOD_ALT):
            self.toggle_fullscreen()
        elif ev.key == pg.K_F10:
            self.next_display()
        elif ev.key == pg.K_h:
            self._hint_until = time.time() + 5.0
        elif ev.key == pg.K_d:
            self.debug = not self.debug
        elif ev.key == pg.K_m:
            self.primary = FIELDS[(FIELDS.index(self.primary) + 1) % len(FIELDS)]
        elif ev.key == pg.K_k:
            cur = tuple(self.c["background"])
            i = self.bg_presets.index(cur) if cur in self.bg_presets else -1
            self.c["background"] = self.bg_presets[(i + 1) % len(self.bg_presets)]
            self._toast = (f"BACKGROUND  {self._bg_name(self.c['background'])}", time.time() + 2.5)
        elif ev.key == pg.K_l:
            self.show_lights = not self.show_lights
            self._toast = (f"TRAFFIC LIGHTS {'ON' if self.show_lights else 'OFF'}", time.time() + 2.0)
        elif ev.key == pg.K_t:
            self.show_text = self.cfg["display"]["show_text"] = not self.show_text
            self._toast = (f"ON-SCREEN TEXT {'ON' if self.show_text else 'OFF'}", time.time() + 2.0)
        elif ev.key == pg.K_g:
            self.show_progress = not self.show_progress
            self._toast = (f"PROGRESS BAR {'ON' if self.show_progress else 'OFF'}", time.time() + 2.0)
        elif ev.key in (pg.K_LEFTBRACKET, pg.K_RIGHTBRACKET):
            self.set_cue_scale(step_cue_scale(self.cue_scale, 1 if ev.key == pg.K_RIGHTBRACKET else -1))
            self._toast = (f"PERFECTCUE BUTTONS {round(self.cue_scale * 100)} %", time.time() + 2.0)
        elif ev.key == pg.K_p:
            self.set_cue_enabled(not self.cue_enabled)
            self._toast = (f"PERFECTCUE {'ON' if self.cue_enabled else 'OFF (timer only)'}", time.time() + 2.5)
        elif ev.key == pg.K_z:
            self.stop_at_zero = not self.stop_at_zero
            self._toast = (f"STOP AT ZERO {'ON' if self.stop_at_zero else 'OFF'}", time.time() + 2.0)
        return True

    # ---- remember settings: whatever is on screen is written to config.json by itself, so the
    #      clock always opens the way it was last left (web page, Settings or keyboard alike)
    def _live_to_cfg(self):
        """Copy what the clock is showing now into cfg (keyboard toggles only change the screen)."""
        d = self.cfg["display"]
        d["traffic_lights"], d["progress_bar"] = bool(self.show_lights), bool(self.show_progress)
        d["stop_at_zero"], d["primary_field"] = bool(self.stop_at_zero), self.primary
        d["show_text"], d["text"] = bool(self.show_text), dict(self.text_opts)
        d["idle_show_clock"], d["show_blank"] = bool(self.idle_clock), bool(self.show_blank)
        d["cue_panel_scale"] = self.cue_scale
        d["colors"]["background"] = [int(x) for x in self.c["background"]]
        if not (self.args.windowed or self.args.fullscreen):   # a start-up flag is not a choice
            d["mode"] = "fullscreen" if self.fullscreen else "window"
        if self.args.display is None:
            d["index"] = self.display_index
        if self.args.web_port and self.web_port == self.args.web_port:
            self.cfg.setdefault("web", {})["port"] = self._config_web_port

    def autosave(self, force: bool = False):
        """Save the settings if they changed; checked at most once a second, and at exit."""
        now = time.time()
        if not force and now < self._autosave_at:
            return
        self._autosave_at = now + 1.0
        if self.args.run_seconds or self.args.replay or getattr(self.ports, "simulated", False):
            return                                   # tests, replays and --sim never touch config.json
        self._live_to_cfg()
        snap = settings_snapshot(self.cfg)
        if self._saved_snap is None:                 # first look: what we started with
            self._saved_snap = snap
            return
        if snap == self._saved_snap:
            return
        self._saved_snap = snap                      # also on failure: no retry every second
        try:
            save_settings(self.cfg, self.args.config)
        except OSError as e:
            logging.warning("could not remember settings in config.json: %s", e)

    def set_cue_scale(self, v):
        self.cue_scale = self.cfg["display"]["cue_panel_scale"] = clamp_cue_scale(v)

    def set_cue_enabled(self, on: bool):
        """PerfectCue master switch: panel, USB keys, serial port - all at once."""
        self.cue_enabled = bool(on)
        self.cfg.setdefault("perfectcue", {})["enabled"] = self.cue_enabled
        with self.state.lock:
            self.state.cue_enabled = self.cue_enabled
            if not self.cue_enabled:
                self.state.fwd_at = self.state.rev_at = 0.0
                self.state.blank = False
        if not self.ports.simulated:
            self.ports.apply("cue")

    @staticmethod
    def _bg_name(rgb):
        names = {(0, 0, 0): "BLACK", (0, 177, 64): "CHROMA GREEN", (0, 71, 187): "CHROMA BLUE",
                 (255, 0, 255): "MAGENTA", (255, 255, 255): "WHITE"}
        return names.get(tuple(rgb), "RGB {} {} {}".format(*rgb))

    def run(self):
        pg = self.pg
        clock = pg.time.Clock()
        end_at = time.time() + self.args.run_seconds if self.args.run_seconds else None
        running = True
        while running:
            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    running = False
                elif ev.type == pg.KEYDOWN:
                    running = self.handle_key(ev)
                elif ev.type == pg.MOUSEWHEEL and self.settings.open:
                    self.settings.wheel(ev.y)
                elif ev.type == pg.MOUSEBUTTONDOWN and self.settings.open:
                    if ev.button == 1:
                        self.settings.click(ev.pos)
                elif ev.type == pg.MOUSEBUTTONDOWN and ev.button == 3:
                    self.settings.show()
                elif ev.type == pg.MOUSEBUTTONDOWN and ev.button == 1:
                    now = time.time()
                    if now - self._last_click < 0.4:
                        self.toggle_fullscreen()
                        self._last_click = 0.0
                    else:
                        self._last_click = now
                elif ev.type == pg.VIDEORESIZE and not self.fullscreen:
                    self.screen = pg.display.get_surface()
                    self.window_size = self.screen.get_size()
                    self.fonts.clear()
                    self.cells.clear()
            while not self.web_cmds.empty():
                try:
                    self.apply_cmd(self.web_cmds.get_nowait())
                except Exception as e:  # noqa: BLE001 - a bad web command never stops the clock
                    logging.warning("web command failed: %s", e)
            self.autosave()
            self.draw()
            if self.settings.open:
                self.settings.draw()
            pg.display.flip()
            if end_at and time.time() >= end_at:
                if self.args.screenshot:
                    pg.image.save(self.screen, self.args.screenshot)
                running = False
            clock.tick(self.d["fps"])
        if not self.args.run_seconds:
            self.save_window_state()
        self.autosave(force=True)
        pg.quit()


# --------------------------------------------------------------------------- tools

def cmd_list_ports():
    if list_ports is None:
        print("pyserial not installed:  pip install pyserial")
        return
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
    for p in ports:
        print(f"{p.device:8s}  {p.description}  [{p.hwid}]")


def cmd_sniff(port, baud):
    """Hex + ASCII dump. Use on the TP-2000X DB9 side, or on a USB-RS485 adapter to study the raw bus."""
    if serial is None:
        print("pyserial not installed:  pip install pyserial")
        return
    print(f"Sniffing {port} @ {baud} 8N1 - Ctrl+C to stop")
    with serial.Serial(port, baud, timeout=0.1) as ser:
        while True:
            data = ser.read(64)
            if data:
                hx = " ".join(f"{b:02X}" for b in data)
                asc = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
                print(f"{time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}  {hx:<48s}  {asc}",
                      flush=True)


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=f"{APP_NAME} v{VERSION}")
    ap.add_argument("--config", help="path to config.json (default: next to the program)")
    ap.add_argument("--sim", action="store_true", help="simulate Limitimer + PerfectCue")
    ap.add_argument("--replay", metavar="CAPTURE.txt", help="play back an RS485Capture file (RJ45 direct)")
    ap.add_argument("--replay-speed", type=float, default=1.0, help="replay speed multiplier")
    ap.add_argument("--display", type=int, help="display index override (0 = primary)")
    ap.add_argument("--windowed", "--window", action="store_true", help="start in a resizable window")
    ap.add_argument("--fullscreen", action="store_true", help="start fullscreen")
    ap.add_argument("--web-port", type=int, help="web control port (default from config, 8080)")
    ap.add_argument("--no-web", action="store_true", help="don't start the web control page")
    ap.add_argument("--list-ports", action="store_true", help="list COM ports and exit")
    ap.add_argument("--sniff", metavar="PORT", help="hex-dump a COM port and exit")
    ap.add_argument("--baud", type=int, default=9600, help="baud for --sniff")
    ap.add_argument("--window-size", metavar="WxH", help="window size, e.g. 1920x1080 (with --window)")
    ap.add_argument("--run-seconds", type=float, help=argparse.SUPPRESS)
    ap.add_argument("--screenshot", help=argparse.SUPPRESS)
    ap.add_argument("--open-settings", nargs="?", const="", metavar="ROW", help=argparse.SUPPRESS)
    args = ap.parse_args()

    log_path = os.path.join(app_dir(), "czechit_clock.log")
    handlers = [RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=2)]
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)

    if args.list_ports:
        cmd_list_ports()
        return
    if args.sniff:
        try:
            cmd_sniff(args.sniff, args.baud)
        except KeyboardInterrupt:
            pass
        return

    cfg = load_config(args.config)
    if args.window_size:
        try:
            w, h = (int(x) for x in re.split("[x,X*]", args.window_size))
            cfg["display"]["window_size"] = [w, h]
            args.windowed = True
        except ValueError:
            logging.warning("--window-size %s: expected WxH, e.g. 1920x1080", args.window_size)
    logging.info("%s v%s starting (python %s, frozen=%s, args=%s)", APP_NAME, VERSION,
                 sys.version.split()[0], getattr(sys, "frozen", False), sys.argv[1:])
    state = ShowState()
    dispatch = Dispatcher(state, cfg)

    if args.replay:
        args.sim = True
    ports = PortManager(cfg, dispatch, state, simulated=args.sim, config_path=args.config)
    if args.replay:
        Replay(args.replay, dispatch, args.replay_speed).start()
    elif args.sim:
        Simulator(dispatch).start()
    elif serial is None:
        logging.error("pyserial is not installed (pip install pyserial) - running without serial input")
    ports.start_all()

    ck = cfg.get("cue_keys", {})
    if ck.get("enabled", True) and ck.get("global") and sys.platform == "win32":
        GlobalCueKeys(ck, dispatch).start()
    renderer = Renderer(cfg, state, args, ports)
    wc = cfg.get("web", {})
    if wc.get("enabled", True) and not args.no_web:
        ok, msg = renderer.start_web(args.web_port or wc.get("port", DEFAULT_WEB_PORT))
        if not ok:
            renderer._toast = (f"{msg}  -  press S to pick another", time.time() + 10.0)
    if args.open_settings is not None:
        renderer.settings.show()
        if args.open_settings != "":                 # layout checks: open one row's list too
            renderer.settings.open_menu(int(args.open_settings))
    if not args.sim:
        present = {p for p, _ in PortManager.available()}
        missing = [f"{cfg[r]['port']}" for r in PortManager.ROLES
                   if cfg[r].get("enabled") and cfg[r].get("port") not in present]
        if missing:
            renderer._toast = (f"{', '.join(missing)} not found  -  press S to choose COM ports",
                               time.time() + 10.0)
    try:
        renderer.run()
    finally:
        ports.flush_programs()               # a change made in the last half second


def _report_crash(exc: BaseException):
    """Never fail silently: log the traceback and, in the no-console .exe, show a message box."""
    import traceback
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_path = os.path.join(app_dir(), "czechit_clock.log")
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} CRASH\n{tb}\n")
    except OSError:
        pass
    if sys.stderr is not None:
        print(tb, file=sys.stderr)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, f"{APP_NAME} stopped with an error:\n\n{tb[-1500:]}\n\nFull details: {log_path}",
                APP_NAME, 0x10)
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001
        _report_crash(exc)
        sys.exit(1)
