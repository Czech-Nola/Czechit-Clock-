"""Web control page served by Czechit Clock (single self-contained HTML page, no internet needed)."""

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
  /* preview */
  .preview{background:#000;border-radius:10px;padding:12px 14px;position:relative;overflow:hidden}
  .pv-top{display:flex;justify-content:space-between;color:#9aa3b0;font-size:12px;font-weight:600;letter-spacing:.06em}
  .pv-main{display:flex;align-items:center;gap:14px;margin:6px 0}
  .pv-time{flex:1;font-variant-numeric:tabular-nums;font-weight:800;font-size:clamp(46px,13vw,92px);line-height:1;text-align:center;color:#ebebeb;white-space:nowrap}
  .pv-time.long{font-size:clamp(30px,8.5vw,58px)}
  .lamps{display:flex;flex-direction:column;gap:6px;background:#161616;padding:7px;border-radius:12px}
  .lamp{width:22px;height:22px;border-radius:50%;background:#2a2a2a}
  .lamp.r.on{background:var(--red);box-shadow:0 0 10px var(--red)}
  .lamp.y.on{background:var(--yellow);box-shadow:0 0 10px var(--yellow)}
  .lamp.g.on{background:var(--green);box-shadow:0 0 10px var(--green)}
  .bar{height:10px;border-radius:6px;background:#262626;overflow:hidden;position:relative;margin-top:4px}
  .bar i{position:absolute;top:0;bottom:0;left:0;width:0}
  .pv-sub{display:flex;justify-content:space-between;font-size:12px;color:#9aa3b0;margin-top:8px;font-variant-numeric:tabular-nums}
  .pv-sub b{color:#e5e5e5;font-weight:700}
  .pv-msg{display:none;margin:6px 0 2px;padding:8px 10px;border:2px solid #444;border-radius:8px;font-weight:700;text-align:center;font-size:18px;white-space:pre-wrap}
  .pv-msg.show{display:block}
  .cues{display:flex;gap:6px;margin-top:8px}
  .cues span{flex:2;text-align:center;padding:6px 0;border-radius:8px;background:#1e1e1e;color:#5c5c5c;font-weight:800;font-size:12px}
  .cues .blank{flex:1}
  .cues .blank.on{background:var(--yellow);color:#000}
  .cues .next.go{animation:wipeR 1.4s ease-out forwards;background:linear-gradient(var(--green),var(--green)) no-repeat left/0% 100%,#1e1e1e;color:#000}
  .cues .back.go{animation:wipeL 1.4s ease-out forwards;background:linear-gradient(var(--red),var(--red)) no-repeat right/0% 100%,#1e1e1e;color:#000}
  @keyframes wipeR{0%{background-size:0% 100%;filter:brightness(2)}20%{background-size:100% 100%;filter:none}80%{background-size:100% 100%;opacity:1}100%{background-size:100% 100%;opacity:.25}}
  @keyframes wipeL{0%{background-size:0% 100%;filter:brightness(2)}20%{background-size:100% 100%;filter:none}80%{background-size:100% 100%;opacity:1}100%{background-size:100% 100%;opacity:.25}}
  .status{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--mute);margin-top:10px}
  .status b{color:var(--text);font-weight:600}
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
  .toast{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);background:#232833;border:1px solid var(--line);
    padding:10px 16px;border-radius:10px;font-size:14px;opacity:0;transition:.2s;pointer-events:none}
  .toast.show{opacity:1}
</style>
</head>
<body>
<div class="wrap">
  <header class="span2">
    <h1>Czechit Clock</h1>
    <div class="conn"><span class="dot" id="dot"></span><span id="conn">connecting…</span></div>
  </header>

  <!-- live preview -->
  <section class="card">
    <h2>Live</h2>
    <div class="preview">
      <div class="pv-top"><span id="pvLabel">TIME REMAINING</span><span id="pvProg"></span><span id="pvClock"></span></div>
      <div class="pv-msg" id="pvMsg"></div>
      <div class="pv-main">
        <div class="pv-time" id="pvTime">--:--</div>
        <div class="lamps" id="lamps"><div class="lamp r"></div><div class="lamp y"></div><div class="lamp g"></div></div>
      </div>
      <div class="bar" id="bar"></div>
      <div class="pv-sub"><span id="pvTotalW">TOTAL <b id="pvTotal">--:--</b></span><span id="pvSumW">SUM-UP <b id="pvSum">--:--</b></span><span id="pvElW">ELAPSED <b id="pvEl">--:--</b></span></div>
      <div class="cues" id="cues"><span class="back">BACK</span><span class="blank">BLANK</span><span class="next">NEXT</span></div>
    </div>
    <div class="status">
      <span>Timer: <b id="stTimer">–</b></span>
      <span>PerfectCue: <b id="stCue">–</b></span>
    </div>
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
</div>
<div class="toast" id="toast"></div>

<script>
const $ = s => document.querySelector(s);
const BAUDS = [19200, 9600, 38400, 57600, 115200, 4800, 2400];
const MSG_COLORS = {white:"#ffffff", yellow:"#ffc400", red:"#ff2d2d", green:"#00dc5a", cyan:"#3cc8ff"};
let S = null, msgColor = "white", msgDur = 0, msgFlash = false, msgBig = false, portsLoaded = false;
let lastNext = null, lastBack = null;
function replay(el){ el.classList.remove("go"); void el.offsetWidth; el.classList.add("go"); }

function toast(t){ const el=$("#toast"); el.textContent=t; el.classList.add("show"); clearTimeout(toast._t); toast._t=setTimeout(()=>el.classList.remove("show"),1600); }
async function cmd(body, note){
  try{
    const r = await fetch("api/cmd",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const j = await r.json(); if(!j.ok){ toast(j.error||"Error"); return; }
    if(note) toast(note);
    setTimeout(poll,120);
  }catch(e){ toast("Not connected"); }
}
const fmt = s => { if(s==null) return "--:--"; const neg=s<0; s=Math.abs(s); const h=Math.floor(s/3600), m=Math.floor(s%3600/60), x=s%60;
  return (neg?"-":"") + (h? h+":"+String(m).padStart(2,"0") : String(m).padStart(2,"0")) + ":" + String(x).padStart(2,"0"); };

// ---- static widgets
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
document.querySelectorAll(".tg[data-key]").forEach(el=>el.onclick=()=>{
  const k=el.dataset.key, v=!el.classList.contains("on"); el.classList.toggle("on",v); cmd({cmd:"set",key:k,value:v}); });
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

async function loadPorts(note){
  try{
    const j = await (await fetch("api/ports")).json();
    for (const [sel,cur] of [["#timerPort",S&&S.settings.timer_port],["#cuePort",S&&S.settings.cue_port]]){
      const el=$(sel); el.innerHTML="";
      const add=(v,t)=>{const o=document.createElement("option");o.value=v;o.textContent=t;el.appendChild(o);};
      add("","OFF");
      j.ports.forEach(([d,desc])=>add(d, desc? d+"  –  "+desc : d));
      if(cur && !j.ports.some(p=>p[0]===cur)) add(cur, cur+"  (not connected)");
      el.value = cur||"";
    }
    portsLoaded = true; if(note) toast(j.ports.length+" port(s) found");
  }catch(e){}
}

function render(s){
  S = s;
  const t=s.timer, st=s.settings;
  $("#dot").classList.add("on"); $("#conn").textContent = "connected · v"+s.version;
  // text toggles
  const ti=$("#txtItems");
  if (!ti.childElementCount) st.text_items.forEach(([k,label])=>{ const d=document.createElement("div"); d.className="tg"; d.dataset.tk=k;
      d.innerHTML=`<span>${label}</span><span class="knob"></span>`;
      d.onclick=()=>{ const v=!d.classList.contains("on"); d.classList.toggle("on",v); cmd({cmd:"set",key:"text."+k,value:v}); };
      ti.appendChild(d); });
  $("#txtAll").classList.toggle("on", !!st.show_text);
  [...ti.children].forEach(d=>{ d.classList.toggle("on", !!st.text[d.dataset.tk]); d.style.opacity = st.show_text ? 1 : .45; });
  const show = k => st.show_text && st.text[k];
  // preview
  const idle = s.view.idle_clock;
  $("#pvLabel").textContent = s.view.label;
  $("#pvProg").textContent = t.program ? (t.program===4?"SESSION":"PROGRAM "+t.program) : "";
  $("#pvClock").textContent = s.view.time_of_day;
  const tm=$("#pvTime"); tm.textContent = s.view.value; tm.classList.toggle("long", s.view.value.length > 6);
  tm.style.color = s.view.color;
  const L=document.querySelectorAll(".lamp");
  L[0].classList.toggle("on", !!(t.ok && t.leds.red)); L[1].classList.toggle("on", !!(t.ok && t.leds.yellow)); L[2].classList.toggle("on", !!(t.ok && t.leds.green));
  $("#lamps").style.display = st.lights ? "" : "none";
  const bar=$("#bar"); bar.style.display = (st.bar && !idle && st.primary!=="clock") ? "" : "none";
  if (t.total){ const span=t.total*1.15, g=(t.total-t.sumup)/span*100, y=t.sumup/span*100, el=Math.min((t.elapsed||0)/span*100,100);
    bar.innerHTML = `<i style="width:${g}%;background:#16371f"></i><i style="left:${g}%;width:${y}%;background:#3d3412"></i>`+
      `<i style="left:${g+y}%;right:0;background:#3a1717"></i>`+
      `<i style="width:${Math.min(el,g)}%;background:var(--green)"></i>`+
      (el>g?`<i style="left:${g}%;width:${Math.min(el-g,y)}%;background:var(--yellow)"></i>`:"")+
      (el>g+y?`<i style="left:${g+y}%;width:${el-g-y}%;background:var(--red)"></i>`:"");
  } else bar.innerHTML="";
  $("#pvTotal").textContent=fmt(t.total_s); $("#pvSum").textContent=fmt(t.sumup_s); $("#pvEl").textContent=fmt(t.elapsed);
  $("#pvLabel").style.visibility = show("label") ? "" : "hidden";
  $("#pvProg").style.visibility = show("program") ? "" : "hidden";
  $("#pvClock").style.visibility = (show("clock") && s.view.label!=="TIME OF DAY") ? "" : "hidden";
  $("#pvTotalW").style.visibility = show("total") ? "" : "hidden";
  $("#pvSumW").style.visibility = show("sumup") ? "" : "hidden";
  $("#pvElW").style.visibility = show("elapsed") ? "" : "hidden";
  const c=s.cue; $("#cues").style.display = st.perfectcue ? "" : "none";
  if (lastNext!==null && c.next_count!==lastNext) replay(document.querySelector("#cues .next"));
  if (lastBack!==null && c.back_count!==lastBack) replay(document.querySelector("#cues .back"));
  lastNext=c.next_count; lastBack=c.back_count;
  document.querySelector("#cues .blank").classList.toggle("on", c.blank);
  const m=s.message, pm=$("#pvMsg");
  pm.classList.toggle("show", !!m.text); pm.textContent=m.text; pm.style.color=MSG_COLORS[m.color]||"#fff"; pm.style.borderColor=MSG_COLORS[m.color]||"#444";
  $("#msgNow").textContent = m.text ? ("On screen: “"+m.text+"”" + (m.remaining? "  ·  "+Math.ceil(m.remaining)+" s left":"")) : "No message on screen";
  $("#stTimer").textContent = t.port_status || "off"; $("#stCue").textContent = st.perfectcue ? (c.port_status||"USB keys") : "off";
  // controls (don't fight the user while they interact)
  document.querySelector("#cues .blank").style.display = st.blank_btn ? "" : "none";
  for (const k of ["lights","bar","stop","perfectcue","blank_btn","idle_clock","fullscreen"]){
    const el=document.querySelector(`.tg[data-key="${k}"]`); if(el) el.classList.toggle("on", !!st[k]); }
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
  const pr=$("#presets");
  if (!pr.childElementCount) s.presets.forEach(p=>{ const b=document.createElement("button"); b.className="chip"; b.textContent=p;
    b.onclick=()=>{ $("#msgText").value=p; }; pr.appendChild(b); });
}

async function poll(){
  try{ const r=await fetch("api/state",{cache:"no-store"}); if(r.status===401){location.reload();return;} render(await r.json()); }
  catch(e){ $("#dot").classList.remove("on"); $("#conn").textContent="not connected – is Czechit Clock running?"; }
}
$("#cueScale").addEventListener("input", e=>{ $("#cueScaleVal").textContent=e.target.value+" %";
  cmd({cmd:"set",key:"cue_scale",value:e.target.value/100}); });
poll(); setInterval(poll, 400);
</script>
</body>
</html>
"""
