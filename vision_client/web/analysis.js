import './analysis.css';
import {scoreText, whiteShare} from './analysis_math.js';

const $ = id => document.getElementById(id);
const official = $('board');
if (official && $('token') && $('connection')) init();

function makeBar(label) {
  const box = document.createElement('div');
  box.className = 'mc-eval-track mc-unknown';
  box.setAttribute('role','img');
  box.setAttribute('aria-label', label + ': sin evaluación');
  box.innerHTML = '<div class="mc-eval-white"></div><div class="mc-eval-half"></div><span class="mc-eval-value">—</span>';
  return box;
}

function setBar(bar,e) {
  const text = scoreText(e), share = whiteShare(e);
  bar.querySelector('.mc-eval-white').style.height = share+'%';
  const value = bar.querySelector('.mc-eval-value');
  value.textContent = text; value.classList.toggle('mc-black',share < 50);
  bar.classList.toggle('mc-unknown',!e);
  bar.setAttribute('aria-label','Evaluación desde blancas: '+text);
  bar.title = 'Evaluación Stockfish: '+text+' (positiva = blancas; negativa = negras)';
}
function drawBoard(target,p) {
  if (!p) { target.replaceChildren(); return; }
  const position = p.fen.split(' ')[0].replace(/[1-8]/g,n=>'.'.repeat(+n)).replaceAll('/','');
  const last = p.uci ? [p.uci.slice(0,2),p.uci.slice(2,4)] : [];
  const frag=document.createDocumentFragment();
  for (let i=0;i<64;i++){
    const file='abcdefgh'[i%8], rank=8-Math.floor(i/8), name=file+rank, piece=position[i];
    const sq=document.createElement('div');
    sq.className='square '+((i%8+Math.floor(i/8))%2?'dark':'light')+(last.includes(name)?' last-move':'');
    if(piece && piece!=='.'){
      const img=document.createElement('img');img.className='piece';img.alt='';img.draggable=false;
      img.src='/pieces/'+(piece===piece.toUpperCase()?'w':'b')+piece.toLowerCase()+'.svg';sq.append(img);
    }
    if(i%8===0){const t=document.createElement('span');t.className='coord rank';t.textContent=rank;sq.append(t);}
    if(i>=56){const t=document.createElement('span');t.className='coord file';t.textContent=file;sq.append(t);}
    frag.append(sq);
  }
  target.replaceChildren(frag);
}
function positionLabel(p){
  if (!p || p.ply===0) return 'Posición inicial';
  return Math.ceil(p.ply/2)+(p.ply%2?'. ':'... ')+p.san;
}

function init(){
  const liveBar=makeBar('Evaluación en vivo'), wrap=document.createElement('div');
  wrap.className='mc-eval-wrap mc-no-bar'; liveBar.hidden=true;
  official.before(wrap);wrap.append(liveBar,official);
  const controls=document.createElement('div');
  controls.className='mc-live-controls';
  controls.innerHTML='<label class="mc-live-toggle"><input type="checkbox" id="mc-live"> Evaluación en vivo</label><button type="button" class="small-button" id="mc-review">Revisar partida</button>';
  const note=document.createElement('p');note.className='mc-live-note';note.textContent='Conecta con el servidor para activar el análisis.';
  const anchor=$('turn') || wrap;anchor.after(controls,note);
  const review=document.createElement('section');review.className='panel mc-analysis';review.hidden=true;
  review.innerHTML=`
    <div class="mc-analysis-head"><h2>Análisis de partida</h2><button class="small-button" type="button" id="mc-close">Cerrar revisión</button></div>
    <div class="mc-analysis-grid">
      <div>
        <div class="mc-eval-wrap"><div id="mc-review-bar"></div><div id="mc-replay" class="mc-replay-board" aria-label="Tablero de revisión, independiente de la partida"></div></div>
        <div class="mc-move-control" aria-label="Navegar por el historial">
          <button type="button" id="mc-first" title="Inicio" aria-label="Primera posición">⏮</button>
          <button type="button" id="mc-prev" title="Anterior" aria-label="Jugada anterior">◀</button>
          <button type="button" id="mc-next" title="Siguiente" aria-label="Jugada siguiente">▶</button>
          <button type="button" id="mc-last" title="Final" aria-label="Última posición">⏭</button>
        </div>
        <select id="mc-history" class="mc-history-select" aria-label="Seleccionar jugada"></select>
        <p id="mc-replay-caption" class="mc-replay-caption"></p>
        <p class="hint muted">Esta vista no mueve piezas ni modifica el historial oficial.</p>
      </div>
      <div>
        <p id="mc-score" class="mc-analysis-score">—</p>
        <p id="mc-score-note" class="mc-analysis-score-note">Evaluación desde la perspectiva de las blancas.</p>
        <div class="mc-line"><strong id="mc-best">Mejor jugada</strong><span id="mc-pv">Sin análisis</span></div>
        <div class="mc-analysis-actions"><button type="button" id="mc-full" class="primary">Analizar partida</button><button type="button" id="mc-retry">Reintentar posición</button></div>
        <progress class="mc-progress" id="mc-progress" value="0" max="1"></progress>
        <p id="mc-status" class="mc-analysis-status" role="status">Conecta con el servidor.</p>
        <h3>Evaluación por jugada</h3>
        <svg id="mc-chart" class="mc-eval-chart" viewBox="0 0 400 112" role="img" aria-label="Gráfico de evaluación del historial confirmado"></svg>
        <p class="hint muted">Valores positivos: ventaja blanca. Negativos: ventaja negra. M: mate calculado. El gráfico representa la ventaja, no una probabilidad de ganar.</p>
      </div>
    </div>`;
  const layout=document.querySelector('.layout');
  if (layout) layout.after(review); else document.querySelector('main').append(review);
  const reviewBar=makeBar('Evaluación histórica');$('mc-review-bar').replaceWith(reviewBar);
  const live=$('mc-live'), replay=$('mc-replay'), hist=$('mc-history'), chart=$('mc-chart');
  let state=null, positions=[], key='', selected=0, results=new Map(), failures=new Map();
  let refreshing=false, evaluating=false, scan=false, tokenSeen='', modeSeen='', detail='', lastRendered='';
  live.checked=false;
  async function request(path,token){
    const c=new AbortController();const timeout=setTimeout(()=>c.abort(),18000);
    try{
      const r=await fetch('/api/'+path,{headers:{'X-Magic-Token':token},signal:c.signal,cache:'no-store'});
      const data=await r.json();if(!r.ok){const e=new Error(data.detail||r.status);e.code=r.status;throw e;}return data;
    }finally{clearTimeout(timeout);}
  }
  const allowed=()=>!!state&&(state.mode==='engine'||state.mode==='local'||!!state.outcome);
  const stateKey=s=>JSON.stringify([s.revision,s.mode,s.match,s.moves,s.outcome]);
  const validPly=i=>Number.isInteger(i)&&i>=0&&i<positions.length;
  const lastPly=()=>Math.max(0,positions.length-1);
  function reset(){
    state=null;positions=[];key='';selected=0;results.clear();failures.clear();scan=false;modeSeen='';detail='';lastRendered='';hist.replaceChildren();replay.replaceChildren();
  }
  function chartDraw(){
    const NS='http://www.w3.org/2000/svg', make=(type,attrs)=>{
      const el=document.createElementNS(NS,type);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);return el;
    };
    chart.replaceChildren();chart.append(make('line',{x1:10,x2:390,y1:56,y2:56,stroke:'#777','stroke-dasharray':'4 4'}));
    let segment=[];
    const x=i=>10+380*i/Math.max(1,lastPly()), y=e=>8+96*(1-whiteShare(e)/100);
    function flush(){
      if(segment.length>1)chart.append(make('polyline',{points:segment.join(' '),fill:'none',stroke:'#c2dba7','stroke-width':2,'stroke-linejoin':'round'}));
      segment=[];
    }
    for(let i=0;i<positions.length;i++){
      const e=results.get(i);
      if(e){segment.push(x(i)+','+y(e));}
      else flush();
    }flush();
    chart.append(make('line',{x1:x(selected),x2:x(selected),y1:6,y2:106,stroke:'#e0bd72','stroke-width':1.5}));
    for(const [i,e] of results) if(validPly(i)) chart.append(make('circle',{cx:x(i),cy:y(e),r:i===selected?3.5:2,fill:i===selected?'#e0bd72':'#c2dba7'}));
  }
  function render(){
    const can=allowed(), final=lastPly(), on=can&&live.checked&&positions.length>0;
    live.disabled=!can; liveBar.hidden=!on; wrap.classList.toggle('mc-no-bar',!on);
    setBar(liveBar,on?results.get(final):null);
    note.textContent=!state?'Conecta con el servidor para activar el análisis.':!can?'Motor desactivado durante partidas remotas en curso.':on?(results.has(final)?'Evaluación Stockfish · '+scoreText(results.get(final))+' · posición confirmada':failures.get(final)||'Calculando posición confirmada…'):'Evaluación en vivo desactivada.';
    if(review.hidden)return;
    $('mc-first').disabled=$('mc-prev').disabled=!positions.length||selected===0;
    $('mc-next').disabled=$('mc-last').disabled=!positions.length||selected===final;
    hist.disabled=!positions.length;hist.value=String(selected);
    $('mc-full').disabled=!can||!positions.length;$('mc-full').textContent=scan?'Detener análisis':'Analizar partida';
    $('mc-retry').disabled=!can||!positions.length||evaluating;
    const p=positions[selected], e=can?results.get(selected):null;
    const renderKey=JSON.stringify(p||null);if(renderKey!==lastRendered){drawBoard(replay,p);lastRendered=renderKey;}
    setBar(reviewBar,e);$('mc-score').textContent=scoreText(e);
    $('mc-replay-caption').textContent=p?positionLabel(p)+' · '+selected+'/'+final+' medias jugadas':'Sin posiciones';
    $('mc-score-note').textContent=e?.depth?'Profundidad '+e.depth+' · análisis rápido desde blancas':e?.terminal?'Resultado final':'Evaluación desde la perspectiva de las blancas.';
    $('mc-best').textContent=e?.best?'Mejor jugada: '+e.best:'Mejor jugada';
    $('mc-pv').textContent=!can?'Disponible después de finalizar la partida remota.':e?.line|| (e?.terminal?'Partida terminada.':'Sin análisis de esta posición');
    $('mc-progress').max=Math.max(1,positions.length);$('mc-progress').value=can?results.size:0;
    $('mc-status').textContent=!can?'Revisión sin asistencia del motor.':failures.get(selected)||detail||(scan?'Analizando partida…':results.size+' de '+positions.length+' posiciones analizadas');
    chartDraw();
  }
  async function refresh(){
    if(refreshing)return;
    const token=$('token').value;
    if(!$('connection').classList.contains('online')||!token){if(state){reset();render();}return;}
    if(tokenSeen!==token){tokenSeen=token;reset();}
    refreshing=true;
    try{
      const s=await request('state',token);const next=stateKey(s);
      if(next!==key){
        const h=await request('analysis/history?revision='+s.revision,token);
        if(h.revision!==s.revision||$('token').value!==token)return;
        const old=state, follow=!positions.length||selected===lastPly();
        const compatible=old&&old.mode===s.mode&&JSON.stringify(old.match)===JSON.stringify(s.match)&&old.moves.length<=s.moves.length&&old.moves.every((m,i)=>m===s.moves[i])&&!(old.moves.length===0&&s.moves.length===0&&old.revision!==s.revision);
        if(!compatible){results.clear();scan=false;selected=0;}
        failures.clear();detail='';state=s;positions=h.positions;key=next;
        if(modeSeen!==s.mode){live.checked=s.mode==='engine';modeSeen=s.mode;}
        if(!allowed()){results.clear();scan=false;}
        selected=follow?lastPly():Math.min(selected,lastPly());
        hist.replaceChildren(...positions.map(p=>new Option(positionLabel(p),String(p.ply))));
        render();
      }
    }catch(e){if(e.code!==409){detail='No se pudo actualizar el análisis: '+e.message;render();if(!state)note.textContent=detail;}}
    finally{refreshing=false;runNext();}
  }
  async function runNext(){
    if(evaluating||refreshing||!allowed()||!positions.length)return;
    const candidates=[];
    if(live.checked)candidates.push(lastPly());
    if(!review.hidden)candidates.push(selected);
    if(scan) for(let i=0;i<positions.length;i++)candidates.push(i);
    const ply=candidates.find(i=>validPly(i)&&!results.has(i)&&!failures.has(i));
    if(ply===undefined){if(scan){scan=false;detail=failures.size?'Análisis parcial: '+failures.size+' errores.':'Análisis completado.';render();}return;}
    const currentKey=key, revision=state.revision, token=tokenSeen;
    evaluating=true;detail='Stockfish: evaluando '+positionLabel(positions[ply])+'…';render();
    try{
      const e=await request('analysis/evaluate?revision='+revision+'&ply='+ply,token);
      if(key===currentKey&&e.revision===revision&&e.ply===ply&&allowed()&&$('token').value===token){results.set(ply,e);detail='';}
    }catch(e){
      if(key===currentKey){
        if(e.code===409||e.code===429){detail='Esperando actualización de la partida…';}
        else {failures.set(ply,e.message);scan=false;detail='Análisis detenido: '+e.message;}
      }
    }finally{evaluating=false;render();}
  }
  function go(i){selected=Math.max(0,Math.min(lastPly(),i));render();runNext();}
  $('mc-review').onclick=()=>{review.hidden=false;go(lastPly());review.scrollIntoView({behavior:'smooth',block:'start'});};
  $('mc-close').onclick=()=>{review.hidden=true;scan=false;};
  $('mc-first').onclick=()=>go(0);$('mc-prev').onclick=()=>go(selected-1);
  $('mc-next').onclick=()=>go(selected+1);$('mc-last').onclick=()=>go(lastPly());
  hist.onchange=()=>go(Number(hist.value));
  live.onchange=()=>{if(live.checked){failures.delete(lastPly());detail='';}render();runNext();};
  $('mc-full').onclick=()=>{scan=!scan;if(scan){failures.clear();detail='Analizando partida…';}else detail='Análisis pausado.';render();runNext();};
  $('mc-retry').onclick=()=>{failures.delete(selected);detail='';render();runNext();};
  chart.onclick=e=>{const r=chart.getBoundingClientRect();go(Math.round(((e.clientX-r.left)/r.width*400-10)/380*lastPly()));};
  live.disabled=true;render();refresh();setInterval(refresh,1100);
}
