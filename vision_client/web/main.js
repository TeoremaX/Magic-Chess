import {createRecorder,loadModel,makePgn,readPosition,START_FEN} from '@chesscam/recorder';
import './style.css';
import {Consensus,validFit} from './vision_consensus.js';
import {previewRoi,previewModel,positionMatches,positionDifferences} from './vision_preview.js';
const $=id=>document.getElementById(id), video=$('video');
let state=null,model=null,recorder=null,stream=null,game=null,lastFrame=0,roi=null,busy=false,running=false,sequence=0,connected=false;
let userAction=false;
let anchor='', generation=0, frameNumber=0, snapshot='', modelFailure=false;
const consensus=new Consensus();let fitOK=false;
// The preview box is display-only; only the recorder's roi can activate observations.
let previewBox=null,roiStatus='idle';
const historyAnchor=s=>JSON.stringify([s.revision,s.fen,s.moves]);
const client_id=crypto.randomUUID();
function error(e){console.error('[Magic Chess]',e);$('error-detail').textContent=String(e.message||e);if($('settings-dialog').open)$('settings-result').textContent=String(e.message||e)}
function clearError(){$('error-detail').textContent=''}
function withTimeout(promise,ms,message){let timer;return Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(message)),ms)})]).finally(()=>clearTimeout(timer))}
async function api(path,body){const res=await fetch('/api/'+path,{method:body===undefined?'GET':'POST',headers:{'X-Magic-Token':$('token').value,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(25000)});const data=await res.json();if(!res.ok)throw Error(data.detail||res.status);return data}
let boardKey='', historyKey='';
function draw(fen,last=''){
 const key=fen.split(' ')[0]+' '+(last||'');if(key===boardKey)return;boardKey=key;
 const squares=fen.split(' ')[0].replace(/[1-8]/g,n=>'.'.repeat(+n)).replaceAll('/','');
 const frag=document.createDocumentFragment(), highlighted=last?[last.slice(0,2),last.slice(2,4)]:[];
 [...squares].forEach((p,i)=>{const file='abcdefgh'[i%8],rank=8-Math.floor(i/8),name=file+rank;
 const s=document.createElement('div');s.className=`square ${((i%8)+Math.floor(i/8))%2?'dark':'light'}${highlighted.includes(name)?' last-move':''}`;
 s.setAttribute('aria-label',name+(p==='.'?' vacía':' '+p));
 if(p!=='.'){const img=document.createElement('img');img.className='piece';img.src=`/pieces/${p===p.toUpperCase()?'w':'b'}${p.toLowerCase()}.svg`;img.alt='';img.draggable=false;s.append(img)}
 if(i%8===0){const c=document.createElement('span');c.className='coord rank';c.textContent=rank;s.append(c)}
 if(i>=56){const c=document.createElement('span');c.className='coord file';c.textContent=file;s.append(c)}frag.append(s)});$('board').replaceChildren(frag);
}
function showHistory(san,moves){const el=$('history'),key=san||'';if(historyKey===key&&el.children.length)return;historyKey=key;el.replaceChildren();if(!key){const empty=document.createElement('div');empty.className='history-empty';empty.textContent='Sin jugadas';el.append(empty);return}const entries=key.match(/\d+\.(?:\.\.)?[^]*?(?=\s+\d+\.(?:\.\.)?|$)/g)||[];let count=0;for(const entry of entries){const match=entry.match(/^(\d+)\.(?:\.\.)?\s*(.*)$/);if(!match)continue;const row=document.createElement('div');row.className='move-row';const number=document.createElement('span');number.className='move-number';number.textContent=match[1]+'.';row.append(number);const parts=match[2].trim().split(/\s+/);for(let i=0;i<2;i++){const cell=document.createElement('span');cell.textContent=parts[i]||'';if(parts[i]&&++count===moves.length)cell.className='move-last';row.append(cell)}el.append(row)}el.scrollTop=el.scrollHeight;}
const modeNames={local:'Dos jugadores',engine:'Contra Stockfish',remote:'MQTT directo · legado',azure:'Magic Chess Online',lichess:'Lichess · beta'};
function matchFields(){
 const m=$('mode').value;$('match-settings').hidden=!['engine','remote','lichess'].includes(m);$('peer-label').hidden=m!=='remote';$('game-label').hidden=m==='engine';
 $('azure-settings').hidden=m!=='azure';$('lichess-picker').hidden=m!=='lichess';
 $('match-hint').textContent=m==='engine'?'Elige tu color; Stockfish juega con el contrario.':m==='lichess'?'Crea o acepta primero una partida estándar en Lichess. Puedes seleccionarla aquí.':'Coordina el ID, el rival y los colores antes de empezar (modo legado).';
 const bot=$('azure-kind').value==='bot';$('azure-level-label').hidden=!bot;$('azure-color-label').hidden=!bot;
}
const promoNames={q:'Dama',r:'Torre',b:'Alfil',n:'Caballo'};
let promoKey='';
function showPromotion(s){
 const p=s.promotion;$('promotion-panel').hidden=!p;if(!p){promoKey='';return}
 $('promotion-info').textContent=p.fixed?(s.voice?.phase==='physical'?'Reproduce la coronación autorizada: ':'Reproduce la coronación rival: ')+promoNames[p.selected]:p.selected?'Has elegido '+promoNames[p.selected]+'. Colócala físicamente y confirma cuando esté lista.':'Elige qué pieza quieres colocar en '+p.base.slice(2)+'.';
 const key=JSON.stringify([p,s.turn]);if(key===promoKey)return;promoKey=key;
 $('promotion-options').replaceChildren(...p.options.map(piece=>{const b=document.createElement('button');b.type='button';b.disabled=p.fixed;b.classList.toggle('chosen',p.selected===piece);b.setAttribute('aria-pressed',String(p.selected===piece));const i=document.createElement('img');i.src='/pieces/'+(s.turn==='white'?'w':'b')+piece+'.svg';i.alt='';b.append(i,document.createTextNode(promoNames[piece]));b.onclick=()=>runAction(async()=>render(await api('promotion',{piece,revision:p.revision})));return b}));
}
const actionNames={resign:'Rendirse',abort:'Abortar',cancel:'Cancelar búsqueda',offer_draw:'Ofrecer tablas',accept_draw:'Aceptar tablas',decline_draw:'Rechazar tablas',cancel_draw:'Retirar oferta',agree_draw:'Acordar tablas'};
let gameActionKey='';
function onlineActions(s){
 const actions=s.game_actions||[],match=s.match||{},own=s.mode==='azure'?match.board:match.color;
 $('game-actions').hidden=!actions.length&&!s.action_feedback&&!s.action_busy&&!match.draw_offer_by;
 $('action-feedback').textContent=s.action_busy?'Procesando solicitud…':match.draw_offer_by?(match.draw_offer_by===own?'Oferta de tablas enviada.':'El rival ofrece tablas.')+(s.action_feedback?' · '+s.action_feedback.message:''):s.action_feedback?.message||'';
 const key=JSON.stringify(actions);if(key===gameActionKey)return;gameActionKey=key;
 $('game-action-buttons').replaceChildren(...actions.map(cmd=>{const b=document.createElement('button');b.type='button';b.textContent=actionNames[cmd]||cmd;
 b.onclick=()=>{const origin={revision:state.revision,mode:state.mode,game:state.match?.game??null};if(!window.confirm('¿Confirmas: '+b.textContent+'?'))return;
 runAction(async()=>{const result=await api('game/action',{action:cmd,...origin});render(await api('state'));$('action-feedback').textContent=result.message;});};return b;}));
}
function render(s){const previous=state;state=s;if(previous&&(previous.mode!==s.mode||previous.match?.game!==s.match?.game||previous.match?.color!==s.match?.color)){
 $('mode').value=s.mode;$('game-id').value=s.match?.game||'';$('peer-id').value=s.match?.peer||'';$('my-color').value=s.match?.color||'white';matchFields();
 }if(running&&recorder&&anchor!==historyAnchor(s)){startRecorder(s)}draw(s.fen,s.last);$('connection').textContent='Servidor conectado';$('connection').classList.add('online');$('turn').textContent=s.outcome?'Resultado: '+s.outcome:'Turno: '+(s.turn==='white'?'blancas':'negras');$('white-player').classList.toggle('active',s.turn==='white'&&!s.outcome);$('black-player').classList.toggle('active',s.turn==='black'&&!s.outcome);$('active-mode').textContent=modeNames[s.mode]||s.mode;
const remoteMode=['remote','lichess','azure'].includes(s.mode), vsRival=remoteMode||s.mode==='engine', ownColor=s.match?.color||'white', rival=s.mode==='engine'?'Stockfish':s.mode==='azure'?(s.match?.opponent||'Buscando rival'):s.mode==='remote'?(s.match?.peer||'Rival'): 'Lichess';showPromotion(s);onlineActions(s);renderVoice(s);renderVisionQuality(s);renderPrinter(s);
$('black-name').textContent=vsRival&&ownColor==='white'?rival:'Jugador local';$('white-name').textContent=vsRival&&ownColor==='black'?rival:'Jugador local';$('move-count').textContent=s.moves.length+' medias jugadas';
$('proposal').textContent=s.fault|| (s.outcome?'Partida finalizada · '+s.outcome:s.mode==='azure'&&!s.match?.game?'Buscando partida en Azure':s.sending?'Envío pendiente · espera confirmación':s.expected?rivalInstruction(s):s.robot?.pending?.local?'Impresora: '+s.robot.pending.uci+' · no tocar ni confirmar':s.candidate?s.candidate+(s.ready?' · listo para confirmar':' · estabilizando'):vsRival&&!s.local_turn?'Esperando jugada rival':s.message);$('proposal').classList.toggle('ready',s.ready);$('confirm').disabled=!s.ready;$('referee').textContent='Arbitro: '+(s.ready?'Jugada legal y estable. Pulsa el encoder.':s.ready_reason||s.message);const cf=s.confirmation;$('encoder-feedback').textContent=cf?`${cf.source==='encoder'?'Encoder':cf.source==='voice-manual'?'Voz (sin visión)':cf.source==='vision-rival'?'Visión automática (rival)':cf.source==='robot-rival'?'Impresora automática (rival)':cf.source==='robot-local'?'Impresora (voz local)':'Confirmacion web'}: ${cf.ok?'ACEPTADA':'RECHAZADA'} · ${cf.message} (#${cf.count})`:'Encoder: esperando primera pulsacion';$('engine').disabled=s.mode!=='engine'||s.local_turn||!!s.expected||!!s.outcome;showHistory(s.san,s.moves);
$('status').textContent=`Cámara: ${s.camera_connected?'activa':'sin lectura reciente'} · MQTT local: ${s.mqtt_connected?'conectado':'sin conexión'} · ${modeNames[s.mode]}${remoteMode?' · enlace: '+((s.mode==='azure'?s.azure_connected:s.mode==='remote'?s.remote_connected:s.lichess_connected)?'conectado':'desconectado')+' · partida: '+(s.match?.game||'')+(s.external_status?' · '+s.external_status:''):''}`}
function rivalInstruction(s){
 const r=s.robot||{};
 if(['moving','complete'].includes(r.pending?.phase))return 'Impresora: '+s.expected+' · no tocar ni confirmar';
 if(r.automatic_rival)return 'La impresora ejecutará '+s.expected+' automáticamente · no tocar ni confirmar';
 if(s.voice?.manual)return 'Reproduce '+s.expected+' · confirma solo sin cámara';
 return 'Reproduce '+s.expected+' · verificación automática';
}
function renderPrinter(s){
 const p=s.robot||{}, pending=p.pending;
 $('printer-panel').hidden=p.mode==='off'&&!pending;
 $('printer-status').textContent=(p.mode==='dry-run'?'Simulación sin movimiento · ':p.mode==='serial'?'Serie · ':p.mode==='klipper'?'Klipper / Moonraker · ':'')+(pending&&s.fault?'Trabajo interrumpido; inspección requerida. ':pending?.phase==='moving'?'Movimiento en curso; no tocar. ':pending?.phase==='home'?(p.mode==='klipper'?'Comprobando referencias XYZ. ':'Homing en curso; no tocar. '):p.armed?'Armada. ':'Desarmada. ')+(p.note||'');
 $('printer-arm').textContent=p.mode==='klipper'?'Armar / verificar XYZ':'Armar / homing';
 $('printer-disarm').disabled=!p.armed||!!pending;
 $('printer-arm').disabled=p.mode==='off'||p.armed||!!pending||!!s.fault||s.mode!=='local'||!!s.moves.length;
 $('printer-recover').disabled=!pending||(!s.fault&&pending.phase!=='verify');
}
function renderVisionQuality(s){
 const q=s.vision_quality; if(!q)return;
 $('sync-status').textContent=q.reason+' · '+q.reliable+'/64 casillas fiables';
 $('sync-status').classList.toggle('sync-good',q.synchronized);
 $('sync-details').textContent=(q.unknown.length?'Inciertas: '+q.unknown.join(', '):'')+(q.mismatch.length?' · Diferencias respecto a la posición oficial: '+q.mismatch.join(', '):'');
 $('dictation-status').textContent=!s.voice?'':s.voice.can_start?'Voz lista: puedes dictar':s.voice.phase==='idle'?'Voz: '+s.voice.start_reason:'Voz: '+s.voice.message;
 const e=s.encoder_last;
 $('encoder-rotation').textContent=e?'Último encoder: '+(e.type==='rotate'?(e.delta>0?'giro +1':'giro −1'):'pulsación')+' · página '+(s.page+1)+(s.menu_phase!=='closed'?' · menú '+(s.hardware_menu?.selected||s.menu_phase):''):'Encoder: esperando evento';
}
function renderVoice(s){
 const v=s.voice;$('voice-panel').hidden=!v;if(!v)return;
 const active=v.phase!=='idle';
 $('voice-mode').value=v.mode;$('voice-mode').disabled=active;
 $('voice-fallback-notice').hidden=!v.manual;
 $('voice-start').textContent=v.manual&&s.expected?'Confirmar jugada recibida por voz':'Dictar jugada';
 $('voice-link').textContent=v.connected?(v.guided?'MCVoice · '+(v.window_seconds??3)+' s':'MCVoice · 1,5 s (legado)'):v.link;
 $('voice-link').classList.toggle('voice-online',v.connected);
 $('voice-session').hidden=!active;$('voice-start').hidden=active||v.mode==='vision'||!!s.robot?.automatic_rival;
 $('voice-start').disabled=!v.can_start;$('voice-start').title=v.start_reason||'Iniciar dictado';$('voice-cancel').hidden=!active;
 $('voice-authorize').hidden=v.phase!=='proposal';
 $('voice-rewind').hidden=!v.partial||!active||v.phase==='physical'||v.expected_ack||v.phase==='manual_approved';
 $('voice-coords').textContent=(v.proposal||v.partial||'').padEnd(4,'–').toUpperCase().split('').join(' ');
 $('voice-prompt').textContent=v.phase==='prepare'?'Prepárate · '+v.prompt:v.phase==='arming'?'Espera al micrófono…':v.phase==='listening'?'HABLA AHORA · '+v.prompt+' · '+Math.max(0,v.capture_seconds??0).toFixed(1)+' s restantes':v.phase==='processing'?'Procesando en el Sense…':v.phase==='proposal'?'Comprueba la propuesta':v.phase==='manual_approved'?'Confirmación de voz recibida':v.ready?'Listo: pulsa Confirmar jugada':'Reproduce la jugada en el tablero';
 $('voice-session').classList.toggle('listening',v.phase==='listening');
 $('voice-message').textContent=active?v.message:(v.message?v.message+' · ':'')+(v.can_start?(v.manual?'Pulsa el encoder o el botón para dictar o confirmar la jugada recibida.':v.mode==='auto'?'Pulsa el encoder sin mover piezas para dictar.':'Pulsa Dictar jugada.'):v.start_reason);
 $('voice-last').textContent=v.last?'Última lectura: '+v.last.label+' · confianza '+Math.round(v.last.confidence*100)+' % · RMS '+(v.last.rms??'–'):'';
 $('voice-promotion-label').hidden=v.phase!=='proposal'||!v.promotions.length;
 if(v.promotions.length&&v.proposal)$('voice-promotion').value=v.proposal.slice(-1);
}
async function voiceAction(action,value=''){
 if(!state?.voice)throw Error('Modo de voz no disponible');
 render(await api('voice/action',{action,value,session:state.voice.session,revision:state.revision}));
}
function drawRoi(){
 const el=$('roi'),box=roi||previewBox;
 el.dataset.state=roiStatus;$('model').dataset.state=roiStatus;
 if(!box||!video.videoWidth){el.style.display='none';return}
 const scale=video.clientWidth/video.videoWidth;
 Object.assign(el.style,{display:'block',left:box.x*scale+'px',top:box.y*scale+'px',width:box.width*scale+'px',height:box.height*scale+'px'});
}
async function openCamera(){await stop();if(!navigator.mediaDevices)throw Error('La camara necesita localhost o HTTPS');if(stream)stream.getTracks().forEach(t=>t.stop());stream=await navigator.mediaDevices.getUserMedia({video:$('camera').value?{deviceId:{exact:$('camera').value}}:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:720}},audio:false});video.srcObject=stream;await video.play();const current=stream.getVideoTracks()[0].getSettings().deviceId;const devices=await navigator.mediaDevices.enumerateDevices();$('camera').replaceChildren(...devices.filter(d=>d.kind==='videoinput').map(d=>new Option(d.label||'Camara',d.deviceId)));if(current)$('camera').value=current; $('model').textContent='Camara preparada'}
function startRecorder(s,initialPreview=null,initialFit=false){
 // A new tracker is necessary even when recorder.game.moves already equals the official SAN.
 // setGame alone is a no-op for identical moves, so would keep old speculative beam histories.
 const ticket=++generation;
 if(recorder)recorder.destroy();
 anchor=historyAnchor(s); lastFrame=0; snapshot=''; roi=null; previewBox=initialPreview;roiStatus=initialPreview&&initialFit?'synced':'preview';fitOK=false;consensus.clear();drawRoi();
 game=null; $('visual').textContent='Historial oficial fijado · esperando nueva lectura';
 recorder=createRecorder({model,video,start:START_FEN,timed:false,maxFps:4,
   onUpdate:g=>{if(ticket!==generation)return;game=g;$('visual').textContent='Lectura provisional: '+(g.moves||'sin movimientos')},
   onRoi:r=>{if(ticket!==generation)return;roi=r;previewBox=null;drawRoi()},
   onDetect:d=>{if(ticket!==generation)return;fitOK=!model.locates||validFit(d.board);previewBox=roi?null:previewRoi(d.board,video.videoWidth,video.videoHeight);roiStatus=roi&&fitOK?'synced':'preview';drawRoi();if(!fitOK){consensus.clear();snapshot='';lastFrame=0;return;}lastFrame=performance.now();frameNumber++;snapshot=consensus.observe(d.update,lastFrame)},
   onFps:f=>{if(ticket!==generation)return;$('model').textContent=f===null?'Pausado':`Modelo activo · ${Number(f).toFixed(1)} fps`},
   onError:e=>{if(ticket!==generation)return;lastFrame=0;error(e)}});
 recorder.setGame({moves:s.san,start:START_FEN});game=recorder.game;
 running=true;recorder.start();$('model').textContent=initialPreview?'Posición oficial comprobada · iniciando seguimiento':'Buscando tablero...';
}
async function start(){
 if(!connected)throw Error('Conecta con el servidor primero');
 if(modelFailure)throw Error('Recarga la pagina (Ctrl+F5) antes de volver a inicializar el modelo');
 if(!stream)await openCamera();await stop();clearError();state=await api('state');
 const ticket=++generation;
 let mismatched=false,initialFit=false;
 try{
   if(!model){$('model').textContent='Cargando modelo local...';
     model=await withTimeout(loadModel({modelUrl:'/models/chesscam.tflite',wasmUrl:'/litert/'}),60000,'El modelo no ha terminado de cargar en 60 s. Revisa los archivos locales y la consola.');}
   roiStatus='preview';drawRoi();
   $('visual').textContent='Buscando las cuatro esquinas del tablero…';
   $('vision-diagnostic').textContent='Comprobación inicial · todavía no se envían lecturas al árbitro';
   const reader=previewModel(model,d=>{
     if(ticket!==generation)return;
     previewBox=previewRoi(d.board,video.videoWidth,video.videoHeight);
     initialFit=validFit(d.board);
     drawRoi();
     $('visual').textContent=previewBox?'Tablero detectado · comprobando las piezas':'Buscando las cuatro esquinas del tablero…';
   });
   let position;
   // Re-try a transient bad camera frame, never accept a position different from the server.
   for(let i=0;i<3;i++){
     $('model').textContent='Comprobando posición física · intento '+(i+1)+'/3';
     position=await withTimeout(readPosition(reader,video,null,state.turn==='white'?'white':'black'),12000,'Tiempo agotado al leer la posición inicial');
     if(positionMatches(position,state.fen))break;
     if(i<2)await new Promise(r=>setTimeout(r,350));
   }
   // A remote game may have advanced while the initial inference was running.
   render(await api('state'));
   if(!positionMatches(position,state.fen)){
     mismatched=true;roiStatus='mismatch';drawRoi();
     const differences=position.ok?positionDifferences(position.fen,state.fen):[];
     $('model').textContent=previewBox?'Tablero detectado · sin sincronizar':'Posición no sincronizada';
     $('visual').textContent=differences.length?'Revisa las casillas: '+differences.map(c=>c.toUpperCase()).join(', ')+'.':position.ok?'La posición no coincide con la oficial.':'La lectura no forma una posición válida.';
     $('vision-diagnostic').textContent='Comprobación inicial rechazada · ajusta encuadre, luz o piezas y pulsa Iniciar / resincronizar';
     throw Error('Posicion visual distinta del tablero oficial: '+(position.ok?position.fen.split(' ')[0]:position.problem)+'. Oficial: '+state.fen.split(' ')[0]+'. Recoloca las piezas; revisa encuadre y luz.');
   }
   startRecorder(state,previewBox,initialFit);
 }catch(e){
   if(ticket===generation)generation++; // Ignore a late result after timeout or failure.
   if(!mismatched){if(!model)modelFailure=true;previewBox=null;roiStatus='idle';drawRoi();$('model').textContent='ERROR de inicializacion';$('visual').textContent='No se ha podido completar la comprobación inicial';$('vision-diagnostic').textContent='Reconocimiento no iniciado';}
   throw e;
 }
}
async function stop(){running=false;generation++;lastFrame=0;roi=null;previewBox=null;roiStatus='idle';fitOK=false;consensus.clear();drawRoi();if(recorder){recorder.destroy();recorder=null}if(connected&&game){try{render(await api('vision/observe',{client_id,sequence:++sequence,pgn:'',fen:START_FEN,active:false,revision:state?.revision}))}catch(e){error(e)}}game=null;anchor='';$('model').textContent='Reconocimiento pausado';$('visual').textContent='Sin lectura';$('vision-diagnostic').textContent='Reconocimiento detenido'}
async function tick(){
 if(!connected||busy||userAction)return;busy=true;
 try{
   if(running&&game){
     const age=lastFrame?performance.now()-lastFrame:Infinity;
     const videoOK=video.readyState>=2&&!video.paused&&stream?.getVideoTracks().some(t=>t.readyState==='live'&&!t.muted);
     const active=!!roi&&fitOK&&age<1800&&!!videoOK;
     if(!active)consensus.clear();
     $('vision-diagnostic').textContent=`Video ${video.videoWidth}x${video.videoHeight} · ROI ${roi?'OK':'buscando'} · ultima inferencia ${Number.isFinite(age)?Math.round(age)+' ms':'ninguna'} · ${active?'lectura activa':'lectura no valida'}`;
     const diagnostic=!videoOK?'Video no disponible':!roi||!fitOK?'Buscando las cuatro esquinas del tablero':age>=1800?'Sin inferencia reciente':'Lectura activa';
     render(await api('vision/observe',{client_id,sequence:++sequence,pgn:makePgn(game),fen:game.fen,active:!!active,revision:state.revision,frame:frameNumber,diagnostic,snapshot}));
   }else render(await api('state'));
 }catch(e){$('connection').textContent='Error de conexión';$('connection').classList.remove('online');$('confirm').disabled=true;error(e)}finally{busy=false}
}
async function runAction(fn){
 if(userAction){error(Error('Hay otra acción en curso. Espera.'));return;}
 userAction=true;try{while(busy)await new Promise(r=>setTimeout(r,50));busy=true;clearError();await fn()}catch(e){error(e)}finally{busy=false;userAction=false}
}
function action(id,fn){$(id).onclick=()=>runAction(fn)}
action('connect',async()=>{render(await api('state'));connected=true;$('mode').value=state.mode;$('game-id').value=state.match?.game||'';$('peer-id').value=state.match?.peer||'';$('my-color').value=state.match?.color||'white';matchFields();try{const cfg=await api('settings');$('azure-name').value=cfg.values.VISION_PLAYER_NAME||'Teo'}catch(e){console.warn('Ajustes no disponibles')}});action('open',openCamera);action('start',start);action('stop',stop);action('confirm',async()=>render(await api('confirm',{})));action('engine',async()=>render(await api('engine',{})));action('reset',async()=>{if(!window.confirm('Nueva partida de Vision: coloca las 32 piezas en posición inicial, vacía el cementerio y repón las reservas configuradas. Continuar?'))return;await stop();render(await api('reset',{mode:$('mode').value,confirmed:true,game:$('game-id').value.trim(),peer:$('peer-id').value.trim(),color:$('mode').value==='azure'?$('azure-color').value:$('my-color').value,kind:$('azure-kind').value,bot_level:$('azure-level').value,player_name:$('azure-name').value.trim(),time_control_sec:Number($('azure-time').value)*60}))});action('pgn',async()=>{const {pgn}=await api('pgn');const url=URL.createObjectURL(new Blob([pgn],{type:'application/x-chess-pgn'}));const a=document.createElement('a');a.href=url;a.download='magic-chess.pgn';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});$('mode').addEventListener('change',matchFields);matchFields();window.addEventListener('resize',drawRoi);draw(START_FEN);setInterval(tick,300);

$('azure-kind').addEventListener('change',matchFields);
action('list-lichess',async()=>{const {games}=await api('lichess/games');const select=$('lichess-games');select.replaceChildren(new Option(games.length?'Selecciona una partida':'No hay partidas estándar activas',''),...games.map(g=>{const o=new Option(g.opponent+' · '+g.color+' · '+g.id,g.id);o.dataset.color=g.color;return o}))});
$('lichess-games').onchange=()=>{const o=$('lichess-games').selectedOptions[0];if(o.value){$('game-id').value=o.value;$('my-color').value=o.dataset.color}};
action('open-settings',async()=>{const cfg=await api('settings');for(const input of document.querySelectorAll('[data-setting]')){const k=input.dataset.setting;input.value=cfg.values[k]||'';if(input.type==='password')input.placeholder=cfg.configured[k]?'Guardado · dejar vacío para conservar':'Introduce la clave'}$('settings-result').textContent='Servidor activo: '+cfg.active.VISION_REMOTE_HTTPS_URL+' · MQTT '+cfg.active.VISION_REMOTE_HOST+':'+cfg.active.VISION_REMOTE_PORT;$('settings-dialog').showModal();const session=await api('azure/session');$('azure-session').textContent=session.user?'Sesión: '+session.user.username:'Sin sesión de cuenta (solo credenciales MQTT)'});
for(const id of ['close-settings','dismiss-settings'])$(id).onclick=()=>$('settings-dialog').close();
action('save-settings',async()=>{const values=Object.fromEntries([...document.querySelectorAll('[data-setting]')].map(e=>[e.dataset.setting,e.value]));await api('settings',{values});$('settings-result').textContent='Guardado. Reinicia Uvicorn y los puentes BLE para aplicar los cambios.';for(const e of document.querySelectorAll('[data-setting][type=password]'))e.value='';$('azure-name').value=values.VISION_PLAYER_NAME||'Teo'});
action('check-azure',async()=>{const values=Object.fromEntries([...document.querySelectorAll('[data-setting]:not([type=password])')].map(e=>[e.dataset.setting,e.value]));$('settings-result').textContent='Comprobando HTTPS y MQTT TLS...';const d=await api('settings/check',{values});$('settings-result').textContent='HTTPS '+(d.https_ok?'OK':d.https_error)+' · MQTT TLS '+(d.mqtt_tls_ok?'OK':d.mqtt_error)+' · No se enviaron credenciales ni jugadas.';});

action('azure-login',async()=>{try{const d=await api('azure/login',{username:$('azure-login-user').value.trim(),password:$('azure-login-password').value});$('azure-session').textContent='Sesión: '+d.user.username+' · válida hasta reinicio o caducidad';}finally{$('azure-login-password').value='';}});

action('voice-start',()=>voiceAction('start'));
action('voice-authorize',()=>voiceAction('authorize'));
action('voice-cancel',()=>voiceAction('cancel'));
action('voice-rewind',()=>voiceAction('rewind'));
$('voice-mode').onchange=()=>{const value=$('voice-mode').value;if(value==='fallback'&&!window.confirm('En este modo la cámara no verifica jugadas. Comprueba las coordenadas y la posición física personalmente antes de decir CONFIRMAR. ¿Activar respaldo?')){$('voice-mode').value=state.voice.mode;return;}runAction(()=>voiceAction('mode',value));};
$('voice-promotion').onchange=()=>{const value=$('voice-promotion').value;runAction(()=>voiceAction('promotion',value));};


$('printer-arm').onclick=()=>{if(window.confirm(state?.robot?.mode==='klipper'?'¿Referencias XYZ establecidas manualmente en Klipper, calibración verificada, cementerio libre (reservas configuradas en su sitio), zona despejada y parada física accesible? No se hará homing automático.':'¿Cama completamente despejada, zona de movimiento libre, calibración verificada y parada física accesible? El homing puede mover los ejes.'))runAction(async()=>render(await api('printer/arm',{confirmed:true})))};
$('printer-recover').onclick=()=>{if(window.confirm('¿La máquina está parada y has inspeccionado las piezas y la pinza? Se desarmará la impresora; recoloca y verifica la posición manualmente.'))runAction(async()=>render(await api('printer/recover',{confirmed:true})))};

$('printer-disarm').onclick=()=>runAction(async()=>render(await api('printer/disarm',{confirmed:true})));
