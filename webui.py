"""Web control page served by Czechit Clock (single self-contained HTML page, no internet needed).

The preview is a one-for-one mirror of the main window: the clock works out what it draws
(Renderer._derive) and sends it as state["view"], and this page lays it out with the same
numbers.  Updates arrive as server-sent events the moment anything changes, so a cue press,
a new time or a message shows up here as fast as it shows up on the screen; if the browser
can't hold an event stream open, it falls back to polling.
"""

WEB_UI = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0d0f12">
<title>Czechit Clock Control</title>
<style>
  :root{
    --bg:#0d0f12; --card:#16191e; --card2:#1d2128; --line:#2a2f38; --text:#e9edf2; --mute:#8b94a3;
    --green:#00dc5a; --yellow:#ffc400; --red:#ff2d2d; --cyan:#3cc8ff; --accent:#3d8bff;
    --r:14px;
  }
  *{box-sizing:border-box}
  html,body{margin:0;background:var(--bg);color:var(--text);
    font:15px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  body{padding:max(12px,env(safe-area-inset-top)) 12px 40px}
  .wrap{max-width:980px;margin:0 auto;display:grid;gap:12px;grid-template-columns:1fr}
  @media(min-width:860px){.wrap{grid-template-columns:1.15fr 1fr}.span2{grid-column:1/-1}}
  header{display:flex;align-items:center;gap:10px;justify-content:space-between}
  header h1{font-size:18px;margin:0;letter-spacing:.02em}
  .conn{font-size:12px;color:var(--mute);display:flex;align-items:center;gap:6px}
  .dot{width:9px;height:9px;border-radius:50%;background:var(--red)}
  .dot.on{background:var(--green)}
  .card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:14px}
  .card h2{font-size:12px;text-transform:uppercase;letter-spacing:.12em;color:var(--mute);margin:0 0 10px}

  /* ---- preview: an exact mirror of the clock window, laid out in px by the same formulas */
  #pv{position:relative;width:100%;aspect-ratio:16/9;background:#000;border-radius:10px;overflow:hidden;
      font-family:"Bahnschrift","DIN Alternate","Segoe UI Semibold","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
      font-weight:700;font-variant-numeric:tabular-nums;user-select:none}
  #pv>div{position:absolute}
  #pv .txt{white-space:nowrap;line-height:1;transform:translateY(-50%)}
  #pv .mid{transform:translate(-50%,-50%)}
  #pv .rt{transform:translate(-100%,-50%)}
  #pvMain{white-space:nowrap;line-height:1;transform:translate(-50%,-50%)}
  #pvBeep{border-style:solid;border-color:var(--yellow);pointer-events:none}
  .lamp{border-radius:50%}
  .cueTile{overflow:hidden;display:flex;align-items:center;justify-content:center}
  .cueFill{position:absolute;top:0;bottom:0}
  .chev{position:absolute;clip-path:polygon(33.3% 0,100% 50%,33.3% 100%,0 100%,50% 50%,0 0);background:#fff}
  .punch{position:absolute;inset:0;background:#fff}
  .cueLabel{position:relative;display:flex;align-items:center;line-height:1;white-space:nowrap}
  .tri{width:0;height:0;border-style:solid}
  .status{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--mute);margin-top:10px}
  .status b{color:var(--text);font-weight:600}
  .feed{font-size:11px;color:var(--mute);margin-top:6px}

  /* controls */
  textarea,select,input[type=text]{width:100%;background:var(--card2);color:var(--text);border:1px solid var(--line);
    border-radius:10px;padding:10px 12px;font:inherit}
  textarea{min-height:76px;resize:vertical;font-size:17px;font-weight:600}
  .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .row>*{flex:1}
  .chips{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
  .chip{background:var(--card2);border:1px solid var(--line);color:var(--text);border-radius:999px;padding:7px 12px;font-size:13px;cursor:pointer}
  .chip:active{transform:scale(.97)}
  button{font:inherit;cursor:pointer;border:0;border-radius:10px;padding:11px 14px;font-weight:700;color:#fff;background:#2c323c}
  button.primary{background:var(--accent)} button.danger{background:#a3262b} button.good{background:#0f8a46}
  button:active{transform:scale(.98)}
  .colors{display:flex;gap:8px}
  .sw{width:34px;height:34px;border-radius:9px;border:2px solid transparent;cursor:pointer;flex:0 0 auto}
  .sw.sel{border-color:#fff;box-shadow:0 0 0 2px var(--bg) inset}
  .toggles{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .tg{display:flex;align-items:center;justify-content:space-between;background:var(--card2);border:1px solid var(--line);
    border-radius:10px;padding:10px 12px;cursor:pointer;user-select:none}
  .tg .knob{width:40px;height:24px;border-radius:12px;background:#3a404b;position:relative;transition:.15s}
  .tg .knob::after{content:"";position:absolute;width:18px;height:18px;border-radius:50%;background:#fff;top:3px;left:3px;transition:.15s}
  .tg.on .knob{background:var(--green)} .tg.on .knob::after{left:19px}
  label.small{font-size:12px;color:var(--mute);display:block;margin:10px 0 5px}
  .seg{display:flex;background:var(--card2);border:1px solid var(--line);border-radius:10px;overflow:hidden}
  .seg button{flex:1;border-radius:0;background:transparent;color:var(--mute);padding:9px 6px;font-weight:600}
  .seg button.sel{background:#2f3642;color:#fff}
  .hint{font-size:12px;color:var(--mute);margin-top:8px}
  /* Limitimer control */
  .ltpad{display:grid;gap:8px;margin-top:12px}
  .ltpad.off{opacity:.35;pointer-events:none}
  .lt4{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
  .lt2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .ltpad button{padding:12px 6px}
  .ltpad button.sel{background:var(--accent)}
  .ltpad button.on{box-shadow:0 0 0 2px var(--yellow) inset}
  #ltStart{font-size:19px;padding:16px}
  .ltset{display:grid;grid-template-columns:1fr auto;gap:8px}
  .cuepad{display:grid;grid-template-columns:1fr .8fr 1fr;gap:8px;margin-top:4px}
  .cuepad.off{opacity:.35;pointer-events:none}
  .cuepad button{padding:22px 6px;font-size:18px;letter-spacing:.04em}
  .cuepad .back{background:#a3262b} .cuepad .next{background:#0f8a46}
  .cuepad .blank.on{background:var(--yellow);color:#000}
  .cuepad button.flash{box-shadow:0 0 0 3px #fff inset}
  .ltset input{font-size:19px;font-variant-numeric:tabular-nums}
  .ltok{color:var(--green)} .ltbad{color:var(--red)}
  .toast{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);background:#232833;border:1px solid var(--line);
    padding:10px 16px;border-radius:10px;font-size:14px;opacity:0;transition:.2s;pointer-events:none;max-width:90vw;text-align:center}
  .toast.show{opacity:1}
</style>
</head>
<body>
<div class="wrap">
  <header class="span2">
    <h1>Czechit Clock</h1>
    <div class="conn"><span class="dot" id="dot"></span><span id="conn">connecting…</span></div>
  </header>

  <!-- live preview: exactly what the clock window is showing -->
  <section class="card">
    <h2>Live</h2>
    <div id="pv"></div>
    <div class="status">
      <span>Timer: <b id="stTimer">–</b></span>
      <span>PerfectCue: <b id="stCue">–</b></span>
      <span>Window: <b id="stWin">–</b></span>
      <span>Timer DIP: <b id="stDip">–</b></span>
    </div>
    <div class="feed" id="stFeed"></div>
  </section>

  <!-- message -->
  <section class="card">
    <h2>Message to presenter</h2>
    <textarea id="msgText" placeholder="Type a message…" maxlength="160"></textarea>
    <div class="chips" id="presets"></div>
    <div class="row">
      <div class="colors" id="msgColors"></div>
    </div>
    <label class="small">Show for</label>
    <div class="seg" id="msgDur">
      <button data-v="0" class="sel">Until cleared</button><button data-v="10">10 s</button><button data-v="30">30 s</button><button data-v="60">1 min</button>
    </div>
    <div class="toggles" style="margin-top:10px">
      <div class="tg" id="msgFlash"><span>Flash</span><span class="knob"></span></div>
      <div class="tg" id="msgBig"><span>Full screen</span><span class="knob"></span></div>
    </div>
    <div class="row" style="margin-top:12px">
      <button class="primary" id="msgSend">Send</button>
      <button class="danger" id="msgClear">Clear</button>
    </div>
    <div class="hint" id="msgNow"></div>
  </section>

  <!-- Limitimer control: the PC as a Secondary (sends presses) or as the Primary (is the timer) -->
  <section class="card">
    <h2>Limitimer control</h2>
    <div class="seg" id="ltRole"></div>
    <div class="hint" id="ltRoleHint"></div>
    <div class="ltpad off" id="ltPad">
      <div class="lt4">
        <button data-b="program1">P1</button><button data-b="program2">P2</button>
        <button data-b="program3">P3</button><button data-b="program4">P4</button>
      </div>
      <button class="good" id="ltStart" data-b="start_stop">Start / Stop</button>
      <div class="ltset">
        <input type="text" id="ltTime" inputmode="decimal" autocomplete="off"
               placeholder="Total time: 5 · 5:30 · 1:05:00" aria-label="Total time">
        <button id="ltSetTime">Set</button>
      </div>
      <div class="lt2">
        <button data-b="sumup_down">Sum-up −1:00</button><button data-b="sumup_up">Sum-up +1:00</button>
      </div>
      <div class="lt4">
        <button data-b="repeat">Repeat</button><button data-b="set_seconds">Set sec</button>
        <button data-b="blink">Blink</button><button data-b="beep">Beep</button>
      </div>
      <button class="danger" data-b="clear">Clear</button>
    </div>
    <div class="hint" id="ltLast"></div>
  </section>

  <!-- PerfectCue control: the clock sends the cue light's own bytes on its RJ45 port -->
  <section class="card">
    <h2>PerfectCue control</h2>
    <div class="cuepad off" id="cuePad">
      <button class="back" data-c="back">◀ BACK</button>
      <button class="blank" data-c="blank" id="cueBlank">BLANK</button>
      <button class="next" data-c="next">NEXT ▶</button>
    </div>
    <div class="hint" id="cueHint">Presses the cue light's buttons from here: it lights them and, if a computer is on
      its USB, sends that computer the arrow key. Keys on this page: ← BACK · → NEXT · B BLANK.</div>
    <div class="hint" id="cueLast"></div>
  </section>

  <!-- display -->
  <section class="card">
    <h2>Display</h2>
    <div class="toggles">
      <div class="tg" data-key="lights"><span>Traffic lights</span><span class="knob"></span></div>
      <div class="tg" data-key="bar"><span>Progress bar</span><span class="knob"></span></div>
      <div class="tg" data-key="stop"><span>Stop at zero</span><span class="knob"></span></div>
      <div class="tg" data-key="perfectcue"><span>PerfectCue</span><span class="knob"></span></div>
      <div class="tg" data-key="blank_btn"><span>BLANK button</span><span class="knob"></span></div>
      <div class="tg" data-key="idle_clock"><span>Clock when no data</span><span class="knob"></span></div>
      <div class="tg" data-key="fullscreen"><span>Fullscreen</span><span class="knob"></span></div>
    </div>
    <label class="small">PerfectCue button size <b id="cueScaleVal">100 %</b></label>
    <div class="row"><input type="range" id="cueScale" min="50" max="250" step="5" value="100" style="flex:1"></div>
    <label class="small">Main display</label>
    <div class="seg" id="primary">
      <button data-v="remaining">Remaining</button><button data-v="elapsed">Elapsed</button><button data-v="clock">Time of day</button>
    </div>
    <label class="small">Background</label>
    <div class="colors" id="bgColors"></div>
    <label class="small">Output</label>
    <select id="display"></select>
  </section>

  <!-- text -->
  <section class="card">
    <h2>Text on screen</h2>
    <div class="tg" id="txtAll" style="margin-bottom:8px"><span><b>Show text</b> (all items)</span><span class="knob"></span></div>
    <div class="toggles" id="txtItems"></div>
    <div class="row" style="margin-top:10px">
      <button id="txtMin">Minimal (clock only)</button>
      <button id="txtFull">Show everything</button>
    </div>
    <div class="hint">T on the clock's keyboard switches all text on/off.</div>
  </section>

  <!-- inputs -->
  <section class="card">
    <h2>Inputs</h2>
    <label class="small">Limitimer port</label>
    <div class="row"><select id="timerPort"></select><select id="timerBaud" style="flex:0 0 110px"></select></div>
    <label class="small">PerfectCue port</label>
    <div class="row"><select id="cuePort"></select><select id="cueBaud" style="flex:0 0 110px"></select></div>
    <div class="row" style="margin-top:12px">
      <button id="refresh">Rescan ports</button>
      <button class="primary" id="applyPorts">Apply ports</button>
    </div>
    <div class="row" style="margin-top:8px">
      <button class="good" id="save">Save all settings</button>
    </div>
    <div class="hint">Changes apply immediately. "Save all settings" makes them the defaults for next start.</div>
  </section>

  <!-- web page itself -->
  <section class="card">
    <h2>This web page</h2>
    <label class="small">Web port</label>
    <div class="row">
      <input type="text" id="webPort" inputmode="numeric" pattern="[0-9]*" style="flex:1" value="8080">
      <button class="primary" id="applyWebPort" style="flex:0 0 auto">Change port</button>
    </div>
    <div class="hint" id="webHint">This page: <b id="webUrl">–</b></div>
    <div class="hint">The clock restarts its web server on the new port and this page moves there.
      "Save all settings" keeps it for next start (config.json: <code>web.port</code>).</div>
  </section>
</div>
<div class="toast" id="toast"></div>

<script>
const $ = s => document.querySelector(s);
const BAUDS = [19200, 9600, 38400, 57600, 115200, 4800, 2400];
const MSG_COLORS = {white:"#ffffff", yellow:"#ffc400", red:"#ff2d2d", green:"#00dc5a", cyan:"#3cc8ff"};
let S = null, msgColor = "white", msgDur = 0, msgFlash = false, msgBig = false, portsLoaded = false;
let skew = 0, live = false, es = null, pollTimer = null, movingTo = 0;

const rgb = a => "rgb(" + a[0] + "," + a[1] + "," + a[2] + ")";
const mix = (a, b, t) => [0,1,2].map(i => Math.round(a[i]*t + b[i]*(1-t)));   // a at t=1
const srvNow = () => Date.now()/1000 + skew;
function toast(t){ const el=$("#toast"); el.textContent=t; el.classList.add("show"); clearTimeout(toast._t); toast._t=setTimeout(()=>el.classList.remove("show"),2200); }
const fmt = s => { if(s==null) return "--:--"; const neg=s<0; s=Math.abs(s); const h=Math.floor(s/3600), m=Math.floor(s%3600/60), x=s%60;
  return (neg?"-":"") + (h? h+":"+String(m).padStart(2,"0") : String(m).padStart(2,"0")) + ":" + String(x).padStart(2,"0"); };

// ---------------------------------------------------------------- transport: push, then polling
async function cmd(body, note){
  try{
    const r = await fetch("api/cmd",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const j = await r.json(); if(!j.ok){ toast(j.error||"Error"); return; }
    if(note) toast(note);
    if(!live) setTimeout(poll,120);          // push normally beats us to it
  }catch(e){ toast("Not connected"); }
}
function setConn(text, ok){ $("#dot").classList.toggle("on", !!ok); $("#conn").textContent = text; }
async function poll(){
  try{ const r=await fetch("api/state",{cache:"no-store"}); if(r.status===401){location.reload();return;}
       const j=await r.json(); render(j); if(!live) setConn("connected (polling) · v"+j.version, true); }
  catch(e){ if(!live) setConn("not connected – is Czechit Clock running?", false); }
}
function startPolling(){ if(pollTimer||movingTo) return; poll(); pollTimer=setInterval(poll,400); }
function stopPolling(){ if(pollTimer){ clearInterval(pollTimer); pollTimer=null; } }
function connect(){
  if(!window.EventSource){ startPolling(); return; }       // very old browser: poll instead
  try{ es = new EventSource("api/events"); }catch(e){ startPolling(); return; }
  es.onopen = () => { live = true; stopPolling(); };
  es.onmessage = ev => {
    live = true; stopPolling();
    try{ const j = JSON.parse(ev.data); render(j); setConn("live · v"+j.version, true); }catch(e){}
  };
  es.onerror = () => {                                     // EventSource retries on its own
    live = false;
    setConn(movingTo ? ("moving to port "+movingTo+"…") : "reconnecting…", false);
    startPolling();
  };
}

// ---------------------------------------------------------------- preview (mirrors Renderer.draw)
const pv = $("#pv");
const el = (cls, parent) => { const d=document.createElement("div"); if(cls) d.className=cls; (parent||pv).appendChild(d); return d; };
const measure = (() => { const c=document.createElement("canvas").getContext("2d");
  const fam = getComputedStyle(pv).fontFamily;
  return (text, size) => { c.font = "700 " + size + "px " + fam; return c.measureText(text).width; }; })();
function put(d, x, y, anchor, size, color, text){     // text positioned like pygame's midleft/center/midright
  d.className = "txt" + (anchor==="center" ? " mid" : anchor==="right" ? " rt" : "");
  d.style.left = x+"px"; d.style.top = y+"px"; d.style.fontSize = size+"px"; d.style.color = color;
  d.textContent = text; d.style.display = "";
}
const inkBox = (() => { const c=document.createElement("canvas").getContext("2d");
  const fam = getComputedStyle(pv).fontFamily;
  return (text, size) => { c.font = "700 " + size + "px " + fam; const m = c.measureText(text);
    const aA = m.actualBoundingBoxAscent || size*0.7, aD = m.actualBoundingBoxDescent || 0;
    const fA = m.fontBoundingBoxAscent || size*0.9, fD = m.fontBoundingBoxDescent || size*0.25;
    // where the printed ink sits inside a line-height:1 box, as a fraction of the font size
    const base = (size - (fA + fD))/2 + fA;
    return {w: m.width, h: aA + aD, k: (base + (aD - aA)/2 - size/2)/size}; }; })();
// The clock reports the exact box its own font drew the number in.  The browser's font has
// different proportions (the clock's is usually condensed), so match the height and squeeze the
// width to the same box: the preview's time then sits exactly where the window's does.
function fitBox(text, boxW, boxH){
  const probe = 100, m = inkBox(text, probe);
  const size = Math.max(6, probe * boxH / Math.max(m.h, 1));
  const sx = Math.min(1.15, Math.max(0.5, boxW / Math.max(m.w * size / probe, 1)));
  return {size, sx, k: m.k};
}

let L = null;                                         // last computed layout (for the animation loop)
function renderPreview(v){
  if(!v) return;
  pv.style.aspectRatio = v.window[0] + " / " + v.window[1];
  pv.style.background = rgb(v.bg);
  const W = pv.clientWidth, H = pv.clientHeight;
  if(!W || !H) return;
  const u = H/1080, pad = Math.round(40*u), C = v.colors, o = v.opts;
  [...pv.children].forEach(c => c.style.display = "none");
  const keep = {};
  const node = (id, cls) => { let d = pv.querySelector("#"+id);
    if(!d){ d = el(cls); d.id = id; } else if(cls!==undefined){ d.className = cls; }
    d.style.display = ""; keep[id]=d; return d; };

  // ---- top bar
  const topItems = v.label.show || v.program.show || v.clock.show;
  const topH = topItems ? Math.round(100*u) : Math.round(24*u);
  const ty = Math.floor(topH/2) + Math.round(10*u);
  if(v.label.show) put(node("pvLabel"), pad, ty, "left", 44*u, rgb(C.label), v.label.text);
  if(v.program.show) put(node("pvProg"), W/2, ty, "center", 44*u, rgb(v.program.on?C.idle:C.dim), v.program.text);
  if(v.clock.show) put(node("pvClock"), W-pad, ty, "right", 52*u, rgb(C.idle), v.clock.text);

  // ---- layout
  const panelH = v.cue.show ? Math.min(Math.round(170*u*o.cue_scale), Math.round(H*0.45)) : 0;
  const secH = v.secondary.show ? Math.round(120*u) : 0;
  let mainTop = topH + Math.round(10*u);
  let mainBot = H - panelH - secH - Math.round(20*u);
  const secTop = mainBot;
  const barH = v.bar.show ? Math.round(44*u) : 0;
  if(v.bar.show) mainBot -= barH + Math.round(26*u);
  let mainLeft = pad, mainRight = W - pad;

  // ---- presenter message
  const now = srvNow();
  const wscale = W / v.window[0];
  if(v.message.show){
    const m = v.message, lit = !m.flash || Math.floor(now*2.5)%2 === 0;
    const box = node("pvMsg", "");
    const h = m.big ? (H - mainTop - pad) : Math.round((mainBot-mainTop)*0.42);
    const bw = Math.max(3, Math.round(8*u)), rad = Math.round(18*u);
    Object.assign(box.style, {left:pad+"px", top:mainTop+"px", width:(W-2*pad)+"px", height:h+"px",
      background:"#0e0e0e", border:bw+"px solid "+(lit?rgb(m.color):"#3c3c3c"), borderRadius:rad+"px",
      display:"flex", flexDirection:"column", alignItems:"center", justifyContent:"center",
      textAlign:"center", color:rgb(m.color), overflow:"hidden",
      visibility:(lit||!m.flash)?"visible":"hidden"});
    // the clock already wrapped the text and chose a size: use its lines, scaled to the preview
    const mb = m.box || {lines:[m.text], ink:40, line_h:48, width:200};
    const probe = 100, im = inkBox(mb.lines[0] || " ", probe);
    const fs = Math.max(5, probe * (mb.ink*wscale) / Math.max(im.h, 1));
    const sx = Math.min(1.15, Math.max(0.5, (mb.width*wscale) / Math.max(measure(mb.lines[0]||" ", fs), 1)));
    box.innerHTML = "";
    mb.lines.forEach(ln => {
      const d = document.createElement("div");
      Object.assign(d.style, {position:"relative", fontSize:fs+"px", lineHeight:(mb.line_h*wscale)+"px",
        whiteSpace:"pre", transform:"scaleX("+sx.toFixed(3)+")"});
      d.textContent = ln; box.appendChild(d);
    });
    if(m.big){ L = {msg: m.flash ? box : null}; return; }   // full-screen message replaces the clock
    mainTop += h + Math.round(18*u);
  }

  // ---- traffic lights
  if(v.lights.show){
    const mainH = mainBot - mainTop;
    const colW = Math.round(Math.min(W*0.16, mainH/3));
    const r = Math.round(colW*0.42), gapY = (mainH - 6*r)/4;
    const left = o.lights_pos === "left";
    const cx = left ? (pad + colW/2) : (W - pad - colW/2);
    if(left) mainLeft = pad + colW + Math.round(50*u); else mainRight = W - pad - colW - Math.round(50*u);
    const hous = node("pvLights", "");
    Object.assign(hous.style, {left:(cx-colW/2)+"px", top:mainTop+"px", width:colW+"px", height:mainH+"px",
      borderRadius:Math.round(colW*0.25)+"px", background:o.panel_bg?rgb(C.panel):"transparent"});
    ["red","yellow","green"].forEach((name,i) => {
      const cy = mainTop + gapY*(i+1) + r*(2*i+1), on = v.lights[name];
      const lamp = node("pvLamp"+i, "lamp");
      const col = on ? C[name] : (C.lamp_off||[38,38,38]);
      Object.assign(lamp.style, {left:(cx-r)+"px", top:(cy-r)+"px", width:2*r+"px", height:2*r+"px",
        background:rgb(col),
        border: on ? "none" : Math.max(2,Math.round(3*u))+"px solid "+rgb(col.map(x=>Math.min(255,x+25))),
        // the window draws a flat halo 12 % wider than the lamp at alpha 60, black backgrounds only
        boxShadow: (on && o.lamp_glow && v.bg[0]===0 && v.bg[1]===0 && v.bg[2]===0)
                   ? "0 0 "+(r*0.08)+"px "+(r*0.1)+"px rgba("+C[name].join(",")+",0.235)" : "none"});
    });
  }

  // ---- main time
  const main = node("pvMain", "");
  const scale = wscale;
  const box = v.main.box;                            // [w, h] in window pixels, from the clock itself
  const f = fitBox(v.main.text, box[0]*scale, box[1]*scale);
  // the clock draws the digits (box[2]) off the middle of its own text surface: land ours there too
  const cy = (mainTop+mainBot)/2 + (box[2]||0)*scale - f.k*f.size;
  Object.assign(main.style, {left:((mainLeft+mainRight)/2)+"px", top:cy+"px",
    fontSize:f.size+"px", lineHeight:"1", color:rgb(v.main.color),
    transform:"translate(-50%,-50%) scaleX("+f.sx.toFixed(3)+")"});
  main.textContent = v.main.text;

  if(v.note){
    const n = node("pvNote");
    put(n, (mainLeft+mainRight)/2, mainTop + v.note.size*u/2, "center", v.note.size*u, rgb(v.note.color), v.note.text);
  }

  // ---- progress bar
  if(v.bar.show){
    const bar = node("pvBar", "");
    const top = secTop - barH - Math.round(8*u);
    const rad = barH/2, track = C.lamp_off || [38,38,38];
    Object.assign(bar.style, {left:pad+"px", top:top+"px", width:(W-2*pad)+"px", height:barH+"px",
      borderRadius:rad+"px", background:rgb(track), overflow:"visible"});
    bar.innerHTML = "";
    const bw = W - 2*pad, span = v.bar.span || 0;
    const toX = sec => bw * Math.max(0, Math.min(sec, span)) / (span||1);
    if(span > 0){
      const clipHost = document.createElement("div");
      Object.assign(clipHost.style, {position:"absolute", inset:"0", borderRadius:rad+"px", overflow:"hidden"});
      bar.appendChild(clipHost);
      const elapsed = v.bar.elapsed == null ? 0 : v.bar.elapsed;
      v.bar.zones.forEach(z => {
        if(z.b <= z.a) return;
        const xa = toX(z.a), xb = toX(z.b);
        const tint = mix(z.color, track, 0.28);
        const zd = document.createElement("div");
        Object.assign(zd.style, {position:"absolute", top:0, bottom:0, left:xa+"px", width:(xb-xa)+"px", background:rgb(tint)});
        clipHost.appendChild(zd);
        const fillTo = Math.min(Math.max(toX(elapsed), xa), xb);
        if(fillTo > xa){
          const fd = document.createElement("div");
          const col = v.bar.live ? z.color : z.color.map(x=>Math.round(x*0.55));
          Object.assign(fd.style, {position:"absolute", top:0, bottom:0, left:xa+"px", width:(fillTo-xa)+"px", background:rgb(col)});
          clipHost.appendChild(fd);
        }
      });
      [v.bar.total - v.bar.sumup, v.bar.total].forEach(sec => {
        if(sec > 0 && sec < span && !(sec === v.bar.total - v.bar.sumup && v.bar.sumup === 0)){
          const d = document.createElement("div");
          Object.assign(d.style, {position:"absolute", top:"1px", bottom:"1px", left:(toX(sec)-Math.max(1,Math.round(2*u)))+"px",
            width:Math.max(2,Math.round(4*u))+"px", background:rgb(v.bg)});
          clipHost.appendChild(d);
        }
      });
      if(v.bar.elapsed > 0){
        const mw = Math.max(3, Math.round(6*u)), d = document.createElement("div");
        d.className = "pvMarker";
        Object.assign(d.style, {position:"absolute", left:(toX(v.bar.elapsed)-mw/2)+"px", top:(-Math.round(6*u))+"px",
          width:mw+"px", height:(barH + Math.round(12*u))+"px", background:"#fff", borderRadius:(mw/2)+"px"});
        bar.appendChild(d);
      }
    }
  }

  // ---- secondary row
  if(v.secondary.show){
    const y = secTop + secH/2;
    if(v.secondary.kind === "over"){
      const box = node("pvOver", "");
      const bwid = Math.round(W*0.42), bhei = secH - Math.round(14*u);
      Object.assign(box.style, {left:((W-bwid)/2)+"px", top:(y-bhei/2)+"px", width:bwid+"px", height:bhei+"px",
        background:rgb(C.red), borderRadius:Math.round(16*u)+"px"});
      const lab = node("pvOverLab"); put(lab, (W-bwid)/2 + Math.round(28*u), y, "left", 42*u, "#fff", "OVER");
      const val = node("pvOverVal"); put(val, (W+bwid)/2 - Math.round(28*u), y, "right", 84*u, "#fff", v.secondary.over);
    } else if(v.secondary.kind === "times"){
      v.secondary.items.forEach((it, i) => {
        const cx = W*(i+1)/(v.secondary.items.length+1);
        put(node("pvSecL"+i), cx - Math.round(12*u), y, "right", 34*u, rgb(C.label), it[0]);
        put(node("pvSecV"+i), cx + Math.round(12*u), y, "left", 58*u, rgb(v.secondary.live?C.idle:C.dim), it[1]);
      });
    }
  }

  // ---- cue panel
  L = null;
  if(v.cue.show){
    const top = H - panelH, gap = Math.round(20*u), bh = panelH - Math.round(30*u), span = W - 2*pad;
    let widths;
    if(o.show_blank){ const unit = (span - 2*gap)/5;
      widths = [["back", Math.round(unit*2)], ["blank", Math.round(unit)], ["next", Math.round(unit*2)]]; }
    else { const half = Math.round((span - gap)/2); widths = [["back", half], ["next", half]]; }
    let su = panelH/170;
    const need = measure("NEXT", 60*su) + 54*su;
    if(need > widths[0][1]*0.85) su *= widths[0][1]*0.85/need;
    let x = pad; const tiles = [];
    widths.forEach(([kind, w]) => {
      const t = node("pvCue_"+kind, "cueTile");
      Object.assign(t.style, {left:x+"px", top:top+"px", width:w+"px", height:bh+"px",
        borderRadius:Math.round(18*su)+"px"});
      t.innerHTML = "";
      x += w + gap;
      if(kind === "blank"){
        Object.assign(t.style, {background:v.cue.blank?rgb(C.yellow):(o.panel_bg?rgb(C.panel):"transparent"),
          border:o.panel_bg?"none":Math.max(2,Math.round(3*su))+"px solid "+rgb(C.dim)});
        let bfs = 60*su; const tw = measure("BLANK", bfs);
        if(tw > w*0.85) bfs *= w*0.85/tw;
        const lab = document.createElement("div");
        lab.className = "cueLabel";
        lab.style.fontSize = bfs+"px"; lab.style.color = v.cue.blank ? "#000" : rgb(C.dim);
        lab.textContent = "BLANK"; t.appendChild(lab);
      } else {
        Object.assign(t.style, {background:o.panel_bg?rgb(C.panel):"transparent",
          border:o.panel_bg?"none":Math.max(2,Math.round(3*su))+"px solid "+rgb(C.dim)});
        const fill = document.createElement("div"); fill.className = "cueFill";
        fill.style[kind==="next"?"left":"right"] = "0px"; fill.style.width = "0px";
        t.appendChild(fill);
        const chevs = [0,1,2].map(() => { const ch = document.createElement("div"); ch.className="chev";
          if(kind==="back") ch.style.transform = "scaleX(-1)"; ch.style.opacity = 0; t.appendChild(ch); return ch; });
        const punch = document.createElement("div"); punch.className="punch"; punch.style.opacity = 0; t.appendChild(punch);
        const lab = document.createElement("div"); lab.className = "cueLabel";
        lab.style.fontSize = (60*su)+"px"; lab.style.gap = Math.round(20*su)+"px";
        const tri = Math.round(34*su);
        const arrow = document.createElement("span"); arrow.className = "tri";
        arrow.style.borderWidth = tri+"px"; arrow.style.borderColor = "transparent";
        if(kind === "next"){ lab.append(document.createTextNode("NEXT"), arrow); }
        else { lab.append(arrow, document.createTextNode("BACK")); }
        t.appendChild(lab);
        tiles.push({kind, el:t, fill, chevs, punch, lab, arrow, tri, w, h:bh});
      }
    });
    if(v.cue.note) put(node("pvCueNote"), W/2, top + bh + Math.round(2*u) + 13*u, "center", 26*u, rgb(C.dim), v.cue.note);
    L = {tiles, C, flash:o.flash, anim:o.cue_anim, next_at:v.cue.next_at, back_at:v.cue.back_at};
  }

  // ---- beep flash border
  const beep = node("pvBeep", "");
  Object.assign(beep.style, {left:0, top:0, width:W+"px", height:H+"px",
    borderWidth:Math.max(4,Math.round(18*u))+"px", opacity:0});
  keep.pvBeep = beep;
  L = L || {};
  L.beep = beep; L.beep_at = v.beep_at; L.marker = pv.querySelector(".pvMarker");
  L.over = v.secondary.kind === "over" && v.secondary.blink ? pv.querySelector("#pvOver") : null;
  L.msg = v.message.show && v.message.flash ? pv.querySelector("#pvMsg") : null;
  L.bar = v.bar;
}

// one frame loop for everything that moves between pushes (cue wipe, flashes, blinks)
function animate(){
  requestAnimationFrame(animate);
  if(!L) return;
  const now = srvNow();
  if(L.tiles) for(const t of L.tiles){
    const at = t.kind === "next" ? L.next_at : L.back_at;
    const age = (at && now - at < L.flash) ? (now - at) : null;
    const C = L.C, hue = t.kind === "next" ? C.green : C.red, idle = C.panel;
    let litAmount = 0;
    if(age === null || age < 0){
      t.fill.style.width = "0px"; t.punch.style.opacity = 0; t.chevs.forEach(c => c.style.opacity = 0);
    } else {
      const WIPE = 0.28, PUNCH = 0.10, FADE = 0.35;
      const p = L.anim ? Math.min(1, age/WIPE) : 1;
      const ease = 1 - Math.pow(1-p, 3);
      const fade = age < L.flash - FADE ? 1 : Math.max(0, (L.flash - age)/FADE);
      t.fill.style.background = rgb(mix(hue, idle, fade));
      t.fill.style.width = (t.w*ease) + "px";
      t.punch.style.opacity = age < PUNCH ? (210*(1-age/PUNCH))/255 : 0;
      if(L.anim && age < 0.75){
        const q = age/0.75, ch = t.h*0.28, alpha = 150*(1-q)/255;
        const col = rgb(mix([255,255,255], idle, Math.max(0, Math.min(1, alpha))));
        t.chevs.forEach((c, n) => {
          const off = (q*1.25 - n*0.16) * t.w;
          const x = t.kind === "next" ? off : (t.w - off);
          Object.assign(c.style, {left:(x - ch/2)+"px", top:(t.h/2 - ch)+"px",
            width:(1.5*ch)+"px", height:(2*ch)+"px", opacity:alpha > 0 ? 1 : 0, background:col});
        });
      } else t.chevs.forEach(c => c.style.opacity = 0);
      litAmount = ease * fade;
    }
    const fg = litAmount > 0.5 ? "#000" : rgb(L.C.dim);
    t.lab.style.color = fg;
    t.arrow.style.borderColor = "transparent";
    if(t.kind === "next") t.arrow.style.borderLeftColor = fg; else t.arrow.style.borderRightColor = fg;
    t.arrow.style[t.kind === "next" ? "borderRightWidth" : "borderLeftWidth"] = t.tri+"px";
    t.arrow.style[t.kind === "next" ? "borderLeftWidth" : "borderRightWidth"] = t.tri+"px";
  }
  if(L.beep){
    const b = L.beep_at;
    L.beep.style.opacity = (b && now - b < 0.8 && Math.floor((now-b)*6)%2 === 0) ? 1 : 0;
  }
  if(L.msg) L.msg.style.visibility = Math.floor(now*2.5)%2 === 0 ? "visible" : "hidden";
  if(L.over) L.over.style.boxShadow = Math.floor(now*2)%2 ? "inset 0 0 0 "+Math.max(3,3)+"px #000" : "none";
  if(L.marker && L.bar){
    const over = L.bar.overtime != null && L.bar.overtime > 0;
    const atEnd = over && L.bar.elapsed >= L.bar.span;
    L.marker.style.opacity = (atEnd && Math.floor(now*2)%2) ? 0 : 1;
  }
}
requestAnimationFrame(animate);
let rsz; addEventListener("resize", () => { clearTimeout(rsz); rsz = setTimeout(() => S && renderPreview(S.view), 80); });

// ---------------------------------------------------------------- static widgets
for (const [name,hex] of Object.entries(MSG_COLORS)){
  const d=document.createElement("div"); d.className="sw"+(name==="white"?" sel":""); d.style.background=hex; d.title=name;
  d.onclick=()=>{ msgColor=name; document.querySelectorAll("#msgColors .sw").forEach(x=>x.classList.remove("sel")); d.classList.add("sel"); };
  $("#msgColors").appendChild(d);
}
document.querySelectorAll("#msgDur button").forEach(b=>b.onclick=()=>{ msgDur=+b.dataset.v;
  document.querySelectorAll("#msgDur button").forEach(x=>x.classList.remove("sel")); b.classList.add("sel"); });
$("#msgFlash").onclick=()=>{ msgFlash=!msgFlash; $("#msgFlash").classList.toggle("on",msgFlash); };
$("#msgBig").onclick=()=>{ msgBig=!msgBig; $("#msgBig").classList.toggle("on",msgBig); };
$("#msgSend").onclick=()=>{ const t=$("#msgText").value.trim(); if(!t){toast("Type a message first");return;}
  cmd({cmd:"message",text:t,color:msgColor,flash:msgFlash,seconds:msgDur,big:msgBig},"Message sent"); };
$("#msgClear").onclick=()=>cmd({cmd:"clear_message"},"Message cleared");
document.querySelectorAll(".tg[data-key]").forEach(elm=>elm.onclick=()=>{
  const k=elm.dataset.key, v=!elm.classList.contains("on"); elm.classList.toggle("on",v); cmd({cmd:"set",key:k,value:v}); });
document.querySelectorAll("#primary button").forEach(b=>b.onclick=()=>cmd({cmd:"set",key:"primary",value:b.dataset.v}));
$("#display").onchange=e=>cmd({cmd:"set",key:"display",value:+e.target.value});
for (const sel of ["#timerBaud","#cueBaud"]) BAUDS.forEach(b=>{ const o=document.createElement("option"); o.value=b; o.textContent=b; $(sel).appendChild(o); });
$("#refresh").onclick=()=>loadPorts(true);
$("#applyPorts").onclick=()=>cmd({cmd:"ports",timer_port:$("#timerPort").value,timer_baud:+$("#timerBaud").value,
  cue_port:$("#cuePort").value,cue_baud:+$("#cueBaud").value},"Ports applied");
$("#save").onclick=()=>cmd({cmd:"save"},"Settings saved");
$("#txtAll").onclick=()=>{ const v=!$("#txtAll").classList.contains("on"); $("#txtAll").classList.toggle("on",v); cmd({cmd:"set",key:"show_text",value:v}); };
const setMany = async (pairs, note) => { for (const [k,v] of pairs) await cmd({cmd:"set",key:k,value:v}); toast(note); };
$("#txtMin").onclick=()=>{ if(!S) return; setMany([["show_text",true], ...S.settings.text_items.map(([k])=>["text."+k,false])], "Minimal: clock only"); };
$("#txtFull").onclick=()=>{ if(!S) return; setMany([["show_text",true], ...S.settings.text_items.map(([k])=>["text."+k,true])], "All text shown"); };
$("#applyWebPort").onclick=()=>{
  const n = parseInt($("#webPort").value, 10);
  if(!(n >= 1 && n <= 65535)){ toast("Web port must be 1 - 65535"); return; }
  if(S && n === S.settings.web_port){ toast("Already on port "+n); return; }
  movingTo = n;
  cmd({cmd:"set",key:"web_port",value:n});
  toast("Moving this page to port " + n + " …");
  setTimeout(()=>{ location.href = location.protocol+"//"+location.hostname+":"+n+location.pathname; }, 1400);
};
$("#webPort").addEventListener("keydown", e => { if(e.key === "Enter") $("#applyWebPort").click(); });

async function loadPorts(note){
  try{
    const j = await (await fetch("api/ports")).json();
    for (const [sel,cur] of [["#timerPort",S&&S.settings.timer_port],["#cuePort",S&&S.settings.cue_port]]){
      const e2=$(sel); e2.innerHTML="";
      const add=(v,t)=>{const o=document.createElement("option");o.value=v;o.textContent=t;e2.appendChild(o);};
      add("","OFF");
      j.ports.forEach(([d,desc])=>add(d, desc? d+"  –  "+desc : d));
      if(cur && !j.ports.some(p=>p[0]===cur)) add(cur, cur+"  (not connected)");
      e2.value = cur||"";
    }
    portsLoaded = true; if(note) toast(j.ports.length+" port(s) found");
  }catch(e){}
}

// ---------------------------------------------------------------- state -> page
function render(s){
  S = s;
  skew = s.now - Date.now()/1000;
  const t=s.timer, st=s.settings;
  renderPreview(s.view);
  renderControl(t);
  renderCue(s);
  // text toggles
  const ti=$("#txtItems");
  if (!ti.childElementCount) st.text_items.forEach(([k,label])=>{ const d=document.createElement("div"); d.className="tg"; d.dataset.tk=k;
      d.innerHTML=`<span>${label}</span><span class="knob"></span>`;
      d.onclick=()=>{ const v=!d.classList.contains("on"); d.classList.toggle("on",v); cmd({cmd:"set",key:"text."+k,value:v}); };
      ti.appendChild(d); });
  $("#txtAll").classList.toggle("on", !!st.show_text);
  [...ti.children].forEach(d=>{ d.classList.toggle("on", !!st.text[d.dataset.tk]); d.style.opacity = st.show_text ? 1 : .45; });
  // status line under the preview
  $("#stTimer").textContent = t.port_status || "off";
  $("#stCue").textContent = st.perfectcue ? (s.cue.port_status||"USB keys") : "off";
  $("#stWin").textContent = s.view.window[0] + " × " + s.view.window[1] +
     (st.fullscreen ? "  fullscreen" : "  window") + "  · display " + st.display;
  const d = t.dip;
  $("#stDip").textContent = !d ? "not reported (RJ45 direct only)"
    : (d.count_down ? "count down" : "count up")
      + " · " + (d.continue_after_zero ? "continue past zero" : "stop at zero")
      + " · " + (d.beep_loud ? "loud" : "quiet")
      + "  [" + d.raw + (t.dip_direct ? "" : ", no heartbeat: may be a display's own bytes")
      + (t.follow_dip ? (t.dip_direct ? ", followed" : ", not followed") : "") + "]";
  $("#stFeed").textContent = "TOTAL " + fmt(t.total_s) + "   ·   SUM-UP " + fmt(t.sumup_s) +
     "   ·   ELAPSED " + fmt(t.elapsed) + (t.overtime!=null ? "   ·   OVER " + fmt(t.overtime) : "");
  const m=s.message;
  $("#msgNow").textContent = m.text ? ("On screen: “"+m.text+"”" + (m.remaining? "  ·  "+m.remaining+" s left":"")) : "No message on screen";
  // controls (don't fight the user while they interact)
  for (const k of ["lights","bar","stop","perfectcue","blank_btn","idle_clock","fullscreen"]){
    const e2=document.querySelector(`.tg[data-key="${k}"]`); if(e2) e2.classList.toggle("on", !!st[k]); }
  const cs=$("#cueScale");
  if (document.activeElement!==cs){ cs.value=Math.round(st.cue_scale*100); $("#cueScaleVal").textContent=cs.value+" %"; }
  document.querySelectorAll("#primary button").forEach(b=>b.classList.toggle("sel", b.dataset.v===st.primary));
  const bgc=$("#bgColors");
  if (bgc.childElementCount!==st.bg_presets.length){ bgc.innerHTML="";
    st.bg_presets.forEach(p=>{ const d=document.createElement("div"); d.className="sw"; d.style.background=`rgb(${p})`;
      d.style.borderColor="#555"; d.onclick=()=>cmd({cmd:"set",key:"background",value:p}); bgc.appendChild(d); }); }
  [...bgc.children].forEach((d,i)=>d.classList.toggle("sel", String(st.bg_presets[i])===String(st.background)));
  const ds=$("#display");
  if (ds.childElementCount!==st.displays.length){ ds.innerHTML="";
    st.displays.forEach((wh,i)=>{ const o=document.createElement("option"); o.value=i; o.textContent=`Display ${i}  (${wh[0]}×${wh[1]})`+(i===0?"  – main":""); ds.appendChild(o); }); }
  if (document.activeElement!==ds) ds.value=st.display;
  if (!portsLoaded) loadPorts(false);
  if (document.activeElement!==$("#timerBaud")) $("#timerBaud").value=st.timer_baud;
  if (document.activeElement!==$("#cueBaud")) $("#cueBaud").value=st.cue_baud;
  if (document.activeElement!==$("#webPort")) $("#webPort").value=st.web_port;
  $("#webUrl").textContent = st.web_url || (location.origin + "/");
  const pr=$("#presets");
  if (!pr.childElementCount) s.presets.forEach(p=>{ const b=document.createElement("button"); b.className="chip"; b.textContent=p;
    b.onclick=()=>{ $("#msgText").value=p; }; pr.appendChild(b); });
}

// ---------------------------------------------------------------- Limitimer control
const LT_HINT = {
  listen: "The clock only reads the Limitimer. Pick Secondary or Primary to control it from here.",
  secondary: "Presses go to the Primary PRO on the line, like a second Limitimer set to Secondary (DIP 1 OFF). "
           + "Each press is checked in the next status frames and sent again only if it didn't take.",
  primary: "This PC is the timer: it sends the frames that the displays and any Secondary PRO follow. "
         + "No PRO on the line may be set as Primary (DIP 1 ON)."
};
document.querySelectorAll("#ltPad button").forEach(b => b.onclick = () => {
  if (b.dataset.b === "clear" && !confirm("Clear the selected program? Total, sum-up and elapsed go to 0:00.")) return;
  cmd({cmd:"timer_button", button:b.dataset.b});
});
$("#ltSetTime").onclick = () => {
  const v = $("#ltTime").value.trim(); if (!v) { $("#ltTime").focus(); return; }
  cmd({cmd:"timer_set", value:v});
  $("#ltTime").select();
};
$("#ltTime").addEventListener("keydown", e => { if (e.key === "Enter") $("#ltSetTime").click(); });
// ---- PerfectCue control
function cuePress(name){
  if ($("#cuePad").classList.contains("off")) return;
  cmd({cmd:"cue_button", button:name});
  const b = document.querySelector(`#cuePad [data-c="${name}"]`);
  if (b){ b.classList.add("flash"); setTimeout(()=>b.classList.remove("flash"), 250); }
}
document.querySelectorAll("#cuePad button").forEach(b => b.onclick = () => cuePress(b.dataset.c));
document.addEventListener("keydown", e => {
  const tag = (document.activeElement && document.activeElement.tagName) || "";
  if (/INPUT|TEXTAREA|SELECT/.test(tag) || e.ctrlKey || e.altKey || e.metaKey) return;
  const k = {ArrowRight:"next", ArrowLeft:"back", b:"blank", B:"blank"}[e.key];
  if (k){ e.preventDefault(); cuePress(k); }
});
function renderCue(s){
  const q = s.cue || {}, on = !!s.settings.perfectcue && !!q.can_send;
  $("#cuePad").classList.toggle("off", !on);
  $("#cueBlank").classList.toggle("on", !!q.blank);
  $("#cueBlank").textContent = q.blank ? "BLANK ●" : "BLANK";
  let line = "";
  if (!s.settings.perfectcue) line = "PerfectCue is off: turn it on under Display.";
  else if (!q.can_send) line = "Sending needs the PerfectCue's RJ45 on a serial port at 19200 (now: " + (q.port_status || "off") + ").";
  else if (q.last && q.last_age != null && q.last_age < 30) line = "Last: " + q.last.replace(/^cue /, "");
  const el = $("#cueLast"); el.textContent = line;
  el.className = "hint " + (q.last_ok === false && q.last_age < 30 ? "ltbad" : "");
}
function renderControl(t){
  const c = t.control; if (!c) return;
  const seg = $("#ltRole");
  if (!seg.childElementCount) c.roles.forEach(([v,label]) => {
    const b = document.createElement("button"); b.dataset.v = v; b.textContent = label.split(" (")[0];
    b.title = label;
    b.onclick = () => {
      if (v === c.role && v === S.timer.control.role) return;
      if (v === "primary" && !confirm("Make this PC the Primary?\n\nIt will SEND on the Limitimer line. Any PRO-2000 on the same line must be set as Secondary (DIP 1 OFF), or the two will talk over each other."))
        return;
      cmd({cmd:"set", key:"timer_role", value:v});
    };
    seg.appendChild(b);
  });
  [...seg.children].forEach(b => b.classList.toggle("sel", b.dataset.v === c.role));
  $("#ltRoleHint").textContent = LT_HINT[c.role] || "";
  $("#ltPad").classList.toggle("off", c.role === "listen");
  document.querySelectorAll("#ltPad .lt4:first-child button").forEach((b,i) => b.classList.toggle("sel", t.program === i+1));
  const st = $("#ltStart");
  st.textContent = t.running ? "Stop" : "Start";
  st.className = t.running ? "danger" : "good";
  let line = "";
  if (c.foreign) line = "⚠ Status frames that aren't this PC's are on the line: another PRO is set as Primary.";
  else if (c.last && c.age != null && c.age < 30) line = (c.last.startsWith("Set time") ? "" : "Last press: ") + c.last;
  if (c.secondary_seen != null && c.secondary_seen < 600)
    line += (line ? "   ·   " : "") + "Secondary PRO heard " + Math.round(c.secondary_seen) + " s ago";
  const el = $("#ltLast"); el.textContent = line;
  el.className = "hint " + (c.foreign || c.ok === false ? "ltbad" : (c.ok ? "ltok" : ""));
}

$("#cueScale").addEventListener("input", e=>{ $("#cueScaleVal").textContent=e.target.value+" %";
  cmd({cmd:"set",key:"cue_scale",value:e.target.value/100}); });
poll();            // first paint right away, then the live stream takes over
connect();
</script>
</body>
</html>
"""
