import { names } from './route.js'

export function interfaceFor(host) {
  // This template contains fixed game chrome only. Trip and archive values
  // are always assigned through textContent or locally decoded media.
  const shadow = host.attachShadow({ mode: 'open' })
  shadow.innerHTML = `<style>
:host{display:block;color:#fff1d6;background:#0c1c2c;font:16px/1.44 system-ui,sans-serif;--amber:#ffca83;--teal:#8fe7d9;--dim:#c0cfda;--night:#101e2b}
*{box-sizing:border-box} [hidden]{display:none!important}
#game{position:absolute;inset:0;overflow:hidden;isolation:isolate;user-select:none}canvas{width:100%;height:100%;display:block;touch-action:none;outline:none}
button{font:600 14px/1.25 system-ui,sans-serif;cursor:pointer;border:1px solid #ffefa336;padding:11px 17px;color:inherit;border-radius:99px;background:#132737e6;transition:background .12s;pointer-events:auto;touch-action:manipulation}
button:hover{background:#36485a}button:focus-visible,input:focus-visible{outline:3px solid var(--teal);outline-offset:3px}button:disabled{opacity:.48;cursor:default}
.primary{background:var(--amber);color:#291e23;font-weight:700}.primary:hover{background:#ffe2ab}.plain{background:none;border-color:transparent;color:var(--dim)}
h1,h2,h3,p{margin:0}h1,h2,h3{font-family:Georgia,serif;font-weight:400;line-height:1.08}
h1{font-size:clamp(38px,5.1vw,79px);letter-spacing:-.048em;margin:12px 0}h2{font-size:clamp(25px,3vw,41px);margin:7px 0 15px;letter-spacing:-.025em}h3{font-size:23px}
.kicker,#status{display:block;font:700 11px/1.5 ui-monospace,Consolas,monospace;letter-spacing:.115em;text-transform:uppercase;color:var(--teal)}
.byline{font:italic 22px/1.25 Georgia,serif;color:var(--amber);margin-bottom:20px}#status{letter-spacing:.07em;text-align:right;color:var(--amber)}
p{line-height:1.52;color:var(--dim);max-width:58ch}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.big{padding:14px 23px;font-size:16px}kbd{font:600 12px/1 system-ui;display:inline-block;background:#f7ecd717;border:1px solid #fff4d03d;padding:5px 8px;border-radius:6px;color:#fff5dc}
#logo{display:flex;align-items:center;gap:11px;font:italic 29px/1 Georgia;letter-spacing:-1px}#logo svg{width:42px;display:block}
#start{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:space-between;padding:clamp(18px,4.3vw,70px);background:linear-gradient(90deg,#051322fa 0%,#081929ee 18%,#081927be 34%,#06152400 65%),linear-gradient(0deg,#071321d9,transparent 19%);overflow:auto}
#start main{width:min(45%,610px);padding:22px 0}#start p{max-width:36ch;font:clamp(16px,1.45vw,21px)/1.48 Georgia;color:#e0dfde}
#start .row{margin:24px 0 10px}#start small{display:block;color:#cbdde5;font-size:13px}#start footer{display:flex;align-items:center;justify-content:space-between;gap:14px}
#start header{display:flex;align-items:center;justify-content:space-between}#introDate{color:var(--teal)}
#hud,#overlay{position:absolute;inset:0;pointer-events:none}
#hud{background:linear-gradient(180deg,#051325ca,transparent 19%),linear-gradient(0deg,#03101bde,transparent 22%);text-shadow:0 2px 5px #02101b}
#hud header{position:absolute;left:3vw;right:3vw;top:3vh;display:flex;align-items:start;justify-content:space-between;gap:28px}
#hud h3{font-size:clamp(19px,2.25vw,30px);margin-top:4px}#task{max-width:min(70vw,760px)}#tip{display:block;color:#e7e9eb;font-size:14px;margin-top:6px}
#reticle{position:absolute;left:50%;top:50%;width:6px;height:6px;background:#fff7dbcc;border-radius:50%;box-shadow:0 0 3px 1px #15162970;transform:translate(-50%,-50%)}
#hud footer{position:absolute;left:3vw;right:3vw;bottom:3vh;display:flex;align-items:end;justify-content:space-between;gap:12px}
#keys{font-size:13px;line-height:2.05;color:#ecedee;white-space:pre-wrap}
#keys kbd{margin-right:4px}#keys{white-space:normal;word-spacing:2px}#buttons{justify-content:end;gap:6px}#buttons button{padding:9px 12px;font-size:13px}
#prompt,#cue{position:absolute;left:50%;transform:translateX(-50%);text-align:center;max-width:87%;width:max-content;border-radius:24px}
#prompt{bottom:17vh;font-size:15px;box-shadow:0 6px 38px #1115;padding:11px 19px}
#cue{bottom:26vh;font:18px/1.42 Georgia;color:#ffebc9;background:#101b2ded;padding:10px 19px;border:1px solid #ffeace40;max-width:min(94%,600px)}
#original,#notice{position:absolute;top:20%;left:50%;transform:translateX(-50%);background:#102232de;border-radius:10px;padding:9px 15px;text-align:center;font-size:14px;width:max-content;max-width:88%;color:var(--teal)}
#original{background:#3d2922f5;color:#ffe0a4}
#finder{position:absolute;left:50%;bottom:15%;transform:translateX(-50%);padding:8px 14px;display:grid;grid-template-columns:10px auto;align-items:center;gap:4px 10px;color:#ffdfad;background:#061422e8;border:1px solid #ffc88966;box-shadow:0 4px 23px #05152777;border-radius:12px;font:600 12px/1.4 ui-monospace,monospace}
#pilot{height:10px;width:10px;border-radius:50%;background:#614941}#pilot.ping{background:#ffda75;box-shadow:0 0 15px 4px #ff9032}
#levelBar{grid-column:span 2;height:4px;background:#304551}#needle{height:4px;background:var(--teal);width:0}
#finder.above{bottom:26%}
#measured{color:var(--teal);margin-top:6px}
#mast{font:600 11px/1.4 ui-monospace,monospace;color:#deaa72}
#soundState.bad{color:#ffb58b;border-color:#ee8558}
#overlay{display:flex;align-items:center;justify-content:center;background:#07122166;pointer-events:auto}
.card{border:1px solid #a2c6de4f;box-shadow:0 26px 100px #050d19aa;border-radius:19px;background:linear-gradient(130deg,#182d3fee,#091a29fc);padding:clamp(19px,3.5vw,41px);width:min(92vw,560px);max-height:92%;overflow:auto}
.card .row{margin-top:18px}.card p+p{margin-top:9px}.card .detail{font-size:13px;color:#b4c6d1;margin:13px 0}
#overlay[data-open="radio"]{justify-content:end;padding-right:6vw;background:linear-gradient(90deg,transparent,#06122177 58%,#061221a6)}
#radio{width:min(92vw,465px);background:linear-gradient(#172a38fa,#0b1625fa)}
#tuner{margin:17px 0 12px;padding:15px;border:5px solid #9b5940;border-radius:14px;background:#f6be75;color:#382727;box-shadow:inset 0 4px 12px #7c360888}
#strength{display:block;letter-spacing:.045em;font:700 13px monospace;color:#562d24}
#dial{width:100%;appearance:none;background:repeating-linear-gradient(90deg,#683522 0px,#683522 1px,transparent 1px,transparent 3.125%) center / 100% 45% no-repeat;height:33px;margin:5px 0;cursor:pointer}
#dial::-webkit-slider-thumb{appearance:none;background:#b12a23;width:5px;height:31px;border:1px solid #81201c;box-shadow:1px 2px 3px #5d3e24aa}
#dial::-moz-range-thumb{background:#b12a23;width:5px;height:30px}input[type=range]{accent-color:var(--amber)}
#dialNumbers{display:flex;justify-content:space-between;font:12px monospace}
#transmission,#received{background:#f5e1b6;color:#30262b;padding:17px 16px;border-radius:3px;box-shadow:0 6px 22px #030b1570;font:18px/1.4 Georgia;margin-top:16px}
#transmission.flash{background:#fff5bc;box-shadow:0 0 6px 4px #ffaf4a,0 0 24px #ffe98b82}
#transmission .kicker,#received .kicker{color:#834427;margin-bottom:6px;font-size:10px}
#radio .row{gap:7px}#radio .row button{font-size:14px}
#archive{margin-top:14px;border-top:1px solid #fff3;padding-top:12px}
#modes .on{background:#395a67;color:#adfff1;border-color:#92dace}
#list{max-height:140px;overflow:auto;display:grid;gap:5px;margin-top:9px}
#list button{text-align:left;border-radius:6px;line-height:1.5}
#list button[aria-pressed=true]{border-color:var(--teal)}
#received p{font:14px/1.4 system-ui;color:#503d30}#received img{width:100%;max-height:28vh;object-fit:contain;display:block;margin:10px auto}
#trace{height:54px;display:flex;gap:2px;align-items:end;margin-top:9px}#trace i{flex:1;min-width:1px;background:#3a6772;border-radius:2px}
#chart{width:min(94vw,730px)}
#sketch{text-align:center}#sketch svg{max-height:143px;max-width:200px}
#chartBody{display:grid;grid-template-columns:1.2fr 1fr;align-items:center;gap:18px}#chart svg{width:100%;max-height:55vh;height:auto}#chart p{font-size:15px}
#settings label{font-size:14px;display:flex;gap:15px;justify-content:space-between;margin-top:11px}#settings label input{width:47%}
#actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}
#note{font-family:Georgia,serif;background:#f2dfb7;border-radius:4px;color:#302222;box-shadow:0 20px 90px #0508128c;transform:rotate(-.65deg)}
#note p{font-size:21px;color:#3a2b2a}#note .kicker,#note .detail{color:#87442c}#autograph{display:flex;gap:17px;align-items:center;margin-top:10px}#sign{font:italic 27px/1.5 Georgia}
#hold{position:absolute;inset:0;pointer-events:none}
#paper{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%) rotate(-3deg);width:min(44vw,355px);height:min(41vh,285px);border-radius:2px;color:#743820;background:#ebcea285;border:1px solid #ffdb91aa;box-shadow:0 12px 44px #26141755;display:grid;place-items:center}
#mark{text-align:center;font:700 15px/1.3 Georgia;letter-spacing:.17em}#mark svg{height:min(18vh,90px);display:block;margin:0 auto 12px}
#edge{position:absolute;bottom:7%;font:600 10px/1.4 monospace;letter-spacing:.19em;color:#5d4028}
#touch{display:none;position:absolute;bottom:12px;left:12px;right:12px;gap:6px}#touch button{padding:12px 15px;touch-action:none}
@media(max-width:970px){#keys{font-size:11px;line-height:1.9}#buttons button{font-size:12px;padding:8px 9px}#hud footer{bottom:2vh}}
@media(max-width:800px){#start main{width:min(73%,400px)}#start{background:linear-gradient(90deg,#03121af5,#061421cc,transparent)}#tip{font-size:12px}#keys{font-size:12px}#status{font-size:10px}#chartBody{grid-template-columns:1fr}#chart svg{max-height:32vh}#overlay[data-open="radio"]{justify-content:center;padding:0}#start .row{margin-top:10px}#cue{font-size:16px}#prompt{bottom:20%}#hud footer{bottom:14px}#keys kbd{font-size:10px}#hud header{gap:9px}}
@media(max-width:560px){#start{background:linear-gradient(0deg,#071623fa 0%,#061522cf 35%,#07152325 77%,#091627cf)}#start main{width:100%;margin-top:auto}#start footer{font-size:11px}#start footer small{font-size:11px}#start h1{font-size:43px}#start p{font-size:16px}#start .byline{font-size:18px;margin-bottom:10px}#start button{font-size:14px;padding:11px 14px}#finder{bottom:19%;width:max-content;max-width:92%}#finder.above{bottom:29%}#buttons button{padding:8px 9px;font-size:12px}#start #logo{font-size:23px}#cue{bottom:30%}#hud footer{justify-content:end}#hud h3{font-size:19px}#keys{display:none}#sceneName{font-size:10px}#status{max-width:31vw}#tip{max-width:90vw}}
@media(pointer:coarse){#finder{bottom:151px}#finder.above{bottom:191px}#keys{display:none}#touch{display:flex;justify-content:center}#hud footer{justify-content:center;bottom:67px}#prompt{bottom:134px}#cue{bottom:190px}}
@media(max-height:510px){#hud header{top:10px}#finder,#finder.above{bottom:auto;top:9px;left:auto;right:8px;transform:none;font-size:10px;padding:4px}#status{display:none}#task{max-width:58vw}#hud h3{font-size:18px}#keys,#sceneName{display:none}#cue{font-size:15px;bottom:50%;max-width:70vw}#prompt{bottom:25%}#touch{justify-content:start}#hud footer{bottom:8px;justify-content:end}#tip{font-size:12px}#start{padding:18px}#start main{padding:6px 0}#start h1{font-size:38px;margin:4px 0}#start p{font-size:14px}#start .byline{font-size:16px;margin-bottom:6px}#start footer,#start small{font-size:11px}#start .row{margin:9px 0}#start button{padding:8px 15px}}
</style>
<div id="game">
  <canvas tabindex="0" aria-label="First-person view from the postal boat Moth"></canvas>
  <div id="hud" hidden>
    <header>
      <div id="task"><span class="kicker" id="sceneName"></span><h3 id="goal"></h3><span id="tip"></span></div>
      <span id="status"></span>
    </header>
    <div id="reticle"></div>
    <div id="original" hidden role="status"></div><div id="notice" aria-live="polite" hidden></div>
    <div id="hold" hidden><div id="paper"><div id="mark"></div><div id="edge">WEST MILL · RAG PAPER</div></div></div>
    <div id="cue" hidden aria-live="polite"></div>
    <div id="finder" hidden><span id="pilot"></span><span id="finderText"></span><div id="levelBar"><div id="needle"></div></div></div>
    <button id="prompt" class="primary"></button>
    <footer><div id="keys"></div><div class="row" id="buttons"><button id="bow">B · Deck</button><button id="lamp" hidden>L · Light</button><button id="chartBtn">Chart</button><button id="air">Radio</button><button id="soundState">Audio</button><button id="pause">Menu</button></div></footer>
    <div id="touch"><button data-move="a" aria-label="Left">←</button><button data-move="w" aria-label="Forward">↑</button><button data-move="s" aria-label="Back">↓</button><button data-move="d" aria-label="Right">→</button><button data-move=" " aria-label="Brake">■</button><button id="hintBtn">Help</button></div>
  </div>
  <div id="start">
    <header><div id="logo"><svg viewBox="0 0 55 42" fill="none" stroke="#ffdd97" stroke-width="2"><path d="M2 24h10m-5-7h9m-9 14h6"/><g transform="rotate(-13,32,23)"><rect x="16" y="10" width="34" height="24" rx="3"/><path d="m17 11 16 14 16-14M17 34l12-12m20 12L37 22"/></g><path fill="#94e7da" stroke="none" d="M11 0l1.7 6.2L18 8l-5.3 1.7L11 16 9 10 3 8l6-2z"/></svg>Night Mail</div>
    <button id="back" hidden>Back to book</button></header>
    <main>
      <span class="kicker" id="introDate"></span>
      <h1>The Last Sheet</h1>
      <div class="byline" id="city"></div>
      <p id="intro"></p>
      <div class="row"><button class="primary big" id="board">Board with sound</button><button id="silent">Play silently</button></div>
      <small id="checkHint">Listen for two bells. Use M to check the sound.</small>
      <small id="resumeInfo"></small>
    </main>
    <footer><small id="mouseHint">Move the mouse to look • Esc releases it • WASD moves</small><small>Fictional river · Local playtest</small></footer>
  </div>
  <div id="overlay" hidden>
    <section class="card" id="radio" hidden>
      <span class="kicker">Cabin radio · Moth</span>
      <h2 id="radioTitle">Find the mill</h2>
      <div id="modes" class="row"><button id="storyTab">Story channel</button><button id="shelfTab">Night Watch</button></div>
      <div id="story">
        <div id="tuner"><output id="strength"></output><input id="dial" type="range" min="0" max="100" step="1" aria-label="Story radio dial"><div id="dialNumbers"><span>0</span><span>25</span><span>50</span><span>75</span><span>100</span></div></div>
        <p id="tuneHelp"></p>
        <div id="transmission" hidden><span class="kicker">West Mill · fictional radiogram</span><span id="line"></span></div>
        <p id="mast"></p><div class="row"><button id="seek" class="primary">Seek slowly</button><button id="repeat">Replay signal</button></div>
      </div>
      <div id="archive" hidden><p id="provenance"></p><div id="list"></div><div id="received" hidden></div></div>
      <div class="row"><button id="leaveRadio">Back aboard</button></div>
    </section>
    <section class="card" id="settings" hidden>
      <span class="kicker" id="pausedTag"></span>
      <h2 id="pausedTitle">At rest</h2>
      <p id="current"></p>
      <div class="row"><button class="primary" id="resume">Continue</button><button id="free">Free cursor</button><button id="test">Test sound</button><button id="mute">Mute</button></div>
      <label>Master volume<input id="volume" type="range" min="0" max="100" step="1" value="74"></label>
      <label>Look speed<input id="sensitivity" type="range" min="20" max="180" step="5" value="90"></label>
      <p id="audioInfo" class="detail" aria-live="polite"></p>
      <p id="measured" class="detail"></p>
      <p id="controls"></p>
      <div id="actions"><button id="reset">Restart crossing</button><button id="exit">Back to book</button></div>
      <p id="save" class="detail"></p>
    </section>
    <section class="card" id="chart" hidden>
      <span class="kicker" id="chartTag"></span>
      <h2>River chart</h2>
      <div id="chartBody"><div id="map"></div><div><h3 id="mapGoal"></h3><p id="mapClue"></p><div id="sketch" hidden></div><p class="detail" id="skyInfo"></p><p class="detail" id="things"></p></div></div>
      <div class="row"><button id="mapBack" class="primary">Back aboard</button><button id="face">Face the route</button><button id="stars">Stargaze on deck</button></div>
    </section>
    <article class="card" id="note" hidden>
      <span class="kicker" id="postmark"></span><h2 id="noteTitle"></h2><p id="letter"></p><p id="print"></p>
      <div id="autograph"><div id="sign"></div><svg viewBox="0 0 74 76" width="59" height="55" fill="#863f28" opacity=".84" aria-hidden="true"><g transform="rotate(15 37 38)"><ellipse cx="11" cy="35" rx="7" ry="11" transform="rotate(-23 11 35)"/><ellipse cx="26" cy="18" rx="8" ry="12"/><ellipse cx="46" cy="18" rx="8" ry="12"/><ellipse cx="62" cy="34" rx="7" ry="11" transform="rotate(23 62 34)"/><path d="M19 49Q35 19 51 47Q72 76 43 67Q37 64 29 67Q3 73 19 49Z"/></g></svg></div><div id="stamp" class="detail"></div>
      <div class="row"><button id="stay">Stay aboard</button><button id="again">Sail again</button><button id="done">Finish</button></div>
    </article>
  </div>
</div>`
  const $ = (id) => shadow.getElementById(id)
  const write = (id, s) => {
    const elem = $(id)
    if (elem.textContent !== s) elem.textContent = s
  }
  const show = (id, yes) => {
    $(id).hidden = !yes
  }
  return { $, shadow, canvas: shadow.querySelector('canvas'), write, show }
}

export function watermark(i) {
  const glyph = i
    ? '<path d="M50 3L21 36H34L12 61H27L6 84H43V96H57V84H94L73 61H88L66 36H79Z"/>'
    : '<path d="M50 2L62 35L98 36L70 57L80 93L50 72L20 93L30 57L2 36L38 35Z"/>'
  return (
    '<svg viewBox="0 0 100 100" fill="currentColor" aria-hidden="true">' +
    glyph +
    '</svg>' +
    names[i].toUpperCase() +
    ' LANDING'
  )
}
