#!/usr/bin/env python3
"""
rs485_capture.py - listen-only capture of the DSAN Limitimer / PerfectCue RJ45 (RS-485) bus.

The RJ45 bus format is undocumented. This tool records it so it can be decoded.

  1) Find the baud rate:
       python rs485_capture.py COM5 --scan
     Tries common baud/parity settings, a few seconds each, while the timer is running.
     The right setting usually shows steady packets, few framing errors and repeating patterns.

  2) Capture:
       python rs485_capture.py COM5 --baud 9600
     Prints one line per packet (split on idle gaps) and saves everything to capture_*.txt.
     Type a note and press Enter at any time (e.g. "pressed FORWARD", "timer 05:00 start")
     and it gets stamped into the log. That's what makes decoding possible.

  Or just double-click RS485Capture.exe: it lists your COM ports and asks what to do.

This tool NEVER transmits. Leave the adapter's TX disabled if it has a switch.
"""
from __future__ import annotations

import argparse
import collections
import os
import sys
import threading
import time

import serial
from serial.tools import list_ports


def here() -> str:
    """Folder of the .exe (or script) - captures are saved next to it."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

CAPTURE_DONE = threading.Event()   # set when a capture ends; a later Enter just closes the tool

BAUDS = [9600, 19200, 4800, 38400, 2400, 57600, 1200, 115200, 31250, 250000]
PARITIES = ["N", "E"]


def hexs(b: bytes) -> str:
    return " ".join(f"{x:02X}" for x in b)


def asc(b: bytes) -> str:
    return "".join(chr(x) if 32 <= x < 127 else "." for x in b)


def scan(port: str, seconds: float, bauds, parities):
    print(f"Scanning {port}: {seconds:.0f}s per setting. Keep the timer RUNNING and press some buttons.\n")
    print(f"{'setting':>12} {'bytes':>7} {'pkts':>6} {'distinct':>8} {'top 4-gram hits':>16} {'printable':>9}  sample")
    results = []
    for baud in bauds:
        for par in parities:
            try:
                with serial.Serial(port, baud, parity=par, bytesize=8, stopbits=1, timeout=0.02) as s:
                    s.reset_input_buffer()
                    data = bytearray()
                    pkts, last = 0, 0.0
                    end = time.time() + seconds
                    while time.time() < end:
                        chunk = s.read(256)
                        if chunk:
                            now = time.time()
                            if now - last > 0.01:
                                pkts += 1
                            last = now
                            data += chunk
            except Exception as e:  # noqa: BLE001 - some adapters reject odd bauds
                print(f"{baud:>8} 8{par}1  error: {e}")
                continue
            n = len(data)
            grams = collections.Counter(bytes(data[i:i + 4]) for i in range(max(0, n - 3)))
            top = grams.most_common(1)[0][1] if grams else 0
            printable = sum(32 <= x < 127 for x in data) / n if n else 0
            distinct = len(set(data))
            dominant = collections.Counter(data).most_common(1)[0][1] / n if n else 1.0
            print(f"{baud:>8} 8{par}1 {n:>7} {pkts:>6} {distinct:>8} {top:>16} {printable:>8.0%}  {hexs(bytes(data[:16]))}")
            results.append({"baud": baud, "par": par, "n": n, "top": top,
                            "distinct": distinct, "dominant": dominant})
    if not results or max(r["n"] for r in results) == 0:
        print("\nNo data received at any setting.")
        print("Check: timer running?  A/B swapped?  ground connected?  correct COM port?")
        return None
    best = rank(results)
    if not best:
        print("\nData arrives, but no setting looks like clean framed data.")
        print("Try swapping A and B, then scan again.")
        return None
    print("\nMost likely settings (best first):")
    for r_ in best[:3]:
        print(f"  {r_['baud']:>6} 8{r_['par']}1   score {r_['score']:.2f}   "
              f"({r_['top']} repeats in {r_['n']} bytes, {r_['distinct']} distinct values)")
    b = best[0]
    print(f"\n->  RS485Capture.exe {port} --baud {b['baud']} --parity {b['par']}")
    print("(Too-fast settings read the line as runs of one value - 00, E0, FC - and are ignored.)")
    return b["baud"], b["par"]


EVENT_BAUDS = [19200, 9600, 38400, 4800, 57600, 115200, 2400, 1200]


def event_scan(port: str, seconds: float = 10.0):
    """For devices that only talk on a button press (PerfectCue): one setting at a time,
    ask for presses, and stop listening early once a burst has clearly arrived."""
    print(f"Button-press scan on {port}: {len(EVENT_BAUDS)} speeds, up to {seconds:.0f}s each.")
    print("At each speed, press FORWARD on the remote 3-4 times (about once a second).\n")
    results = []
    for baud in EVENT_BAUDS:
        try:
            with serial.Serial(port, baud, parity="N", bytesize=8, stopbits=1, timeout=0.05) as s:
                s.reset_input_buffer()
                print(f"  {baud:>6} 8N1  -> press FORWARD now ", end="", flush=True)
                data, bursts, last = bytearray(), 0, 0.0
                end = time.time() + seconds
                while time.time() < end:
                    chunk = s.read(256)
                    now = time.time()
                    if chunk:
                        if now - last > 0.2:
                            bursts += 1
                            print("*", end="", flush=True)
                        last = now
                        data += chunk
                    elif bursts >= 3 and now - last > 1.5:
                        break                       # got enough presses at this speed
        except Exception as e:  # noqa: BLE001
            print(f"error: {e}")
            continue
        n = len(data)
        print(f"\n         {n} bytes in {bursts} burst(s)  {hexs(bytes(data[:24]))}")
        results.append({"baud": baud, "par": "N", "n": n, "bursts": bursts,
                        "distinct": len(set(data)),
                        "dominant": (collections.Counter(data).most_common(1)[0][1] / n) if n else 1.0})
    heard = [r for r in results if r["n"]]
    if not heard:
        print("\nNothing at any speed. Check, in this order:")
        print("  1. Swap A+ and B- on the adapter and run this again.")
        print("  2. Meter on DC volts across RJ45 pin 3 and pin 2 while pressing FORWARD:")
        print("     the reading should flicker. If it never moves, try the cue light's other RJ45 jack.")
        print("  3. Does the cue light itself react to the remote (lights / beep)?")
        return None
    # best = several bursts, varied bytes, not one value repeated (too-fast settings give 00/FF runs)
    best = max(heard, key=lambda r: (r["bursts"] >= 2, r["distinct"] >= 3 and r["dominant"] < 0.6,
                                     r["distinct"], r["n"]))
    print(f"\nBest guess: {best['baud']} 8N1  ({best['n']} bytes, {best['bursts']} bursts, "
          f"{best['distinct']} distinct values)")
    return best["baud"], "N"


def rank(results):
    """Score each setting: real framed data repeats (same message shape) but still has variety.

    Rejects the classic false positives: a baud far too high turns every bit into a run of
    identical bytes (few distinct values, one dominant value); far too low gives a trickle.
    Adds a bonus when 8N1 and 8E1 at the same baud differ a lot - the right baud is the one
    where the wrong parity setting visibly breaks the framing.
    """
    by_key = {(r["baud"], r["par"]): r for r in results}
    out = []
    for r in results:
        if r["n"] < 40 or r["distinct"] < 10 or r["dominant"] > 0.45:
            continue
        ratio = r["top"] / r["n"]
        other = by_key.get((r["baud"], "E" if r["par"] == "N" else "N"))
        contrast = 0.0
        if other and other["n"]:
            o_ratio = other["top"] / other["n"]
            contrast = max(0.0, ratio - o_ratio)          # this parity frames better than the other
        score = ratio + contrast
        out.append({**r, "score": score})
    return sorted(out, key=lambda r: r["score"], reverse=True)


def capture(port: str, baud: int, parity: str, gap_ms: float, outfile: str | None):
    # open the port FIRST: if it fails, no empty capture file and no note listener is left behind
    ser = serial.Serial(port, baud, parity=parity, bytesize=8, stopbits=1, timeout=0)
    outfile = outfile or os.path.join(here(), time.strftime(f"capture_%Y%m%d_%H%M%S_{baud}{parity}.txt"))
    print("Capturing - type a note + Enter to mark what you're doing.  Ctrl+C to stop.\n")
    log = open(outfile, "w", encoding="utf-8")

    def out(line: str):
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()

    out(f"# port={port} baud={baud} 8{parity}1 gap={gap_ms}ms started {time.strftime('%Y-%m-%d %H:%M:%S')}")
    out("# time          +ms   len  hex | ascii")

    def notes():
        n = 0
        for line in sys.stdin:
            if CAPTURE_DONE.is_set():      # this Enter was meant for "Press Enter to close"
                os._exit(0)
            n += 1
            out(f"######## NOTE {n}: {line.strip()}  ({time.strftime('%H:%M:%S')})")

    threading.Thread(target=notes, daemon=True).start()

    t0 = time.time()
    last_pkt = t0
    with ser as s:
        pkt = bytearray()
        last_byte = 0.0
        try:
            while True:
                chunk = s.read(512)
                now = time.time()
                if chunk:
                    if pkt and (now - last_byte) * 1000 > gap_ms:
                        emit(out, pkt, last_pkt, t0)
                        last_pkt = now
                        pkt = bytearray()
                    pkt += chunk
                    last_byte = now
                else:
                    if pkt and (now - last_byte) * 1000 > gap_ms:
                        emit(out, pkt, last_pkt, t0)
                        last_pkt = now
                        pkt = bytearray()
                    time.sleep(0.001)
        except KeyboardInterrupt:
            if pkt:
                emit(out, pkt, last_pkt, t0)
    CAPTURE_DONE.set()
    out("# stopped")
    log.close()
    print(f"\nSaved {outfile}")


_prev = [0.0]


def emit(out, pkt: bytes, _last, t0):
    now = time.time()
    delta = (now - _prev[0]) * 1000 if _prev[0] else 0
    _prev[0] = now
    ts = time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"
    out(f"{ts} {delta:>7.0f} {len(pkt):>4}  {hexs(pkt)} | {asc(pkt)}")


def ask(prompt: str, default: str = "") -> str:
    try:
        v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        v = ""
    return v or default


def parse_setting(text: str):
    """'19200', '19200 N', '19200,N', '19200N', '19200 8N1' -> (19200, 'N' or None)."""
    import re
    m = re.match(r"\s*(\d+)\s*[,;/ ]*\s*(?:8?([NEOneo])1?)?\s*$", text)
    if not m:
        raise ValueError(f"didn't understand '{text}' - type a speed like 19200, optionally followed by N, E or O")
    return int(m.group(1)), (m.group(2).upper() if m.group(2) else None)


def interactive():
    """Double-click mode: pick a port and an action from simple menus."""
    print("=" * 64)
    print(" RS485 Capture - listen-only recorder for the DSAN RJ45 bus")
    print("=" * 64)
    while True:
        ports = sorted(list_ports.comports(), key=lambda p: (len(p.device), p.device))
        if sys.platform == "darwin":       # macOS lists tty.* and cu.* - cu.* is the one to use
            ports = [p for p in ports if not p.device.startswith("/dev/tty.")
                     and "Bluetooth-Incoming" not in p.device and "debug-console" not in p.device]
        print("\nCOM ports found:")
        if not ports:
            print("  (none) - plug in the USB-RS485 adapter")
        for i, p in enumerate(ports, 1):
            print(f"  {i}) {p.device:7s} {p.description}")
        choice = ask("\nPick a number, type a port name (e.g. COM5 or /dev/cu.usbserial-110), R to rescan, or Q to quit",
                     "1" if len(ports) == 1 else "")
        if choice.lower() == "q":
            return
        if choice.lower() in ("r", ""):
            continue
        if choice.isdigit() and 1 <= int(choice) <= len(ports):
            port = ports[int(choice) - 1].device
        else:
            port = choice.upper() if choice.lower().startswith("com") else choice
            if sys.platform == "darwin" and not port.startswith("/dev/"):
                port = "/dev/" + port
        break

    print(f"\nPort {port}. What do you want to do?")
    print("  1) Scan for the baud rate - LIMITIMER (keep the timer RUNNING)")
    print("  2) Capture at 9600 8N1")
    print("  3) Capture at another baud / parity")
    print("  4) Scan for the baud rate - PERFECTCUE / anything that only talks on a button press")
    action = ask("Choice", "1")
    if action == "4":
        best = event_scan(port)
        if best and ask(f"\nStart capturing at {best[0]} 8{best[1]}1 now? (Y/n)", "y").lower().startswith("y"):
            capture(port, best[0], best[1], 5.0, None)
    elif action == "1":
        best = scan(port, 4.0, BAUDS, PARITIES)
        if best and ask(f"\nStart capturing at {best[0]} 8{best[1]}1 now? (Y/n)", "y").lower().startswith("y"):
            capture(port, best[0], best[1], 5.0, None)
    elif action == "3":
        baud, par = parse_setting(ask("Baud (e.g. 19200, or 19200 N)", "19200"))
        if par is None:
            par = ask("Parity N/E/O", "N").upper()[:1] or "N"
        capture(port, baud, par, 5.0, None)
    else:
        capture(port, 9600, "N", 5.0, None)


def main():
    if len(sys.argv) == 1:          # double-clicked: menus instead of arguments
        try:
            interactive()
        except KeyboardInterrupt:
            pass
        except Exception as e:  # noqa: BLE001 - show the problem instead of vanishing
            print(f"\nERROR: {e}")
            if "Access is denied" in str(e) or "PermissionError" in str(e):
                print("The port is in use - close CzechitClock.exe (or anything else using it) and try again.")
            elif "FileNotFoundError" in str(e):
                print("That COM port doesn't exist - check the number in Device Manager.")
        ask("\nPress Enter to close")
        return
    ap = argparse.ArgumentParser(description="Listen-only RS-485 capture for DSAN RJ45 bus")
    ap.add_argument("port", help="COM port of the USB-RS485 adapter, e.g. COM5")
    ap.add_argument("--scan", action="store_true", help="try common baud rates / parities")
    ap.add_argument("--scan-buttons", action="store_true",
                    help="scan for devices that only send on a button press (PerfectCue)")
    ap.add_argument("--seconds", type=float, default=4.0, help="seconds per setting when scanning")
    ap.add_argument("--baud", type=int, default=9600)
    ap.add_argument("--parity", default="N", choices=["N", "E", "O"])
    ap.add_argument("--gap-ms", type=float, default=5.0, help="idle time that splits packets")
    ap.add_argument("--out", help="output file (default capture_<time>.txt)")
    a = ap.parse_args()
    if a.scan_buttons:
        event_scan(a.port, max(a.seconds, 10.0))
    elif a.scan:
        scan(a.port, a.seconds, BAUDS, PARITIES)
    else:
        capture(a.port, a.baud, a.parity, a.gap_ms, a.out)


if __name__ == "__main__":
    main()
