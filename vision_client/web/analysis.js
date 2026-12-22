import {initArchive} from './archive.js';
import './analysis.css';
import {scoreText, whiteShare, grades, reviewSummary} from './analysis_math.js';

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
function drawBoard(target,p,flipped=false,arrows=[]) {
  if (!p) { target.replaceChildren(); return; }
  const position = p.fen.split(' ')[0].replace(/[1-8]/g,n=>'.'.repeat(+n)).replaceAll('/','');
  const last = p.uci ? [p.uci.slice(0,2),p.uci.slice(2,4)] : [];
  const frag=document.createDocumentFragment();
  for (let i=0;i<64;i++){
    const idx=flipped?63-i:i;const file='abcdefgh'[idx%8], rank=8-Math.floor(idx/8), name=file+rank, piece=position[idx];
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
  if(arrows.length){
    const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 8 8');svg.classList.add('mc-arrows');svg.setAttribute('aria-hidden','true');
    const point=s=>{let x='abcdefgh'.indexOf(s[0]),y=8-Number(s[1]);return flipped?[7-x+.5,7-y+.5]:[x+.5,y+.5];};
    for(const a of arrows){
      if(!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(a.uci||''))continue;
      let [x,y]=point(a.uci.slice(0,2)),[xx,yy]=point(a.uci.slice(2,4)),dx=xx-x,dy=yy-y,len=Math.hypot(dx,dy);if(!len)continue;
      dx/=len;dy/=len;const line=document.createElementNS(ns,'path');line.setAttribute('d',`M ${x} ${y} L ${xx-dx*.29} ${yy-dy*.29}`);line.setAttribute('stroke',a.color);line.setAttribute('stroke-width','.15');line.setAttribute('stroke-linecap','round');line.setAttribute('fill','none');svg.append(line);
      const head=document.createElementNS(ns,'path');head.setAttribute('d',`M ${xx} ${yy} L ${xx-dx*.4-dy*.19} ${yy-dy*.4+dx*.19} L ${xx-dx*.4+dy*.19} ${yy-dy*.4-dx*.19} Z`);head.setAttribute('fill',a.color);svg.append(head);
    }target.append(svg);
  }
}
function positionLabel(p){
  if (!p || p.ply===0) return 'Posición inicial';
  const fields=p.fen.split(' ');
  return (fields[1]==='b'?fields[5]+'. ':(Number(fields[5])-1)+'... ')+p.san;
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
    <div class="mc-analysis-head"><div><div class="mc-kicker">MAGIC CHESS / ESTUDIO</div><h2>Laboratorio de partidas</h2></div><div class="mc-head-actions"><button class="small-button" type="button" id="mc-export">Exportar revisión CSV</button><button class="small-button" type="button" id="mc-close">Cerrar revisión</button></div></div>
    <div id="mc-summary" class="mc-summary"></div>
    <div class="mc-analysis-grid">
      <div>
        <div class="mc-eval-wrap"><div id="mc-review-bar"></div><div id="mc-replay" class="mc-replay-board" aria-label="Tablero de revisión, independiente de la partida"></div></div>
        <div class="mc-replay-toolbar"><button type="button" class="small-button" id="mc-flip">Girar tablero</button><label><input id="mc-before" type="checkbox"> Comparar antes de la jugada</label></div>
        <div id="mc-branch" hidden class="mc-branch"><strong id="mc-branch-label"></strong><button id="mc-branch-prev" type="button">◀</button><button id="mc-branch-next" type="button">▶</button><button id="mc-branch-close" type="button">Volver a partida</button></div>
        <div class="mc-move-control" aria-label="Navegar por el historial">
          <button type="button" id="mc-first" title="Inicio" aria-label="Primera posición">⏮</button>
          <button type="button" id="mc-prev" title="Anterior" aria-label="Jugada anterior">◀</button>
          <button type="button" id="mc-next" title="Siguiente" aria-label="Jugada siguiente">▶</button>
          <button type="button" id="mc-last" title="Final" aria-label="Última posición">⏭</button>
        </div>
        <select id="mc-history" class="mc-history-select" aria-label="Seleccionar jugada"></select>
        <p id="mc-replay-caption" class="mc-replay-caption"></p>
        <div class="mc-legend"><span><i style="background:#63c9ad"></i> Recomendación</span><span><i style="background:#e8b66d"></i> Jugada real (comparación)</span></div>
        <p class="hint muted">Esta vista no mueve piezas ni modifica el historial oficial. Usa ← y → dentro del estudio.</p>
      </div>
      <div>
        <div class="mc-score-row"><p id="mc-score" class="mc-analysis-score">—</p><span id="mc-grade" class="mc-grade">Sin clasificar</span></div>
        <p id="mc-coach" class="mc-coach">Selecciona una jugada para compararla con el motor.</p>
        <p id="mc-score-note" class="mc-analysis-score-note">Evaluación desde la perspectiva de las blancas.</p>
        <div class="mc-line"><strong id="mc-best">Mejor jugada</strong><span id="mc-pv">Sin análisis</span></div>
        <div id="mc-lines" class="mc-lines"></div>
        <label class="mc-quality">Profundidad del estudio<select id="mc-quality"><option value="fast">Rápida · 0,35 s/posición</option><option value="deep">Detallada · 1,25 s/posición</option></select></label>
        <div class="mc-analysis-actions"><button type="button" id="mc-full" class="primary">Analizar partida</button><button type="button" id="mc-retry">Reintentar posición</button><button type="button" id="mc-critical">Siguiente error</button></div>
        <progress class="mc-progress" id="mc-progress" value="0" max="1"></progress>
        <p id="mc-status" class="mc-analysis-status" role="status">Conecta con el servidor.</p>
        <h3>Evaluación por jugada</h3>
        <svg id="mc-chart" class="mc-eval-chart" viewBox="0 0 400 112" role="img" aria-label="Gráfico de evaluación del historial confirmado"></svg>
        <p class="hint muted">La gráfica representa la ventaja de blancas. Los puntos de calidad se estiman con Stockfish, no son una puntuación oficial de otra plataforma.</p>
        <div class="mc-list-head"><h3>Historial evaluado</h3><span id="mc-reviewed-count" class="tag"></span></div><div id="mc-move-list" class="mc-move-list" aria-label="Jugadas evaluadas"></div>
      </div>
    </div>`;
  const layout=document.querySelector('.layout');
  if (layout) layout.after(review); else document.querySelector('main').append(review);
  const reviewBar=makeBar('Evaluación histórica');$('mc-review-bar').replaceWith(reviewBar);
  const live=$('mc-live'), replay=$('mc-replay'), hist=$('mc-history'), chart=$('mc-chart');
  let state=null, positions=[], key='', selected=0, results=new Map(), failures=new Map();
  let refreshing=false, evaluating=false, scan=false, tokenSeen='', modeSeen='', detail='', lastRendered='',quality='fast',flipped=false,branch=null;
  let archive=null, navigation=0;
  live.checked=false;
  async function request(path,token){
    const c=new AbortController();const timeout=setTimeout(()=>c.abort(),18000);
    try{
      const r=await fetch('/api/'+path,{headers:{'X-Magic-Token':token},signal:c.signal,cache:'no-store'});
      const data=await r.json();if(!r.ok){const e=new Error(data.detail||r.status);e.code=r.status;throw e;}return data;
    }finally{clearTimeout(timeout);}
  }
  const allowed=()=>archive?archive.allowed:!!state&&(state.mode==='engine'||state.mode==='local'||!!state.outcome);
  const stateKey=s=>JSON.stringify([s.revision,s.mode,s.match,s.moves,s.outcome]);
  const validPly=i=>Number.isInteger(i)&&i>=0&&i<positions.length;
  const lastPly=()=>Math.max(0,positions.length-1);
  function reset(){
    state=null;positions=[];key='';selected=0;results.clear();failures.clear();scan=false;modeSeen='';detail='';lastRendered='';branch=null;hist.replaceChildren();replay.replaceChildren();
  }
  function chartDraw(summary){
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
    for(const [i,e] of results) if(validPly(i)) chart.append(make('circle',{cx:x(i),cy:y(e),r:i===selected?4:2.6,fill:i===selected?'#e0bd72':summary.moves.get(i)?.grade.color||'#c2dba7'}));
  }
  function render(){
    const can=allowed(), final=lastPly(), on=can&&live.checked&&positions.length>0;
    live.disabled=!!archive||!can; liveBar.hidden=!on; wrap.classList.toggle('mc-no-bar',!on);
    setBar(liveBar,on?results.get(final):null);
    note.textContent=archive?'Revisión independiente abierta. La partida actual sigue intacta.':!state?'Conecta con el servidor para activar el análisis.':!can?'Motor desactivado durante partidas remotas en curso.':on?(results.has(final)?'Evaluación Stockfish · '+scoreText(results.get(final))+' · posición confirmada':failures.get(final)||'Calculando posición confirmada…'):'Evaluación en vivo desactivada.';
    if(review.hidden)return;
    $('mc-first').disabled=$('mc-prev').disabled=!positions.length||selected===0;
    $('mc-next').disabled=$('mc-last').disabled=!positions.length||selected===final;
    hist.disabled=!positions.length;hist.value=String(selected);
    $('mc-full').disabled=!can||!positions.length;$('mc-full').textContent=scan?'Detener análisis':'Analizar partida';
    $('mc-retry').disabled=!can||!positions.length||evaluating;
    const p=positions[selected], e=can?results.get(selected):null, before=selected>0?positions[selected-1]:null;
    const summary=reviewSummary(positions,can?results:new Map()), judgment=summary.moves.get(selected), compare=$('mc-before').checked&&!!before;
    const source=compare?results.get(selected-1):e, shown=branch?branch.items[branch.index]:compare?before:p;
    // In compare mode arrows originate on the actual pre-move position.
    const arrows=branch?[]:compare?[{uci:p.uci,color:'#e8b66d'},...(source?.best_uci&&source.best_uci!==p.uci?[{uci:source.best_uci,color:'#63c9ad'}]:[])]:[{uci:e?.best_uci,color:'#63c9ad'}];
    const renderKey=JSON.stringify([shown,flipped,arrows]);if(renderKey!==lastRendered){drawBoard(replay,shown,flipped,arrows);lastRendered=renderKey;}
    setBar(reviewBar,branch?null:source);$('mc-score').textContent=scoreText(e);
    $('mc-replay-caption').textContent=branch?'VARIANTE · '+(branch.index+1)+'/'+branch.items.length+' · '+(shown.san||'posición inicial'):p?positionLabel(p)+' · '+selected+'/'+final+' medias jugadas'+(compare?' · antes de la jugada':''):'Sin posiciones';
    $('mc-before').disabled=!before||!!branch||!can;
    $('mc-branch').hidden=!branch;
    if(branch){$('mc-branch-label').textContent='Variante simulada';$('mc-branch-prev').disabled=branch.index===0;$('mc-branch-next').disabled=branch.index===branch.items.length-1;}
    $('mc-score-note').textContent=e?.depth?'Profundidad '+e.depth+' · '+(quality==='deep'?'detallado':'rápido')+' · perspectiva blanca':e?.terminal?'Resultado final':'Evaluación desde la perspectiva de las blancas.';
    $('mc-best').textContent=source?.best?'Recomendación: '+source.best:'Mejor jugada';
    $('mc-pv').textContent=!can?'Disponible después de finalizar la partida remota.':source?.line|| (source?.terminal?'Partida terminada.':'Sin análisis de esta posición');
    $('mc-grade').textContent=judgment?judgment.grade.symbol+' '+judgment.grade.name:'Sin clasificar';
    $('mc-grade').style.color=judgment?.grade.color||'';
    $('mc-coach').textContent=judgment?(judgment.grade.id==='best'?'Coincide con la primera opción del motor.':('Jugaste '+p.san+' · mejor alternativa: '+(judgment.best||'—')+' · pérdida estimada: '+judgment.loss.toFixed(1)+' puntos de expectativa.')):selected===0?'Posición inicial. Consulta las alternativas del motor.':!can?'Análisis desactivado durante partida remota.':'Analizando posición anterior y posterior…';
    $('mc-critical').disabled=!can||![...summary.moves.values()].some(j=>j.grade.id==='mistake'||j.grade.id==='blunder'||j.grade.id==='inaccuracy');
    $('mc-export').disabled=!can||!summary.moves.size;
    drawSummary(summary);
    drawMoveList(summary);
    drawLines(source,compare?before:p,can);
    $('mc-progress').max=Math.max(1,positions.length);$('mc-progress').value=can?results.size:0;
    $('mc-status').textContent=!can?'Revisión sin asistencia del motor.':failures.get(selected)||detail||(scan?'Analizando partida…':results.size+' de '+positions.length+' posiciones analizadas');
    chartDraw(summary);
  }
  const elt=(tag,cls,txt)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;};
  let summaryKey='',listKey='',lineKey='';
  function drawSummary(summary){
    const k=JSON.stringify([summary.sides,positions.length]);if(summaryKey===k)return;summaryKey=k;
    const root=$('mc-summary');root.replaceChildren();
    for(let i=0;i<2;i++){
      const side=summary.sides[i],card=elt('div','mc-side-card');
      const heading=elt('div','mc-side-heading');heading.append(elt('span','mc-side-icon',i?'♚':'♔'),elt('strong','',i?'Negras':'Blancas'),elt('span','mc-side-n',side.n+' evaluadas'));card.append(heading);
      card.append(elt('div','mc-accuracy',side.n?side.accuracy.toFixed(1)+'%':'—'),elt('small','muted','Índice orientativo del motor'));
      const track=elt('div','mc-grade-track');for(const g of grades){const b=elt('div');b.style.background=g.color;b.style.flex=String(side.counts[g.id]||0);b.title=g.name+': '+(side.counts[g.id]||0);if(side.counts[g.id])track.append(b);}card.append(track);
      const table=elt('div','mc-grade-grid');for(const g of grades){const t=elt('span','',g.symbol+' '+g.name+' ' +(side.counts[g.id]||0));t.style.color=g.color;table.append(t);}card.append(table);root.append(card);
    }
  }
  function drawMoveList(summary){
    $('mc-reviewed-count').textContent=summary.moves.size+'/'+lastPly()+' jugadas';
    const k=JSON.stringify([key,selected,[...summary.moves].map(([i,j])=>[i,j.grade.id])]);if(k===listKey)return;listKey=k;
    const root=$('mc-move-list'),frag=document.createDocumentFragment();
    for(let i=1;i<positions.length;i++){
      const j=summary.moves.get(i),button=elt('button','mc-move-row'+(selected===i?' mc-selected':''));button.type='button';
      button.append(elt('span','',positionLabel(positions[i])),elt('span','',j?j.grade.symbol+' '+j.grade.name:'—'));
      if(j)button.lastChild.style.color=j.grade.color;button.onclick=()=>go(i);frag.append(button);
    }
    root.replaceChildren(frag);
    if(!positions.slice(1).length)root.append(elt('p','muted','Aún no hay jugadas confirmadas.'));
    const selectedButton=root.querySelector('.mc-selected');if(selectedButton&&root.scrollHeight>root.clientHeight){const top=selectedButton.offsetTop-root.offsetTop;if(top<root.scrollTop||top+selectedButton.offsetHeight>root.scrollTop+root.clientHeight)root.scrollTop=Math.max(0,top-root.clientHeight/2);}
  }
  function drawLines(e,p,can){
    const k=JSON.stringify([e?.lines,p?.fen,can]);if(k===lineKey)return;lineKey=k;
    const root=$('mc-lines');root.replaceChildren();
    if(!can||!p||!e?.lines?.length)return;
    for(const [i,l] of e.lines.entries()){
      const b=elt('button','mc-line-option');b.type='button';
      b.append(elt('strong','',String(i+1)+'. '+scoreText(l)),elt('span','',l.line||l.best||'—'),elt('small','','Explorar'));
      b.disabled=!l.positions?.length;b.onclick=()=>{branch={items:[p,...l.positions],index:0};render();};root.append(b);
    }
  }
  async function refresh(){
    if(refreshing)return;
    const epoch=navigation;
    const token=$('token').value;
    if(!$('connection').classList.contains('online')||!token){if(state){leaveArchive();reset();render();}return;}
    if(tokenSeen!==token){tokenSeen=token;leaveArchive();reset();}
    refreshing=true;
    try{
      const s=await request('state',token);if(epoch!==navigation||token!==$('token').value)return;
      if(archive){
        const blocked=!['local','engine'].includes(s.mode)&&!s.outcome;
        if(blocked&&archive.allowed){
          archive.allowed=false;results.clear();scan=false;branch=null;render();
        }
        return;
      }
      const next=stateKey(s);
      if(next!==key){
        const h=await request('analysis/history?revision='+s.revision,token);
        if(epoch!==navigation||h.revision!==s.revision||$('token').value!==token)return;
        const old=state, follow=!positions.length||selected===lastPly();
        const compatible=old&&old.mode===s.mode&&JSON.stringify(old.match)===JSON.stringify(s.match)&&old.moves.length<=s.moves.length&&old.moves.every((m,i)=>m===s.moves[i])&&!(old.moves.length===0&&s.moves.length===0&&old.revision!==s.revision);
        if(!compatible){results.clear();scan=false;selected=0;branch=null;}
        failures.clear();detail='';state=s;positions=h.positions;key=next;
        if(modeSeen!==s.mode){live.checked=s.mode==='engine';modeSeen=s.mode;}
        if(!allowed()){results.clear();scan=false;branch=null;}
        if(follow)branch=null;selected=follow?lastPly():Math.min(selected,lastPly());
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
    if(!review.hidden){candidates.push(selected);if(selected>0)candidates.push(selected-1);}
    if(scan) for(let i=0;i<positions.length;i++)candidates.push(i);
    const ply=candidates.find(i=>validPly(i)&&!results.has(i)&&!failures.has(i));
    if(ply===undefined){if(scan){scan=false;detail=failures.size?'Análisis parcial: '+failures.size+' errores.':'Análisis completado.';render();}return;}
    const currentKey=key, revision=state.revision, token=tokenSeen, q=quality;
    evaluating=true;detail='Stockfish: evaluando '+positionLabel(positions[ply])+'…';render();
    try{
      const base=archive?'archive/'+archive.id:'analysis';
      const e=await request(base+'/evaluate?revision='+revision+'&ply='+ply+'&quality='+q,token);
      if(key===currentKey&&q===quality&&e.revision===revision&&e.ply===ply&&allowed()&&$('token').value===token){results.set(ply,e);detail='';}
    }catch(e){
      if(key===currentKey&&q===quality){
        if(archive&&[403,409].includes(e.code)){archive.allowed=false;results.clear();scan=false;branch=null;detail=e.message;}
        else if(e.code===409||e.code===429){detail='Esperando actualización de la partida…';}
        else {failures.set(ply,e.message);scan=false;detail='Análisis detenido: '+e.message;}
      }
    }finally{evaluating=false;render();}
  }
  function go(i){branch=null;selected=Math.max(0,Math.min(lastPly(),i));render();runNext();}
  function leaveArchive(){
    navigation++;
    if(archive){
      archive=null;reset();review.querySelector('h2').textContent='Laboratorio de partidas';
      live.checked=false;render();
    }
  }
  initArchive(controls,review,async id=>{
    const token=$('token').value, epoch=++navigation;
    const h=await request('archive/'+id,token);
    if(epoch!==navigation||token!==$('token').value)throw new Error('La sesión ha cambiado.');
    reset();tokenSeen=token;live.checked=false;archive={id,allowed:h.allowed};
    state={revision:h.revision};key='archive/'+id+'/'+h.revision;positions=h.positions;
    hist.replaceChildren(...positions.map(p=>new Option(positionLabel(p),String(p.ply))));
    review.querySelector('h2').textContent=h.title;
    review.hidden=false;go(lastPly());
    requestAnimationFrame(()=>review.scrollIntoView({behavior:'smooth',block:'start'}));
  });
  $('mc-review').onclick=async()=>{leaveArchive();await refresh();review.hidden=false;go(lastPly());review.scrollIntoView({behavior:'smooth',block:'start'});};
  $('mc-close').onclick=()=>{review.hidden=true;scan=false;branch=null;leaveArchive();refresh();};
  $('mc-first').onclick=()=>go(0);$('mc-prev').onclick=()=>go(selected-1);
  $('mc-next').onclick=()=>go(selected+1);$('mc-last').onclick=()=>go(lastPly());
  hist.onchange=()=>go(Number(hist.value));
  live.onchange=()=>{if(live.checked){failures.delete(lastPly());detail='';}render();runNext();};
  $('mc-full').onclick=()=>{scan=!scan;if(scan){failures.clear();detail='Analizando partida…';}else detail='Análisis pausado.';render();runNext();};
  $('mc-retry').onclick=()=>{failures.delete(selected);detail='';render();runNext();};
  chart.onclick=e=>{const r=chart.getBoundingClientRect();go(Math.round(((e.clientX-r.left)/r.width*400-10)/380*lastPly()));};
    $('mc-quality').onchange=()=>{quality=$('mc-quality').value;results.clear();failures.clear();branch=null;scan=!review.hidden;detail='';render();runNext();};
  $('mc-flip').onclick=()=>{flipped=!flipped;render();};
  $('mc-before').onchange=()=>{branch=null;render();runNext();};
  $('mc-branch-prev').onclick=()=>{if(branch){branch.index=Math.max(0,branch.index-1);render();}};
  $('mc-branch-next').onclick=()=>{if(branch){branch.index=Math.min(branch.items.length-1,branch.index+1);render();}};
  $('mc-branch-close').onclick=()=>{branch=null;render();};
  $('mc-critical').onclick=()=>{const {moves}=reviewSummary(positions,results);const errors=[...moves].filter(([,j])=>['inaccuracy','mistake','blunder'].includes(j.grade.id)).map(([i])=>i);if(errors.length){go(errors.find(i=>i>selected)??errors[0]);}};
  $('mc-export').onclick=()=>{
    if(!allowed())return;
    const {moves}=reviewSummary(positions,results);
    const quote=s=>'"'+String(s??'').replaceAll('"','""')+'"';
    const rows=[['ply','SAN','UCI','jugada','perdida_expectativa_pp','indice_orientativo','mejor','evaluacion']];
    for(const [i,j] of moves)rows.push([i,positions[i].san,positions[i].uci,j.grade.name,j.loss.toFixed(2),j.accuracy.toFixed(2),j.best,scoreText(results.get(i))]);
    const url=URL.createObjectURL(new Blob(['\uFEFF'+rows.map(r=>r.map(quote).join(';')).join('\n')],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='magic-chess-revision.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  review.addEventListener('keydown',e=>{if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();const d=e.key==='ArrowRight'?1:-1;if(branch){branch.index=Math.max(0,Math.min(branch.items.length-1,branch.index+d));render();}else go(selected+d);});
  live.disabled=true;render();refresh();setInterval(refresh,1100);
}

