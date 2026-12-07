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
<meta name="theme-color" content="#0a0f17">
<title>Czechit Clock Control</title>
<style>
  /* Czechit brand: navy #11457e, red #d7141a, light blue #cbe4ff, plus the colour-bar stripe */
  :root{
    --bg:#0a0f17; --card:#111926; --card2:#172233; --line:#22314a; --text:#eef3fa; --mute:#8b9cb5;
    --navy:#11457e; --sky:#cbe4ff; --brand-red:#d7141a;
    --green:#00dc5a; --yellow:#ffc400; --red:#ff2d2d; --cyan:#3cc8ff; --accent:#2a6fc4;
    --btn:#223048; --btn-hi:#2b3c58;
    --r:16px; --tabh:64px;
  }
  *{box-sizing:border-box}
  html,body{margin:0;background:var(--bg);color:var(--text);
    font:15px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    -webkit-tap-highlight-color:transparent}
  body{padding:0 0 calc(var(--tabh) + 24px + env(safe-area-inset-bottom))}
  .wide body{padding-bottom:24px}
  code{background:var(--card2);padding:1px 5px;border-radius:5px;font-size:12px}

  /* ---- header: logo, connection, colour-bar stripe */
  .top{background:linear-gradient(180deg,#0f1a2b,var(--bg));border-bottom:1px solid var(--line)}
  .topIn{max-width:1320px;margin:0 auto;display:flex;align-items:center;gap:14px;
    padding:max(10px,env(safe-area-inset-top)) 14px 10px}
  .logo{height:46px;width:auto;display:block;border-radius:6px;flex:0 0 auto}
  .appName{display:flex;flex-direction:column;line-height:1.15;min-width:0}
  .appName b{font-size:17px;letter-spacing:.01em}
  .appName span{font-size:12px;color:var(--mute)}
  .conn{margin-left:auto;font-size:12px;color:var(--mute);display:flex;align-items:center;gap:7px;
    background:var(--card);border:1px solid var(--line);border-radius:999px;padding:6px 11px;white-space:nowrap;
    max-width:46vw;overflow:hidden;text-overflow:ellipsis}
  .dot{width:9px;height:9px;border-radius:50%;background:var(--red);flex:0 0 auto}
  .dot.on{background:var(--green);box-shadow:0 0 0 3px rgba(0,220,90,.18)}
  .bars{display:flex;height:4px}
  .bars i{flex:1}

  /* ---- layout: live preview + tabbed controls */
  .wrap{max-width:1320px;margin:0 auto;padding:12px;display:grid;gap:12px;grid-template-columns:minmax(0,1fr)}
  .side,.ctl{display:grid;gap:12px;align-content:start;min-width:0;grid-template-columns:minmax(0,1fr)}
  html:not(.wide) .side{display:contents}
  .pane{display:grid;gap:12px;align-content:start;grid-template-columns:minmax(0,1fr)}
  .pane[hidden]{display:none}
  /* two columns (html.wide, set below): screens 900px+ and phones turned sideways */
  .wide .wrap{grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);align-items:start;padding:16px}
  .wide .side.stick{position:sticky;top:12px}
  @media(min-width:1280px){
    .wrap{grid-template-columns:minmax(0,1fr) minmax(0,1.15fr)}
    .pane.two{grid-template-columns:1fr 1fr}
    .pane.two .wide{grid-column:1/-1}
  }
  /* phones held upright: the preview stays on screen while you scroll the controls */
  @media(min-height:560px){
    html:not(.wide) .live{position:sticky;top:0;z-index:5;margin:-12px -12px 0;border-radius:0;border-width:0 0 1px;
      box-shadow:0 8px 18px rgba(0,0,0,.45)}
    html:not(.wide) #pv{max-width:calc(36vh * 16 / 9);margin:0 auto}
  }

  /* ---- tabs: top of the controls column on wide screens, a bottom bar on phones */
  .tabs{display:flex;gap:6px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:5px}
  .tabs button{flex:1;display:flex;align-items:center;justify-content:center;gap:8px;background:transparent;color:var(--mute);
    padding:10px 8px;font-size:15px;border-radius:10px;min-height:46px}
  .tabs button svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  .tabs button[aria-selected=true]{background:var(--sky);color:var(--navy)}
  html:not(.wide) .tabs{position:fixed;left:0;right:0;bottom:0;z-index:20;border-radius:0;border-width:1px 0 0;
    padding:6px 10px calc(6px + env(safe-area-inset-bottom));background:rgba(13,20,31,.96);
    -webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px)}
  html:not(.wide) .tabs button{flex-direction:column;gap:2px;font-size:12px;min-height:var(--tabh);padding:6px}
  html:not(.wide) .tabs button svg{width:24px;height:24px}

  /* ---- cards */
  .card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:16px}
  .card h2{font-size:12px;text-transform:uppercase;letter-spacing:.14em;color:var(--sky);margin:0 0 12px;
    display:flex;align-items:center;gap:8px;font-weight:700}
  .card h2::before{content:"";width:4px;height:14px;border-radius:2px;background:var(--brand-red)}
  .card h2 .tag{margin-left:auto;text-transform:none;letter-spacing:0;font-weight:600;color:var(--mute);font-size:12px}
  /* collapsible cards: tap the title; the state is remembered per browser */
  .foldBtn{flex:1;display:flex;align-items:center;gap:8px;background:none;color:inherit;font:inherit;letter-spacing:inherit;
    text-transform:inherit;padding:0;min-height:34px;border-radius:6px;text-align:left}
  @media(hover:hover){ .foldBtn:hover{background:none;color:#fff} }
  .foldBtn:active{transform:none}
  .foldBtn .chev2{margin-left:auto;width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2.4;
    stroke-linecap:round;stroke-linejoin:round;transition:transform .15s;flex:0 0 auto}
  .foldBtn .tag{margin-left:auto}
  .foldBtn .tag + .chev2{margin-left:8px}
  .card.folded > :not(h2){display:none}
  .card.folded h2{margin:0}
  .card.folded .chev2{transform:rotate(-90deg)}
  .live{padding:12px}

  /* ---- preview: an exact mirror of the clock window, laid out in px by the same formulas */
  #pv{position:relative;width:100%;aspect-ratio:16/9;background:#000;border-radius:10px;overflow:hidden;
      font-family:"Bahnschrift","DIN Alternate","Segoe UI Semibold","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
      font-weight:700;font-variant-numeric:tabular-nums;user-select:none;outline:1px solid #1d2a3d}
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
  .feed{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:10px}
  .feed div{background:var(--card2);border-radius:9px;padding:6px 8px;min-width:0}
  .feed small{display:block;font-size:10px;letter-spacing:.12em;color:var(--mute)}
  .feed b{font-size:17px;font-variant-numeric:tabular-nums;white-space:nowrap}
  .feed .over b{color:var(--red)}
  @media(min-height:560px){ html:not(.wide) .feed{margin-top:8px} .feed div{padding:4px 7px} .feed b{font-size:15px} }
  .status{display:grid;gap:6px;font-size:13px}
  .status div{display:flex;gap:10px;justify-content:space-between;border-bottom:1px solid var(--line);padding:6px 0}
  .status div:last-child{border:0}
  .status span{color:var(--mute);flex:0 0 auto}
  .status b{font-weight:600;text-align:right;overflow-wrap:anywhere}

  /* ---- controls */
  textarea,select,input[type=text]{width:100%;background:var(--card2);color:var(--text);border:1px solid var(--line);
    border-radius:11px;padding:11px 12px;font:inherit;min-height:46px}
  textarea:focus,select:focus,input[type=text]:focus{outline:2px solid var(--accent);outline-offset:-1px;border-color:transparent}
  textarea{min-height:80px;resize:vertical;font-size:18px;font-weight:600}
  .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .row>*{flex:1}
  .chips{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
  .chip{background:var(--card2);border:1px solid var(--line);color:var(--text);border-radius:999px;padding:8px 13px;font-size:13px;
    font-weight:600;min-height:0}
  button{font:inherit;cursor:pointer;border:0;border-radius:11px;padding:12px 14px;font-weight:700;color:#fff;background:var(--btn);
    min-height:48px;transition:background .12s,transform .06s}
  @media(hover:hover){ button:hover{background:var(--btn-hi)} }
  button:active{transform:scale(.97)}
  button:focus-visible,.tg:focus-visible,.sw:focus-visible{outline:2px solid var(--sky);outline-offset:2px}
  button.primary{background:var(--accent)} button.danger{background:#a8161b} button.good{background:#0f8a46}
  @media(hover:hover){ button.primary:hover{background:#3580d8} button.danger:hover{background:#c41b21} button.good:hover{background:#12a053} }
  .colors{display:flex;gap:8px;flex-wrap:wrap}
  .sw{width:38px;height:38px;border-radius:10px;border:2px solid transparent;cursor:pointer;flex:0 0 auto}
  .sw.sel{border-color:#fff;box-shadow:0 0 0 2px var(--bg) inset}
  .toggles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:8px}
  .tg{display:flex;align-items:center;justify-content:space-between;gap:10px;background:var(--card2);border:1px solid var(--line);
    border-radius:11px;padding:10px 12px;cursor:pointer;user-select:none;min-height:48px}
  .tg .knob{width:42px;height:26px;border-radius:13px;background:#34405a;position:relative;transition:.15s;flex:0 0 auto}
  .tg .knob::after{content:"";position:absolute;width:20px;height:20px;border-radius:50%;background:#fff;top:3px;left:3px;transition:.15s}
  .tg.on .knob{background:var(--green)} .tg.on .knob::after{left:19px}
  label.small{font-size:12px;color:var(--mute);display:block;margin:12px 0 6px}
  .seg{display:flex;background:var(--card2);border:1px solid var(--line);border-radius:11px;overflow:hidden;padding:3px;gap:3px}
  .seg button{flex:1;border-radius:8px;background:transparent;color:var(--mute);padding:9px 6px;font-weight:600;min-height:42px;transition:none}
  .seg button.sel{background:var(--sky);color:var(--navy)}
  input[type=range]{accent-color:var(--sky);width:100%;height:32px}
  .hint{font-size:12px;color:var(--mute);margin-top:8px}

  /* PerfectCue control */
  .cuepad{display:grid;grid-template-columns:1fr .75fr 1fr;gap:8px}
  .cuepad.off{opacity:.35;pointer-events:none}
  .cuepad button{padding:26px 6px;font-size:20px;letter-spacing:.05em;min-height:84px}
  .cuepad .back{background:#a8161b} .cuepad .next{background:#0f8a46}
  @media(hover:hover){ .cuepad .back:hover{background:#c41b21} .cuepad .next:hover{background:#12a053} }
  .cuepad .blank.on{background:var(--yellow);color:#000}
  .cuepad button.flash{box-shadow:0 0 0 3px #fff inset}
  kbd{font:600 11px/1 inherit;background:var(--card2);border:1px solid var(--line);border-bottom-width:2px;border-radius:5px;padding:2px 5px}

  /* Limitimer control */
  .ltpad{display:grid;gap:8px;margin-top:12px}
  .ltpad.off{opacity:.35;pointer-events:none}
  .lt4{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
  .lt2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .ltpad button{padding:12px 6px}
  .ltpad button.sel{background:var(--sky);color:var(--navy)}
  .ltpad button.on{box-shadow:0 0 0 2px var(--yellow) inset}
  #ltStart{font-size:20px;padding:16px;min-height:64px}
  .ltset{display:grid;grid-template-columns:1fr auto;gap:8px}
  .ltset input{font-size:19px;font-variant-numeric:tabular-nums}
  .ltset button{padding:12px 22px}
  .ltok{color:var(--green)} .ltbad{color:var(--red)}

  .toast{position:fixed;left:50%;bottom:calc(18px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#1c2738;
    border:1px solid var(--line);padding:10px 16px;border-radius:11px;font-size:14px;opacity:0;transition:.2s;pointer-events:none;
    max-width:90vw;text-align:center;z-index:30;box-shadow:0 8px 24px rgba(0,0,0,.5)}
  .toast.show{opacity:1}
  html:not(.wide) .toast{bottom:calc(var(--tabh) + 26px + env(safe-area-inset-bottom))}
  @media(max-width:520px){
    .logo{height:38px} .appName span{display:none}
    .card{padding:14px}
    .cuepad button{font-size:17px;min-height:76px}
  }
</style>
</head>
<body>
<script>
  // one switch for the two-column layout, so CSS and the script below always agree
  const WIDE = "(min-width:900px), (min-width:640px) and (max-height:560px)";
  document.documentElement.classList.toggle("wide", matchMedia(WIDE).matches);
</script>
<header class="top">
  <div class="topIn">
    <svg class="logo" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940.94 374.44" role="img" aria-label="Czechit Productions"><path fill="#cbe4ff" d="M940.94 375.14H.85V53C.85 23.85 24.7 0 53.85 0h834.09c29.15 0 53 23.85 53 53v322.14Z"/><rect fill="#fff" x="0.85" y="335.48" width="118.89" height="38.96"/><rect fill="#ff0" x="118.24" y="335.48" width="118.89" height="38.96"/><rect fill="#0ff" x="235.63" y="335.48" width="118.89" height="38.96"/><rect fill="#0f0" x="353.01" y="335.48" width="118.89" height="38.96"/><rect fill="#f0f" x="470.4" y="335.48" width="118.89" height="38.96"/><rect fill="#f00" x="587.79" y="335.48" width="118.89" height="38.96"/><rect fill="#00f" x="705.17" y="335.48" width="118.89" height="38.96"/><rect fill="#000" x="822.56" y="335.48" width="118.89" height="38.96"/><path fill="#11457e" d="M131.64 181.78Q110.64 181.78 95.72 174.45Q80.79 167.11 71.4 155.25Q62.01 143.38 57.58 129.5Q53.15 115.63 53.15 102.65V98.01Q53.15 83.77 57.68 69.79Q62.22 55.81 71.66 44.42Q81.1 33.02 95.77 26.17Q110.43 19.31 130.48 19.31Q151.37 19.31 166.93 26.85Q182.49 34.4 191.77 47.95Q201.06 61.51 202.85 79.66H172.68Q171.1 69.11 165.29 61.88Q159.49 54.65 150.58 50.91Q141.66 47.16 130.48 47.16Q119.08 47.16 110.28 51.12Q101.47 55.07 95.56 62.25Q89.65 69.42 86.59 79.13Q83.53 88.83 83.53 100.54Q83.53 111.94 86.59 121.64Q89.65 131.35 95.77 138.63Q101.89 145.91 110.86 149.92Q119.82 153.93 131.64 153.93Q148.94 153.93 160.81 145.38Q172.68 136.84 175.21 121.43H205.38Q203.38 138 194.25 151.71Q185.13 165.43 169.36 173.6Q153.58 181.78 131.64 181.78ZM226.37 177.77V154.56L282.92 86.62V89.99L278.49 84.09L281.97 85.77H226.16V63.2H313.52V86.41L256.97 154.35V151.18L261.61 157.2L258.02 155.19H315.84V177.77ZM393.91 181.78Q379.14 181.78 368.06 176.72Q356.99 171.65 349.71 163.16Q342.43 154.67 338.74 144.12Q335.04 133.57 335.04 122.49V118.48Q335.04 107.09 338.74 96.48Q342.43 85.88 349.65 77.49Q356.88 69.11 367.7 64.15Q378.51 59.19 392.65 59.19Q411.21 59.19 423.72 67.36Q436.22 75.54 442.6 88.68Q448.98 101.81 448.98 117V127.66H347.49V109.72H430.52L421.55 118.48Q421.55 107.51 418.34 99.7Q415.12 91.89 408.73 87.67Q402.35 83.45 392.65 83.45Q382.83 83.45 376.08 87.94Q369.33 92.42 365.9 100.7Q362.47 108.98 362.47 120.59Q362.47 131.46 365.8 139.79Q369.12 148.12 376.08 152.82Q383.05 157.51 393.91 157.51Q404.57 157.51 411.32 153.19Q418.07 148.86 419.97 142.64H446.98Q444.55 154.35 437.33 163.21Q430.1 172.07 419.07 176.93Q408.05 181.78 393.91 181.78ZM530.53 181.78Q515.66 181.78 504.74 176.77Q493.82 171.76 486.59 163.26Q479.37 154.77 475.78 144.22Q472.19 133.67 472.19 122.7V118.69Q472.19 107.19 475.89 96.54Q479.58 85.88 486.91 77.49Q494.24 69.11 505.11 64.15Q515.98 59.19 530.32 59.19Q545.41 59.19 557.17 64.99Q568.94 70.79 576 81.13Q583.07 91.47 583.92 105.19H555.43Q554.38 96.43 547.99 90.47Q541.61 84.51 530.32 84.51Q520.62 84.51 514.23 89.15Q507.85 93.79 504.69 101.92Q501.52 110.04 501.52 120.69Q501.52 130.82 504.53 139Q507.54 147.18 513.97 151.82Q520.41 156.46 530.53 156.46Q538.24 156.46 543.72 153.72Q549.21 150.97 552.48 146.17Q555.75 141.37 556.49 135.15H584.97Q584.23 149.18 576.95 159.62Q569.67 170.07 557.7 175.92Q545.73 181.78 530.53 181.78ZM614.83 177.77V23.74H644.16V113.63H639.09Q639.09 96.43 643.47 84.35Q647.85 72.27 656.66 65.94Q665.47 59.61 678.87 59.61H680.13Q699.76 59.61 709.94 73.17Q720.12 86.72 720.12 112.47V177.77H690.79V109.62Q690.79 98.75 684.51 92.37Q678.23 85.99 668.11 85.99Q657.35 85.99 650.75 93.05Q644.16 100.12 644.16 111.62V177.77Z"/><path fill="#fff" stroke="#11457e" stroke-width=".5" stroke-miterlimit="10" d="M757.46 177.77V23.74H787.42V177.77ZM879.53 179.25Q863.7 179.25 853.47 175.13Q843.23 171.02 838.22 161.26Q833.21 151.5 833.21 134.83L833.32 30.91H860.75L860.64 136.62Q860.64 145.06 865.18 149.6Q869.71 154.14 878.15 154.14H896.09V179.25ZM815.07 84.72V63.2H896.09V84.72Z"/><path fill="#d7141a" transform="translate(43.75 301.44) scale(1.2 1)" d="M20.39 -31.68H35.96Q41.28 -31.73 46.02 -33.3Q50.77 -34.88 54.35 -37.86Q57.93 -40.84 60.01 -45.21Q62.1 -49.57 62.1 -55.27Q62.1 -60.96 60.01 -65.36Q57.93 -69.75 54.35 -72.73Q50.77 -75.72 46.02 -77.29Q41.28 -78.86 35.96 -78.97H10.36V0H20.39ZM20.39 -39.92V-70.73H35.96Q39.43 -70.67 42.39 -69.59Q45.34 -68.5 47.51 -66.5Q49.63 -64.49 50.85 -61.61Q52.07 -58.74 52.07 -55.16Q52.07 -51.58 50.85 -48.79Q49.63 -45.99 47.46 -44.04Q45.29 -42.09 42.36 -41.03Q39.43 -39.97 35.96 -39.92ZM100.02 -32.22 115.53 0H126.11L126.16 -0.65L109.4 -34.39Q112.66 -35.8 115.37 -37.8Q118.08 -39.81 120.03 -42.41Q121.98 -45.02 123.1 -48.22Q124.21 -51.42 124.21 -55.27Q124.21 -61.24 122.12 -65.66Q120.03 -70.08 116.4 -73Q112.71 -75.93 107.83 -77.4Q102.95 -78.86 97.41 -78.97H74.25V0H84.23V-32.22ZM84.23 -40.46V-70.73H97.41Q101.05 -70.67 104.11 -69.7Q107.18 -68.72 109.4 -66.82Q111.62 -64.87 112.87 -62.02Q114.12 -59.17 114.12 -55.38Q114.12 -51.8 112.82 -49.06Q111.52 -46.32 109.29 -44.42Q107.01 -42.52 104.03 -41.52Q101.05 -40.52 97.69 -40.46ZM189.68 -34.93V-43.93Q189.62 -48.16 188.94 -52.5Q188.27 -56.84 186.86 -60.86Q185.39 -64.87 183.19 -68.37Q181 -71.87 177.96 -74.47Q174.92 -77.07 170.96 -78.56Q167 -80.06 162.12 -80.06Q157.24 -80.06 153.31 -78.56Q149.38 -77.07 146.34 -74.47Q143.3 -71.81 141.11 -68.31Q138.91 -64.81 137.5 -60.8Q136.03 -56.79 135.36 -52.48Q134.68 -48.16 134.62 -43.93V-34.93Q134.68 -30.7 135.38 -26.41Q136.09 -22.13 137.55 -18.12Q138.96 -14.1 141.19 -10.6Q143.41 -7.11 146.45 -4.5Q149.49 -1.9 153.42 -0.41Q157.35 1.08 162.23 1.08Q167.11 1.08 171.04 -0.41Q174.98 -1.9 178.01 -4.5Q181.05 -7.11 183.25 -10.58Q185.45 -14.05 186.86 -18.06Q188.27 -22.07 188.94 -26.39Q189.62 -30.7 189.68 -34.93ZM179.75 -44.04V-34.93Q179.7 -32.11 179.4 -29.02Q179.1 -25.93 178.34 -22.94Q177.53 -19.91 176.25 -17.17Q174.98 -14.43 173.08 -12.37Q171.13 -10.25 168.44 -9Q165.76 -7.76 162.23 -7.76Q158.71 -7.76 156.05 -9Q153.39 -10.25 151.44 -12.37Q149.49 -14.43 148.18 -17.19Q146.88 -19.96 146.07 -23Q145.25 -25.98 144.9 -29.07Q144.55 -32.16 144.5 -34.93V-44.04Q144.55 -46.81 144.9 -49.87Q145.25 -52.94 146.07 -55.97Q146.83 -58.96 148.13 -61.7Q149.43 -64.44 151.38 -66.55Q153.34 -68.61 155.99 -69.86Q158.65 -71.11 162.12 -71.11Q165.65 -71.11 168.31 -69.89Q170.96 -68.67 172.92 -66.6Q174.87 -64.49 176.17 -61.75Q177.47 -59.01 178.29 -56.03Q179.04 -52.99 179.37 -49.93Q179.7 -46.86 179.75 -44.04ZM201.72 0H220Q225.69 -0.05 230.6 -1.36Q235.51 -2.66 239.41 -5.1Q243.1 -7.43 246.09 -10.74Q249.07 -14.05 251.02 -18.12Q252.92 -22.02 253.92 -26.69Q254.93 -31.35 254.93 -36.56V-42.36Q254.87 -47.78 253.81 -52.56Q252.76 -57.33 250.75 -61.34Q248.53 -66.06 244.81 -69.67Q241.1 -73.28 236.27 -75.5Q232.8 -77.13 228.7 -78.02Q224.61 -78.92 220 -78.97H201.72ZM211.92 -70.73H220Q223.74 -70.67 226.89 -69.89Q230.03 -69.1 232.58 -67.69Q236.16 -65.79 238.63 -62.73Q241.1 -59.66 242.56 -55.87Q243.7 -52.94 244.27 -49.55Q244.84 -46.16 244.89 -42.47V-36.56Q244.84 -32.92 244.3 -29.59Q243.75 -26.25 242.67 -23.38Q241.42 -19.85 239.28 -17Q237.14 -14.16 234.21 -12.2Q231.44 -10.31 227.89 -9.27Q224.34 -8.24 220 -8.19H211.92ZM316.76 -78.97H307.05L306.89 -25.49Q306.78 -21.97 305.75 -18.71Q304.72 -15.46 302.77 -12.96Q300.76 -10.41 297.83 -8.92Q294.9 -7.43 291.05 -7.43Q287.2 -7.43 284.24 -8.95Q281.29 -10.47 279.34 -12.96Q277.33 -15.46 276.27 -18.71Q275.21 -21.97 275.16 -25.49L274.94 -78.97H265.4L265.29 -25.49Q265.34 -19.96 267.24 -15.11Q269.14 -10.25 272.5 -6.67Q275.86 -3.04 280.58 -0.98Q285.3 1.08 291.05 1.08Q296.69 1.08 301.41 -1Q306.13 -3.09 309.55 -6.73Q312.96 -10.31 314.92 -15.13Q316.87 -19.96 316.87 -25.49ZM382.77 -23.76H372.74Q372.25 -20.18 371.05 -17.11Q369.86 -14.05 367.85 -11.82Q365.85 -9.55 362.95 -8.3Q360.04 -7.05 356.09 -7.05Q352.45 -7.05 349.74 -8.22Q347.03 -9.38 345.02 -11.44Q343.01 -13.45 341.71 -16.11Q340.41 -18.77 339.6 -21.8Q338.78 -24.79 338.43 -27.91Q338.08 -31.02 338.08 -33.95V-45.07Q338.08 -48 338.43 -51.12Q338.78 -54.24 339.6 -57.22Q340.41 -60.2 341.74 -62.86Q343.07 -65.52 345.07 -67.53Q347.03 -69.53 349.77 -70.7Q352.51 -71.87 356.09 -71.87Q360.04 -71.87 362.95 -70.54Q365.85 -69.21 367.85 -66.88Q369.86 -64.54 371.05 -61.45Q372.25 -58.36 372.74 -54.78H382.77Q382.12 -60.42 380.09 -65.09Q378.05 -69.75 374.69 -73.11Q371.33 -76.42 366.66 -78.24Q362 -80.06 356.09 -80.06Q351.15 -80.06 347.19 -78.67Q343.23 -77.29 340.14 -74.85Q336.99 -72.41 334.74 -69.07Q332.49 -65.74 331.03 -61.83Q329.51 -57.93 328.78 -53.64Q328.04 -49.36 327.99 -44.96V-33.95Q328.04 -29.56 328.78 -25.28Q329.51 -20.99 331.03 -17.09Q332.49 -13.18 334.74 -9.87Q336.99 -6.56 340.14 -4.12Q343.23 -1.68 347.22 -0.3Q351.2 1.08 356.09 1.08Q361.78 1.08 366.42 -0.73Q371.05 -2.55 374.47 -5.86Q377.83 -9.11 379.95 -13.7Q382.07 -18.28 382.77 -23.76ZM449.32 -70.4V-78.97H390.75V-70.4H415.15V0H424.92V-70.4ZM460.5 -78.97V-70.24H478.99V-8.68H460.5V0H508.23V-8.68H489.3V-70.24H508.23V-78.97ZM576.3 -34.93V-43.93Q576.24 -48.16 575.57 -52.5Q574.89 -56.84 573.48 -60.86Q572.01 -64.87 569.82 -68.37Q567.62 -71.87 564.58 -74.47Q561.55 -77.07 557.59 -78.56Q553.63 -80.06 548.75 -80.06Q543.86 -80.06 539.93 -78.56Q536 -77.07 532.96 -74.47Q529.93 -71.81 527.73 -68.31Q525.53 -64.81 524.12 -60.8Q522.66 -56.79 521.98 -52.48Q521.3 -48.16 521.25 -43.93V-34.93Q521.3 -30.7 522.01 -26.41Q522.71 -22.13 524.18 -18.12Q525.59 -14.1 527.81 -10.6Q530.03 -7.11 533.07 -4.5Q536.11 -1.9 540.04 -0.41Q543.97 1.08 548.85 1.08Q553.74 1.08 557.67 -0.41Q561.6 -1.9 564.64 -4.5Q567.68 -7.11 569.87 -10.58Q572.07 -14.05 573.48 -18.06Q574.89 -22.07 575.57 -26.39Q576.24 -30.7 576.3 -34.93ZM566.37 -44.04V-34.93Q566.32 -32.11 566.02 -29.02Q565.72 -25.93 564.96 -22.94Q564.15 -19.91 562.88 -17.17Q561.6 -14.43 559.7 -12.37Q557.75 -10.25 555.06 -9Q552.38 -7.76 548.85 -7.76Q545.33 -7.76 542.67 -9Q540.01 -10.25 538.06 -12.37Q536.11 -14.43 534.81 -17.19Q533.51 -19.96 532.69 -23Q531.88 -25.98 531.53 -29.07Q531.17 -32.16 531.12 -34.93V-44.04Q531.17 -46.81 531.53 -49.87Q531.88 -52.94 532.69 -55.97Q533.45 -58.96 534.75 -61.7Q536.05 -64.44 538.01 -66.55Q539.96 -68.61 542.62 -69.86Q545.27 -71.11 548.75 -71.11Q552.27 -71.11 554.93 -69.89Q557.59 -68.67 559.54 -66.6Q561.49 -64.49 562.79 -61.75Q564.1 -59.01 564.91 -56.03Q565.67 -52.99 565.99 -49.93Q566.32 -46.86 566.37 -44.04ZM638.84 0V-78.97H628.7L628.53 -20.07L597.89 -78.97H587.69V0H597.83L598 -59.01L628.64 0ZM695.14 -19.96Q695.14 -16.71 693.73 -14.35Q692.32 -11.99 690.1 -10.47Q687.87 -8.9 685.02 -8.16Q682.18 -7.43 679.25 -7.43Q675.56 -7.43 672.44 -8.43Q669.32 -9.44 666.94 -11.44Q664.55 -13.4 663.03 -16.24Q661.51 -19.09 661.02 -22.78H650.77Q650.94 -17.68 653.02 -13.53Q655.11 -9.38 658.69 -6.29Q662.71 -2.71 668.16 -0.81Q673.61 1.08 679.25 1.08Q683.97 1.08 688.69 -0.24Q693.4 -1.57 697.15 -4.23Q700.89 -6.83 703.25 -10.79Q705.61 -14.75 705.61 -20.07Q705.61 -25.33 703.41 -29.34Q701.21 -33.36 697.63 -36.12Q694 -39.11 689.61 -41.03Q685.21 -42.96 680.82 -44.31Q678.16 -45.13 675.15 -46.21Q672.14 -47.3 669.59 -48.92Q666.99 -50.55 665.31 -52.91Q663.63 -55.27 663.57 -58.69Q663.57 -61.83 664.85 -64.22Q666.12 -66.6 668.29 -68.23Q670.41 -69.86 673.15 -70.67Q675.88 -71.49 678.76 -71.49Q682.34 -71.49 685.19 -70.37Q688.03 -69.26 690.1 -67.26Q692.16 -65.25 693.4 -62.46Q694.65 -59.66 695.09 -56.25H705.39Q705.28 -61.67 703.06 -66.06Q700.83 -70.46 697.15 -73.55Q693.46 -76.64 688.69 -78.35Q683.91 -80.06 678.76 -80.06Q674.1 -80.06 669.48 -78.62Q664.87 -77.18 661.24 -74.41Q657.61 -71.65 655.36 -67.64Q653.1 -63.62 653.1 -58.52Q653.1 -53.42 655.36 -49.66Q657.61 -45.89 661.19 -43.12Q664.71 -40.41 669.02 -38.48Q673.34 -36.56 677.51 -35.2Q680.39 -34.28 683.51 -33.14Q686.62 -32 689.23 -30.32Q691.83 -28.58 693.49 -26.09Q695.14 -23.59 695.14 -19.96Z"/><rect fill="#fff" x="830.18" y="63.44" width="31.45" height="21.02"/><rect fill="#fff" x="832.4" y="62.12" width="27.07" height="24.22"/></svg>
    <div class="appName"><b>Clock Control</b><span id="ver">Czechit Clock</span></div>
    <div class="conn"><span class="dot" id="dot"></span><span id="conn">connecting…</span></div>
  </div>
  <div class="bars" aria-hidden="true"><i style="background:#fff"></i><i style="background:#ff0"></i><i style="background:#0ff"></i><i style="background:#0f0"></i><i style="background:#f0f"></i><i style="background:#f00"></i><i style="background:#00f"></i><i style="background:#000"></i></div>
</header>

<main class="wrap">
  <!-- live preview: exactly what the clock window is showing; always in view -->
  <div class="side">
    <section class="card live">
      <div id="pv"></div>
      <div class="feed" id="stFeed">
        <div><small>TOTAL</small><b id="fTotal">–</b></div>
        <div><small>SUM-UP</small><b id="fSum">–</b></div>
        <div><small>ELAPSED</small><b id="fEl">–</b></div>
        <div id="fOverBox"><small>OVER</small><b id="fOver">–</b></div>
      </div>
    </section>
  </div>

  <div class="ctl">
    <nav class="tabs" role="tablist" aria-label="Sections">
      <button role="tab" id="tabShow" aria-controls="paneShow" aria-selected="true" data-tab="show">
        <svg viewBox="0 0 24 24"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5M9 2h6"/></svg>Show</button>
      <button role="tab" id="tabSetup" aria-controls="paneSetup" aria-selected="false" data-tab="setup">
        <svg viewBox="0 0 24 24"><path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/></svg>Setup</button>
    </nav>

    <!-- ===================== SHOW ===================== -->
    <div class="pane" id="paneShow" role="tabpanel" aria-labelledby="tabShow">
      <!-- PerfectCue control: the clock sends the cue light's own bytes on its RJ45 port -->
      <section class="card fold" id="cueCard">
        <h2><button class="foldBtn" aria-expanded="true" aria-controls="cuePad">PerfectCue<span class="tag" id="cueTag"></span><svg class="chev2" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button></h2>
        <div class="cuepad off" id="cuePad">
          <button class="back" data-c="back">◀ BACK</button>
          <button class="blank" data-c="blank" id="cueBlank">BLANK</button>
          <button class="next" data-c="next">NEXT ▶</button>
        </div>
        <div class="hint" id="cueHint">Lights the cue light's buttons and, if a computer is on its USB, sends it the arrow key.
          Keys: <kbd>←</kbd> BACK · <kbd>→</kbd> NEXT · <kbd>B</kbd> BLANK</div>
        <div class="hint" id="cueLast"></div>
      </section>

      <!-- Limitimer control: the PC as a Secondary (sends presses) or as the Primary (is the timer) -->
      <section class="card fold" id="ltCard">
        <h2><button class="foldBtn" aria-expanded="true" aria-controls="ltPad">Limitimer<span class="tag" id="ltTag"></span><svg class="chev2" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button></h2>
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
            <button class="primary" id="ltSetTime">Set</button>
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

      <!-- message: under the preview on wide screens, last in Show on phones -->
      <section class="card" id="msgCard">
        <h2>Message to presenter</h2>
        <textarea id="msgText" placeholder="Type a message…" maxlength="160"></textarea>
        <div class="chips" id="presets"></div>
        <div class="colors" id="msgColors"></div>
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
    </div>

    <!-- ===================== SETUP ===================== -->
    <div class="pane two" id="paneSetup" role="tabpanel" aria-labelledby="tabSetup" hidden>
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
        <input type="range" id="cueScale" min="50" max="250" step="5" value="100">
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
        <div class="hint"><kbd>T</kbd> on the clock's keyboard switches all text on/off.</div>
      </section>

      <!-- inputs -->
      <section class="card">
        <h2>Inputs</h2>
        <label class="small" style="margin-top:0">Limitimer port</label>
        <div class="row"><select id="timerPort"></select><select id="timerBaud" style="flex:0 0 110px"></select></div>
        <label class="small">PerfectCue port</label>
        <div class="row"><select id="cuePort"></select><select id="cueBaud" style="flex:0 0 110px"></select></div>
        <div class="row" style="margin-top:12px">
          <button id="refresh">Rescan ports</button>
          <button class="primary" id="applyPorts">Apply ports</button>
        </div>
        <div class="hint">Changes apply immediately and are remembered: the clock opens with them next time.</div>
      </section>

      <!-- status -->
      <section class="card">
        <h2>Status</h2>
        <div class="status">
          <div><span>Limitimer</span><b id="stTimer">–</b></div>
          <div><span>PerfectCue</span><b id="stCue">–</b></div>
          <div><span>Window</span><b id="stWin">–</b></div>
          <div><span>Limitimer DIP</span><b id="stDip">–</b></div>
        </div>
      </section>

      <!-- web page itself -->
      <section class="card wide">
        <h2>This web page</h2>
        <label class="small" style="margin-top:0">Web port</label>
        <div class="row">
          <input type="text" id="webPort" inputmode="numeric" pattern="[0-9]*" style="flex:1" value="8080">
          <button class="primary" id="applyWebPort" style="flex:0 0 auto">Change port</button>
        </div>
        <div class="hint" id="webHint">This page: <b id="webUrl">–</b></div>
        <div class="hint">The clock restarts its web server on the new port and this page moves there.
          It is remembered for next start (config.json: <code>web.port</code>).</div>
      </section>
    </div>
  </div>
</main>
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

// ---------------------------------------------------------------- tabs (Show / Setup), remembered per browser
function showTab(name){
  document.querySelectorAll(".tabs [data-tab]").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === name));
  $("#paneShow").hidden = name !== "show"; $("#paneSetup").hidden = name !== "setup";
  try{ localStorage.setItem("czc.tab", name); }catch(e){}
}
document.querySelectorAll(".tabs [data-tab]").forEach(b => b.onclick = () => { showTab(b.dataset.tab); window.scrollTo({top:0}); });
// an address ending in #setup or #show opens that tab (bookmarkable); otherwise the last one used
showTab(/^#(setup|show)$/.test(location.hash) ? location.hash.slice(1)
        : ((()=>{ try{ return localStorage.getItem("czc.tab"); }catch(e){} })() === "setup" ? "setup" : "show"));

// the message card sits under the preview when there are two columns, else at the end of Show
// and the preview column only stays pinned while it fits in the window (else its foot would be out of reach)
const wideMQ = matchMedia(WIDE);
function placeMsg(){
  document.documentElement.classList.toggle("wide", wideMQ.matches);
  (wideMQ.matches ? $(".side") : $("#paneShow")).appendChild($("#msgCard"));
  fitSide();
}
function fitSide(){ const sd = $(".side"); sd.classList.toggle("stick", sd.scrollHeight <= innerHeight - 24); }
placeMsg(); wideMQ.addEventListener ? wideMQ.addEventListener("change", placeMsg) : wideMQ.addListener(placeMsg);
addEventListener("resize", fitSide);

// collapsible cards (PerfectCue, Limitimer): folded or open is remembered per browser.
// Folded, the card keeps a one-word summary in its title, and the cue keys (← → B) still work.
document.querySelectorAll(".card.fold").forEach(card => {
  const btn = card.querySelector(".foldBtn"), key = "czc.fold." + card.id;
  const set = folded => { card.classList.toggle("folded", folded); btn.setAttribute("aria-expanded", !folded);
    try{ localStorage.setItem(key, folded ? "1" : "0"); }catch(e){} fitSide(); };
  btn.onclick = () => set(!card.classList.contains("folded"));
  set((()=>{ try{ return localStorage.getItem(key) === "1"; }catch(e){ return false; } })());
});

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
  $("#fTotal").textContent = fmt(t.total_s); $("#fSum").textContent = fmt(t.sumup_s);
  $("#fEl").textContent = fmt(t.elapsed);
  $("#fOver").textContent = t.overtime!=null ? fmt(t.overtime) : "–";
  $("#fOverBox").classList.toggle("over", t.overtime!=null && t.overtime > 0);
  $("#ver").textContent = "Czechit Clock v" + s.version;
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
  $("#cueTag").textContent = !s.settings.perfectcue ? "off" : !q.can_send ? "no port" : q.blank ? "BLANK on" : "ready";
  let line = "";
  if (!s.settings.perfectcue) line = "PerfectCue is off: turn it on under Setup › Display.";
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
  const roleName = (c.roles.find(r => r[0] === c.role) || [, c.role])[1].split(" (")[0];
  $("#ltTag").textContent = roleName + (c.role !== "listen" && t.program ? " · P" + t.program : "") + (t.running ? " · running" : "");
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
