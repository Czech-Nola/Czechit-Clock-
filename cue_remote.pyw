"""Czechit Clock - PerfectCue remote.

A small window with BACK / BLANK / NEXT buttons.  Each press goes to the Czechit Clock on the
show PC (web API, POST /api/cmd {"cmd": "cue_button"}), and the clock sends the byte on its
PerfectCue port: the cue light then lights the button and, if a computer is plugged into its
USB, sends that computer the arrow key - the same as pressing the button on the cue light.

Keys while this window has focus: Right / Space / Page Down = NEXT, Left / Page Up = BACK, B = BLANK.

    pythonw cue_remote.pyw                       # clock at 192.168.0.237:8080
    pythonw cue_remote.pyw 192.168.0.50:8080     # another clock
"""
import base64
import json
import sys
import threading
import tkinter as tk
import urllib.error
import urllib.request

DEFAULT_CLOCK = "192.168.0.237:8080"


class Remote:
    def __init__(self, root: tk.Tk, address: str, password: str = ""):
        self.root, self.password = root, password
        root.title("PerfectCue remote")
        root.configure(bg="#111")
        root.attributes("-topmost", True)

        top = tk.Frame(root, bg="#111")
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="Clock", fg="#aaa", bg="#111").pack(side="left")
        self.addr = tk.StringVar(value=address)
        tk.Entry(top, textvariable=self.addr, width=22).pack(side="left", padx=6)
        self.blank = None                               # blank state as the clock reports it

        row = tk.Frame(root, bg="#111")
        row.pack(padx=10, pady=6)
        big = ("Segoe UI", 20, "bold")
        self.b_back = tk.Button(row, text="◀  BACK", font=big, width=8, height=2, bg="#b22", fg="white",
                                activebackground="#e44", command=lambda: self.send("back"))
        self.b_blank = tk.Button(row, text="BLANK", font=big, width=7, height=2, bg="#444", fg="white",
                                 activebackground="#666", command=lambda: self.send("blank"))
        self.b_next = tk.Button(row, text="NEXT  ▶", font=big, width=8, height=2, bg="#1a1", fg="white",
                                activebackground="#3c3", command=lambda: self.send("next"))
        for b in (self.b_back, self.b_blank, self.b_next):
            b.pack(side="left", padx=5)

        self.status = tk.StringVar(value="Keys: ← BACK   → / Space NEXT   B BLANK")
        tk.Label(root, textvariable=self.status, fg="#ccc", bg="#111", anchor="w").pack(fill="x", padx=10, pady=(0, 10))

        for k in ("<Right>", "<space>", "<Next>"):
            root.bind(k, lambda e: self.send("next"))
        for k in ("<Left>", "<Prior>"):
            root.bind(k, lambda e: self.send("back"))
        root.bind("<b>", lambda e: self.send("blank"))
        root.bind("<B>", lambda e: self.send("blank"))
        self.poll()

    # ---- talking to the clock
    def _url(self, path: str) -> str:
        a = self.addr.get().strip().rstrip("/")
        if not a.startswith("http"):
            a = "http://" + a
        return a + path

    def _request(self, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self._url(path), data=data,
                                     headers={"Content-Type": "application/json"} if data else {})
        if self.password:
            tok = base64.b64encode(f"remote:{self.password}".encode()).decode()
            req.add_header("Authorization", f"Basic {tok}")
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.loads(r.read() or b"{}")

    def send(self, button: str):
        self.status.set(f"sending {button.upper()} …")

        def work():
            try:
                self._request("/api/cmd", {"cmd": "cue_button", "button": button})
                msg = f"{button.upper()} sent"
            except urllib.error.HTTPError as e:
                msg = f"clock refused: HTTP {e.code}"
            except Exception as e:  # noqa: BLE001
                msg = f"can't reach the clock: {e.__class__.__name__}"
            self.root.after(0, self.status.set, msg)
            self.root.after(300, self.poll_once)
        threading.Thread(target=work, daemon=True).start()

    def poll_once(self):
        def work():
            try:
                st = self._request("/api/state")
                blank = _find_blank(st)
                port = st.get("settings", {}).get("cue_port", "?")
            except Exception:  # noqa: BLE001
                blank, port = None, None
            self.root.after(0, self._show, blank, port)
        threading.Thread(target=work, daemon=True).start()

    def _show(self, blank, port):
        self.blank = blank
        if blank is None:
            self.b_blank.configure(bg="#444", text="BLANK")
        else:
            self.b_blank.configure(bg="#c90" if blank else "#444", text="BLANK ●" if blank else "BLANK")
        self.root.title(f"PerfectCue remote - {port}" if port else "PerfectCue remote - no clock")

    def poll(self):
        self.poll_once()
        self.root.after(2000, self.poll)


def _find_blank(st: dict):
    """The clock's BLANK state from /api/state (view.cue.blank on current builds)."""
    v = st.get("view", {})
    for d in (v.get("cue", {}), v, st.get("cue", {})):
        if isinstance(d, dict) and isinstance(d.get("blank"), bool):
            return d["blank"]
    return None


def main():
    address = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CLOCK
    password = sys.argv[2] if len(sys.argv) > 2 else ""
    root = tk.Tk()
    Remote(root, address, password)
    root.resizable(False, False)
    root.mainloop()


if __name__ == "__main__":
    main()
