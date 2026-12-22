import './archive.css';

export function initArchive(controls, review, openGame) {
  const panel = document.createElement('section');
  panel.className='panel mc-archive';
  panel.hidden=true;
  panel.innerHTML=`
    <div class="mc-archive-row"><div><div class="mc-kicker">MAGIC CHESS / HISTORIAL</div>
      <h2>Mis partidas</h2></div><button data-close>Cerrar</button></div>
    <p>El tablero guarda cada jugada confirmada. La revisión se abre en un tablero independiente.</p>
    <div class="mc-archive-tools">
      <input type="search" maxlength="100" placeholder="Jugador, fecha o evento" aria-label="Buscar partida">
      <select aria-label="Origen de las partidas">
        <option value="">Todos los orígenes</option><option value="board">Tablero físico</option>
        <option value="lichess">Lichess</option><option value="azure">Azure</option>
        <option value="pgn">PGN importado</option>
      </select>
      <button data-file>Importar PGN</button><input type="file" accept=".pgn,.txt" hidden>
      <button data-lichess>Sincronizar Lichess</button><button data-older hidden>Traer anteriores</button>
    </div>
    <p class="mc-archive-status" role="status"></p><div data-list></div>
    <div class="mc-archive-tools"><span data-total></span><button data-prev>Anterior</button><button data-next>Siguiente</button></div>`;
  review.before(panel);
  const el=q=>panel.querySelector(q);
  const status=el('[role="status"]'), search=el('input[type="search"]'), list=el('[data-list]');
  const file=el('input[type="file"]'), older=el('[data-older]'), sync=el('[data-lichess]');
  const token=()=>document.getElementById('token').value;
  let offset=0, seq=0, cursor=null, timer;
  const labels={local:'Local',engine:'Stockfish',remote:'MQTT',azure:'Azure',lichess:'Lichess',pgn:'PGN'};
  const showError=err=>{status.textContent=err.message;};
  async function api(path, body, raw=false) {
    const key=token();
    const res=await fetch('/api/archive'+path,{method:body?'POST':'GET',cache:'no-store',
      headers:{'X-Magic-Token':key,'Content-Type':'application/json'},
      body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(45000)});
    if(key!==token())throw new Error('Sesión cambiada.');
    if(!res.ok){
      const err=await res.json();
      throw new Error(typeof err.detail==='string'?err.detail:'Comprueba el archivo y la conexión.');
    }
    return raw?res.text():res.json();
  }
  function tag(type,text){
    const node=document.createElement(type);node.textContent=text;return node;
  }
  function row(g){
    const line=document.createElement('div');line.className='mc-archive-row mc-game';
    const name=tag('div',''),origin=g.source==='board'?'Tablero · '+labels[g.mode]:g.source==='pgn'?'PGN importado':'Lichess';
    name.append(tag('strong',g.white+' – '+g.black),tag('small',origin+' · '+(g.date.includes('?')?'Fecha desconocida':g.date)+' · '+g.plies+' medias jugadas'));
    const result=g.result==='*'?(g.current?'En curso':'Sin resultado'):g.result;
    const play=tag('button','Revisar'), pgn=tag('button','PGN');
    play.className='primary';
    play.onclick=()=>openGame(g.id).then(()=>{panel.hidden=true;}).catch(showError);
    pgn.onclick=async()=>{
      try{
        const data=await api('/'+g.id+'/pgn',null,true);
        const url=URL.createObjectURL(new Blob([data],{type:'application/x-chess-pgn'}));
        const a=document.createElement('a');a.href=url;a.download='magic-chess-'+g.id+'.pgn';
        a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
      }catch(err){showError(err);}
    };
    line.append(name,tag('b',result),play,pgn);return line;
  }
  async function load(start=0){
    offset=start;const current=++seq;
    const params=new URLSearchParams({q:search.value,source:el('select').value,offset});
    try{
      const data=await api('?'+params);
      if(seq!==current)return;
      list.replaceChildren(...data.games.map(row));
      if(!data.total)list.append(tag('p','Sin partidas. Confirma una jugada o importa un PGN.'));
      el('[data-total]').textContent=data.total? (offset+1)+'–'+(offset+data.games.length)+' de '+data.total:'';
      el('[data-prev]').disabled=!offset;el('[data-next]').disabled=offset+data.games.length>=data.total;
    } catch(err){if(seq===current){list.replaceChildren();showError(err);}}
  }
  async function importGames(path,body){
    older.disabled=sync.disabled=el('[data-file]').disabled=true;
    status.textContent='Leyendo partidas…';
    try{
      const res=await api(path,body);
      status.textContent='Añadidas: '+res.added+' · Repetidas: '+res.duplicates+' · Omitidas: '+res.skipped;
      if(path.startsWith('/lichess')){cursor=res.until;older.hidden=!cursor;}
      search.value='';el('select').value='';await load();
    }catch(err){showError(err);}
    finally{older.disabled=sync.disabled=el('[data-file]').disabled=false;}
  }
  search.oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>load(),220);};
  el('select').onchange=()=>load();
  el('[data-prev]').onclick=()=>load(Math.max(0,offset-20));
  el('[data-next]').onclick=()=>load(offset+20);
  el('[data-close]').onclick=()=>{panel.hidden=true;};
  el('[data-file]').onclick=()=>file.click();
  file.onchange=async()=>{
    const f=file.files[0];file.value='';if(!f)return;
    if(f.size>2000000){status.textContent='Divide el PGN en archivos de hasta 2 MB.';return;}
    await importGames('/import',{text:await f.text()});
  };
  sync.onclick=()=>importGames('/lichess',{});
  older.onclick=()=>importGames('/lichess?until='+cursor,{});
  const button=tag('button','Mis partidas');button.className='small-button';button.id='mc-archive';
  controls.append(button);
  button.onclick=()=>{
    panel.hidden=false;status.textContent='';list.replaceChildren();load();
    panel.scrollIntoView({behavior:'smooth',block:'start'});
  };
  document.getElementById('token').addEventListener('input',()=>{
    seq++;panel.hidden=true;list.replaceChildren();cursor=null;older.hidden=true;
  });
}
