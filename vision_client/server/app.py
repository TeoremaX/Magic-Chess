"""Local authoritative physical state. One process; no Hall impersonation/motors."""
import os, io, json, hmac, logging, threading, time, copy, urllib.error, urllib.request
from pathlib import Path
from collections import deque
from contextlib import asynccontextmanager
import chess, chess.pgn, chess.engine
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Depends
from pydantic import BaseModel, Field
from vision_state import Gate, conflicting_squares
from interop import identifier, topic, make_event, decode
from links import RemoteLink,LichessLink
from azure_link import AzureLink, assignment, configured, BOT_LEVELS
from promotion import detect as detect_promotion, NAMES
load_dotenv(Path(__file__).with_name('.env'))
LOG=logging.getLogger('vision')
TOKEN=os.getenv('VISION_TOKEN',''); BOARD_ID=identifier(os.getenv('VISION_BOARD_ID','board_01'))
PATH=Path(os.getenv('VISION_STATE','vision_state_v03.json')); TOPIC=f'magic/{BOARD_ID}/vision/button'
PRINTER_MOVE_SCOPE=os.getenv('VISION_PRINTER_MOVE_SCOPE','expected_only').strip().lower()
if PRINTER_MOVE_SCOPE not in ('expected_only','all'):
    raise ValueError('VISION_PRINTER_MOVE_SCOPE must be expected_only or all')
lock=threading.RLock(); gate=Gate(); board=chess.Board(); mode='local'; expected=None; page=0; revision=0
match={}; outbox=None; fault=''; lichess_status=''; lichess_pending=None; used_games=set(); switching=False; reset_lock=threading.Lock()
confirmation=None; confirmation_count=0; promotion=None; azure=None; azure_result=None; lichess_result=None
local_result=None;action_busy=False;action_feedback=None
seen_ids=deque(maxlen=256); mqtt_client=None; mqtt_online=False; remote=None; lichess=None; stop_event=threading.Event()
printer_bridge_queue=deque(); printer_bridge_expected=None
printer_bridge_status={'state':'disabled','uci':None,'detail':None}

def history(b): return [m.uci() for m in b.move_stack]
def piece_snapshot(b): return ''.join(b.piece_at(i).symbol() if b.piece_at(i) else '.' for i in chess.SQUARES)
def san_history(b):
    p=chess.Board(); out=[]
    for m in b.move_stack:
        if p.turn: out.append(f'{p.fullmove_number}.')
        out.append(p.san(m)); p.push(m)
    return ' '.join(out)
def save():
    PATH.parent.mkdir(parents=True,exist_ok=True); tmp=PATH.with_suffix(PATH.suffix+'.tmp')
    tmp.write_text(json.dumps({'moves':history(board),'mode':mode,'match':match,'expected':expected,'printer_bridge_expected':printer_bridge_expected,'outbox':outbox,'fault':fault,'lichess_pending':lichess_pending,'used_games':sorted(used_games),'azure_result':azure_result,'lichess_result':lichess_result,'local_result':local_result},indent=2),encoding='utf-8'); os.replace(tmp,PATH)
def load():
    global board,mode,match,expected,printer_bridge_expected,outbox,fault,lichess_pending,used_games,azure_result,lichess_result,local_result,printer_bridge_status
    if PATH.exists():
        d=json.loads(PATH.read_text(encoding='utf-8')); b=chess.Board()
        for u in d['moves']: b.push_uci(u)
        if d['mode'] not in ('local','engine','remote','lichess','azure'): raise ValueError('Modo guardado no valido')
        board=b; mode=d['mode']; match=d.get('match',{}); expected=d.get('expected'); printer_bridge_expected=d.get('printer_bridge_expected'); outbox=d.get('outbox'); fault=d.get('fault',''); lichess_pending=d.get('lichess_pending')
        used_games=set(d.get('used_games',[])); azure_result=d.get('azure_result');lichess_result=d.get('lichess_result');local_result=d.get('local_result')
        if printer_bridge_expected:
            printer_bridge_status={'state':'interrupted','uci':printer_bridge_expected.get('uci'),'detail':'Revisa el estado físico antes de reintentar'}
        if mode in ('remote','lichess'): used_games.add(mode+':'+match.get('game',''))
        if mode in ('remote','lichess','azure') and match.get('board')!=BOARD_ID: raise ValueError('Estado pertenece a otro tablero')
def local_turn(): return board.turn==(match.get('color','white')=='white')
def link_online(): return bool(remote and remote.subscribed) if mode=='remote' else bool(lichess and lichess.online) if mode=='lichess' else bool(azure and azure.online and match.get('game')) if mode=='azure' else True
def can_confirm():
    if switching or action_busy or local_result or fault or outbox or lichess_pending or board.is_game_over() or (mode=='azure' and (not match.get('game') or (azure_result and not expected))) or (mode=='lichess' and (lichess_result or lichess_status not in ('started','created','')) and not expected): return False
    if mode in ('remote','lichess','azure') and local_turn(): return link_online()
    return True

def ready_reason():
    if switching or action_busy: return 'Cambio de partida en curso'
    if local_result:return 'Partida terminada'
    if fault: return fault
    if outbox or lichess_pending: return 'Esperando confirmacion externa'
    if mode=='lichess' and lichess_result and not expected:return 'Partida terminada'
    if mode=='azure' and not match.get('game'): return 'Esperando emparejamiento Azure'
    if board.is_game_over() or (azure_result and not expected): return 'Partida terminada'
    if mode in ('remote','lichess','azure') and local_turn() and not link_online(): return 'Enlace remoto desconectado'
    if not gate.fresh(): return 'Sin observacion reciente'
    if not gate.active or gate.candidate is None: return gate.message
    if not gate.ready(): return f'Estabilizando {gate.candidate}: {min(2, max(0, gate.clock()-gate.since)):.1f}/2.0 s; {gate.samples} lecturas'
    return 'Jugada legal y estable'

def status():
    with lock:
        return {'fen':board.fen(),'moves':history(board),'san':san_history(board),'mode':mode,'match':match,'local_turn':local_turn(),'revision':revision,'turn':'white' if board.turn else 'black','last':board.peek().uci() if board.move_stack else None,'candidate':gate.candidate if gate.fresh() else None,'ready':gate.ready() and can_confirm(),'camera_connected':gate.fresh() and gate.active,'ready_reason':ready_reason(),'confirmation':confirmation,'message':gate.message if gate.fresh() else 'Sin observacion reciente','expected':expected,'printer_bridge':dict(printer_bridge_status),'page':page,'mqtt_connected':mqtt_online,'remote_connected':bool(remote and remote.subscribed),'azure_connected':bool(azure and azure.online),'promotion':promotion if gate.fresh() and gate.active else None,'lichess_connected':bool(lichess and lichess.online),'external_status':lichess_status,'fault':fault,'sending':bool(outbox or lichess_pending),'external_finished':bool((mode=='azure' and azure_result) or (mode=='lichess' and lichess_result)),'action_busy':action_busy,'action_feedback':action_feedback,'outcome':local_result or (board.result() if board.is_game_over() else (azure_result if mode=='azure' and not expected else (lichess_result if mode=='lichess' and not expected and not lichess_pending else None)))}
def expected_required():
    return expected is not None or (
        mode=='engine' and not board.turn
        or mode in ('remote','lichess','azure') and not local_turn()
    )

def expect_external_move(uci):
    global expected,printer_bridge_expected,printer_bridge_status
    with lock:
        if expected==uci:
            return
        before_fen=board.fen()
        expected=uci; gate.candidate=None; gate.since=gate.clock()
        bridge_url=os.getenv('VISION_PRINTER_BRIDGE_URL','').strip()
        if bridge_url:
            printer_bridge_expected={'uci':uci,'before_fen':before_fen}
            printer_bridge_queue.append({'action':'move','uci':uci,'before_fen':before_fen})
            printer_bridge_status={'state':'queued','uci':uci,'detail':None}
        else:
            printer_bridge_expected=None
            printer_bridge_status={'state':'disabled','uci':None,'detail':None}
        save()

def submit_voice_move(uci):
    if PRINTER_MOVE_SCOPE!='all':
        raise HTTPException(409,'La voz requiere VISION_PRINTER_MOVE_SCOPE=all')
    if not os.getenv('VISION_PRINTER_BRIDGE_URL','').strip():
        raise HTTPException(409,'Puente de impresora desactivado: VISION_PRINTER_BRIDGE_URL esta vacia')
    if not os.getenv('VISION_PRINTER_BRIDGE_TOKEN','').strip():
        raise HTTPException(409,'Falta VISION_PRINTER_BRIDGE_TOKEN')
    with lock:
        if switching or action_busy or fault or outbox or lichess_pending or board.is_game_over():
            raise HTTPException(409,'La partida no esta lista para aceptar una jugada por voz')
        if expected:
            if expected==uci:
                return status()
            raise HTTPException(409,'Ya hay otra jugada esperada')
        if not local_turn():
            raise HTTPException(409,'No es el turno local para una jugada por voz')
        try:
            move=chess.Move.from_uci(uci)
        except ValueError as exc:
            raise HTTPException(400,'UCI no valido') from exc
        if move not in board.legal_moves:
            raise HTTPException(409,'Jugada ilegal en la posicion actual')
        expect_external_move(move.uci())
        return status()

def push(m):
    global action_feedback,revision,expected,promotion,printer_bridge_expected,printer_bridge_status
    before_fen=board.fen()
    uci=m.uci()
    after=board.copy(stack=False); after.push(m); after_fen=after.fen()
    bridge_ack=printer_bridge_expected if printer_bridge_expected and printer_bridge_expected.get('uci')==uci else None
    promotion=None; action_feedback=None; board.push(m); gate.candidate=None; gate.since=gate.clock(); gate.message='Jugada confirmada'; revision+=1; expected=None
    if bridge_ack:
        printer_bridge_queue.append({'action':'confirm','uci':uci,'after_fen':after_fen})
        printer_bridge_expected=None
        printer_bridge_status={'state':'camera_confirmed','uci':uci,'detail':'Esperando confirmacion de server_python'}
    elif os.getenv('VISION_PRINTER_BRIDGE_URL','').strip():
        printer_bridge_queue.append({'action':'local_move','uci':uci,'before_fen':before_fen})
        printer_bridge_status={'state':'syncing_local','uci':uci,'detail':'Sincronizando jugada local con server_python'}

def confirm():
    global outbox,lichess_pending
    with lock:
        if not can_confirm(): raise ValueError(fault or 'Esperando conexion o confirmacion externa')
        if not gate.ready(): raise ValueError('No hay jugada visual estable; espera y vuelve a confirmar')
        move=chess.Move.from_uci(gate.candidate)
        if move not in board.legal_moves: raise ValueError('Jugada ilegal')
        if expected_required() and move.uci()!=expected: raise ValueError('No coincide con la jugada recibida')
        if mode=='azure' and local_turn():
            event=make_event(board,move,BOARD_ID);event['uci']=move.uci();event['ply']=len(board.move_stack)+1
            lichess_pending={'uci':move.uci(),'attempted':False,'event':event,'topic':topic(match['game'],BOARD_ID,len(board.move_stack)+1)}
            gate.consume();save();return status()
        if mode=='lichess' and local_turn():
            if lichess_status!='started': raise ValueError('La partida Lichess no esta activa')
            lichess_pending={'uci':move.uci(),'attempted':False}; gate.consume(); save(); return status()
        if mode=='remote' and local_turn():
            # Persist the exact event together with the local move before publishing.
            seq=len(board.move_stack)//2+1
            outbox={'topic':topic(match['game'],BOARD_ID,seq),'event':make_event(board,move,BOARD_ID)}
        push(move); save(); return status()

def confirm_with_feedback(source):
    global confirmation,confirmation_count
    with lock:
        confirmation_count+=1
        try:
            before=len(board.move_stack)
            confirm()
            msg='Jugada confirmada: '+board.peek().uci() if len(board.move_stack)>before else 'Enviada; esperando confirmacion externa'
            confirmation={'count':confirmation_count,'source':source,'ok':True,'message':msg}
            LOG.info('%s: %s',source,msg)
            return status()
        except (ValueError,OSError) as exc:
            msg=str(exc)
            if not gate.ready() and not gate.candidate: msg=ready_reason()
            confirmation={'count':confirmation_count,'source':source,'ok':False,'message':msg}
            LOG.warning('%s rechazado: %s',source,msg)
            raise

def remote_receive(t,raw,retain):
    global expected,fault
    with lock:
        if switching or mode!='remote' or retain or fault: return
        root=topic(match['game'],match['peer'],'')
        if not t.startswith(root): return
        n=t[len(root):]
        if not n.isdigit(): return
        seq=int(n); peer_color=match['color']!='white'
        completed=sum(1 for i in range(len(board.move_stack)) if (i%2==0)==peer_color)
        if seq<=completed: return
        try:
            if seq!=completed+1 or local_turn(): raise ValueError('Secuencia/turno remoto inesperado; revisar ambos historiales')
            m=decode(board,json.loads(raw),match['peer'])
            if expected and expected!=m.uci(): raise ValueError('Dos jugadas remotas contradictorias')
            if expected!=m.uci(): expect_external_move(m.uci())
        except Exception as e:
            fault='MQTT remoto: '+str(e); save()

def lichess_receive(moves,external_status,winner=None,draw_offer=None):
    global expected,lichess_pending,fault,lichess_status,lichess_result
    with lock:
        if switching or mode!='lichess': return
        lichess_status=external_status;match['draw_offer_by']=draw_offer
        lichess_result=None if external_status in ('started','created') else '1-0' if winner=='white' else '0-1' if winner=='black' else '1/2-1/2' if external_status in ('draw','stalemate') else '*'
        accepted=history(board)
        if moves[:len(accepted)]!=accepted: fault='Historial Lichess no coincide; revisar partida'; save(); return
        tail=moves[len(accepted):]
        if lichess_pending and tail:
            if tail[0]!=lichess_pending['uci'] or not local_turn(): fault='Lichess no coincide con jugada enviada'; save(); return
            m=chess.Move.from_uci(tail.pop(0))
            if m not in board.legal_moves: fault='Jugada Lichess ilegal'; save(); return
            push(m); lichess_pending=None
        if lichess_result and lichess_pending and not tail:
            lichess_pending=None;fault='Partida Lichess terminada sin aceptar la jugada'
        if tail:
            if len(tail)!=1 or local_turn(): fault='Varias jugadas sin sincronizar con Lichess'; save(); return
            m=chess.Move.from_uci(tail[0])
            if m not in board.legal_moves: fault='Jugada rival ilegal'; save(); return
            if expected!=m.uci(): expect_external_move(m.uci())
        if lichess_result and external_status not in ('mate','stalemate','draw'):
            expected=None;gate.clear()
        save()

def azure_receive(link,game):
    global match,expected,lichess_pending,fault,lichess_status,azure_result,promotion
    with lock:
        if mode!='azure' or switching or azure is not link:return
        try:
            if azure_result and game.get('status')=='active':return
            assigned=assignment(game,BOARD_ID)
            if match.get('game') and match['game']!=assigned['game']:raise ValueError('ID de partida Azure distinto')
            if not match.get('peer'):
                match.update(assigned);gate.candidate=None;promotion=None
            moves=list(game['moves']);official=chess.Board()
            for u in moves:official.push_uci(u)
            if official.fen()!=game['fen']:raise ValueError('FEN Azure no coincide con historial')
            accepted=history(board)
            if moves[:len(accepted)]!=accepted:raise ValueError('Historial Azure no coincide')
            tail=moves[len(accepted):]
            # Own echo or PUBACK does not acknowledge the move. Only this HTTPS history does.
            if lichess_pending and tail:
                if not local_turn() or tail[0]!=lichess_pending['uci']:raise ValueError('Azure no confirma la jugada enviada')
                move=chess.Move.from_uci(tail.pop(0))
                push(move);lichess_pending=None
            if tail:
                if len(tail)!=1 or local_turn():raise ValueError('Historial Azure adelantado; revisa la partida')
                if expected!=tail[0]:
                    expect_external_move(tail[0]);promotion=None
            match['draw_offer_by']=game.get('draw_offer_by')
            lichess_status=game['status'] if game['status']=='active' else str(game.get('result_reason') or 'Finalizada')
            azure_result=(game.get('result') or '*') if game['status']!='active' else None
            if azure_result and not official.is_game_over():
                expected=None;promotion=None;gate.clear()
            if azure_result and lichess_pending and not tail:
                lichess_pending=None;fault='Partida Azure finalizada sin aceptar la jugada. Recoloca antes de iniciar otra.'
            save()
        except (ValueError,TypeError,KeyError) as e:
            fault='Azure: '+str(e);save()

def close_links():
    global remote,lichess,azure
    # Outside the lock: MQTT callbacks can acquire it.
    if remote: remote.stop(); remote=None
    if lichess: lichess.stop(); lichess=None
    if azure:
        link=azure;azure=None;link.stop()

def open_link():
    global remote,lichess,azure
    if mode=='remote': remote=RemoteLink(match['game'],BOARD_ID,match['peer'],remote_receive,lambda:None)
    elif mode=='azure' and not azure_result:
        azure=AzureLink(BOARD_ID,match,azure_receive);azure.start()
    elif mode=='lichess' and not lichess_result:
        game_id=match['game']
        def receive(moves,state,winner=None,draw_offer=None):
            with lock:
                if match.get('game')==game_id: lichess_receive(moves,state,winner,draw_offer)
        lichess=LichessLink(game_id,os.environ['VISION_LICHESS_TOKEN'],os.environ['VISION_LICHESS_USER'],match['color'],receive,lambda err:LOG.warning('%s',err))

def post_printer_bridge(item):
    base_url=os.getenv('VISION_PRINTER_BRIDGE_URL','').strip().rstrip('/')
    token=os.getenv('VISION_PRINTER_BRIDGE_TOKEN','').strip()
    if not base_url:
        raise RuntimeError('VISION_PRINTER_BRIDGE_URL is empty')
    if not token:
        raise RuntimeError('VISION_PRINTER_BRIDGE_TOKEN is required when the bridge URL is set')
    if item['action']=='move':
        path='/api/vision/move'
    elif item['action']=='local_move':
        path='/api/vision/local_move'
    else:
        path='/api/vision/confirm'
    payload={key:item[key] for key in ('uci','before_fen','after_fen') if key in item}
    request=urllib.request.Request(
        base_url+path,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type':'application/json','X-Magic-Token':token},
        method='POST',
    )
    try:
        with urllib.request.urlopen(request,timeout=10) as response:
            result=json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        detail=exc.read().decode('utf-8',errors='replace')
        try:
            detail=json.loads(detail).get('detail',detail)
        except (json.JSONDecodeError,AttributeError):
            pass
        raise RuntimeError(f'server_python rejected bridge request (HTTP {exc.code}): {detail}') from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f'Cannot reach server_python bridge: {exc.reason}') from exc
    if not isinstance(result,dict):
        raise RuntimeError('server_python returned an unexpected bridge response')
    return result

def printer_bridge_worker():
    global printer_bridge_status
    pending_confirm_retries=0
    max_confirm_retries=120
    while not stop_event.wait(.1):
        with lock:
            item=printer_bridge_queue.popleft() if printer_bridge_queue else None
            if item:
                printer_bridge_status={'state':'sending','uci':item['uci'],'detail':None}
        if not item:
            continue
        try:
            result=post_printer_bridge(item)
        except Exception as exc:
            msg=str(exc)
            retry_confirm=(
                item['action']=='confirm'
                and 'Printer transfer has not completed' in msg
                and pending_confirm_retries<max_confirm_retries
            )
            if retry_confirm:
                pending_confirm_retries+=1
                with lock:
                    if printer_bridge_status.get('state')=='sending':
                        printer_bridge_queue.appendleft(item)
                        printer_bridge_status={
                            'state':'waiting_printer',
                            'uci':item['uci'],
                            'detail':f'Esperando a que termine el movimiento fisico ({pending_confirm_retries}/{max_confirm_retries})',
                        }
                    else:
                        pending_confirm_retries=0
                stop_event.wait(.5)
                continue
            pending_confirm_retries=0
            with lock:
                printer_bridge_status={'state':'error','uci':item['uci'],'detail':msg}
            LOG.exception('Vision printer bridge request failed')
        else:
            pending_confirm_retries=0
            with lock:
                state='scheduled' if item['action']=='move' else 'confirmed'
                printer_bridge_status={'state':state,'uci':item['uci'],'detail':result.get('status')}

def worker():
    global outbox,lichess_pending,fault
    while not stop_event.wait(.5):
        with lock:
            item=copy.deepcopy(outbox); link=remote; ll=lichess; pending=None; al=azure; azure_item=None
            if mode=='azure' and lichess_pending and not lichess_pending['attempted'] and al and al.online and not fault:
                lichess_pending['attempted']=True;azure_item=copy.deepcopy(lichess_pending);save()
            if lichess_pending and not lichess_pending['attempted'] and ll and ll.online and not fault:
                lichess_pending['attempted']=True; pending=lichess_pending['uci']; save()
        if item and link and not fault:
            try:
                if link.send(item['topic'],item['event']):
                    with lock:
                        if outbox==item: outbox=None; save()
            except Exception as e: LOG.warning('Publicacion pendiente: %s',e)
        if azure_item and al:
            try:al.publish(azure_item['topic'],azure_item['event'])
            except Exception as e:LOG.warning('Envio Azure incierto: %s',type(e).__name__)
        if pending and ll:
            try: ll.submit(pending)
            except Exception as e: LOG.warning('Envio Lichess incierto: %s',type(e).__name__)
            # Never blindly retry an uncertain HTTP move. Stream is authoritative.

def mqtt_start():
    global mqtt_client
    if os.getenv('VISION_MQTT_ENABLED','0')!='1': return
    import paho.mqtt.client as mqtt
    def connected(c,u,f,rc,p):
        global mqtt_online
        mqtt_online=not rc.is_failure
        if mqtt_online: c.subscribe(TOPIC,qos=1)
    def disconnected(c,u,f,rc,p):
        global mqtt_online
        mqtt_online=False
    def received(c,u,msg):
        global page
        if msg.retain: return
        try:
            d=json.loads(msg.payload)
            if d.get('board_id')!=BOARD_ID or not isinstance(d.get('id'),str): return
            with lock:
                if d['id'] in seen_ids: return
                seen_ids.append(d['id'])
                if d.get('event_type')=='confirm': confirm_with_feedback('encoder')
                elif d.get('event_type')=='rotate' and d.get('delta') in (-1,1): page=(page+d['delta'])%3
        except Exception as e: LOG.info('Encoder: %s',e)
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=f'magic-vision-local-{BOARD_ID}')
    if os.getenv('VISION_MQTT_USER'): c.username_pw_set(os.getenv('VISION_MQTT_USER'),os.getenv('VISION_MQTT_PASSWORD',''))
    c.on_connect=connected; c.on_disconnect=disconnected; c.on_message=received
    c.connect_async(os.getenv('VISION_MQTT_HOST','127.0.0.1'),int(os.getenv('VISION_MQTT_PORT','1883')),30); c.loop_start(); mqtt_client=c

@asynccontextmanager
async def lifespan(app):
    if len(TOKEN)<16 or TOKEN=='replace-with-long-random-token': raise RuntimeError('Configura VISION_TOKEN aleatorio')
    load(); mqtt_start()
    try: open_link()
    except Exception as e: LOG.error('Enlace externo no disponible: %s',type(e).__name__)
    stop_event.clear(); th=threading.Thread(target=worker,daemon=True); th.start()
    bridge_th=None
    if os.getenv('VISION_PRINTER_BRIDGE_URL','').strip():
        bridge_th=threading.Thread(target=printer_bridge_worker,daemon=True); bridge_th.start()
    yield
    stop_event.set(); close_links(); th.join(timeout=15)
    if bridge_th: bridge_th.join(timeout=15)
    if mqtt_client: mqtt_client.disconnect(); mqtt_client.loop_stop()
app=FastAPI(title='Magic Chess Vision',lifespan=lifespan)
def auth(x_magic_token:str|None=Header(default=None)):
    if not TOKEN or not hmac.compare_digest(x_magic_token or '',TOKEN): raise HTTPException(401,'Token incorrecto')
class Observation(BaseModel):
    client_id:str=Field(min_length=8,max_length=100); sequence:int=Field(ge=0); pgn:str=Field(max_length=100000); fen:str=Field(max_length=200); active:bool
    revision:int|None=None; frame:int|None=None; diagnostic:str=Field(default="",max_length=200); snapshot:str=Field(default="",max_length=64)
class Reset(BaseModel):
    mode:str; confirmed:bool=False; game:str=''; peer:str=''; color:str='white'
    kind:str='human'; bot_level:str='sf_1600'; player_name:str=Field(default='Teo',max_length=32); time_control_sec:int=Field(default=600,ge=60,le=7200)
@app.get('/api/state',dependencies=[Depends(auth)])
def state_api(): return status()
@app.post('/api/vision/observe',dependencies=[Depends(auth)])
def observe(req:Observation):
    global promotion
    with lock:
        if req.revision is not None and req.revision!=revision: return status()
        candidate=None; message=req.diagnostic or 'Camara pausada o sin imagen reciente'
        if req.active:
            try:
                game=chess.pgn.read_game(io.StringIO(req.pgn))
                if game is None or game.errors or game.board().fen()!=chess.Board().fen(): raise ValueError('PGN no valido desde la posicion inicial')
                visual=game.end().board(); moves=history(visual); accepted=history(board)
                if visual.fen()!=chess.Board(req.fen).fen(): raise ValueError('PGN y FEN no coinciden')
                if moves[:len(accepted)]!=accepted: message='Lectura contradice historial oficial. Recoloca las piezas y pulsa Iniciar / resincronizar'
                elif len(moves)==len(accepted):
                    conflicts=conflicting_squares(req.snapshot,piece_snapshot(board))
                    message='Posicion fisica distinta; revisa '+', '.join(conflicts) if conflicts else 'Posicion sincronizada'
                elif len(moves)!=len(accepted)+1: message='Mas de una jugada sin confirmar; recoloca y reinicia reconocimiento'
                elif board.is_game_over(): message='Partida terminada'
                elif expected_required() and (not expected or moves[-1]!=expected): message='Espera o reproduce fisicamente la jugada recibida'
                else:
                    conflicts=conflicting_squares(req.snapshot,piece_snapshot(visual))
                    if conflicts: message='Lectura fisica contradice la propuesta; revisa '+', '.join(conflicts)
                    else: candidate=moves[-1]; message='Jugada candidata: '+candidate
            except (ValueError,TypeError) as e: message=str(e)
        # Promotion is derived from complete raw physical position, not a speculative PGN.
        # A stale/different camera must never change the selected promotion.
        if gate.owner not in (None,req.client_id) and gate.fresh():raise HTTPException(409,'Ya hay otra camara conectada')
        if gate.owner==req.client_id and req.sequence<=gate.last_sequence:raise HTTPException(409,'Observacion antigua')
        detected=detect_promotion(board,req.snapshot) if req.active and not switching and not fault and not lichess_pending and not outbox else None
        if detected and not board.is_game_over() and (not expected_required() or expected and expected[:4]==detected['base']):
            if mode=='azure' and (not match.get('game') or azure_result and not expected): detected=None
        else:detected=None
        if detected:
            previous=promotion if promotion and promotion['base']==detected['base'] else {}
            selected=expected[-1] if expected_required() else previous.get('selected')
            promotion={**detected,'selected':selected,'fixed':bool(expected_required()),'revision':revision}
            candidate=detected['base']+selected if selected and selected==detected['observed'] else None
            message='Selecciona pieza para coronar' if not selected else 'Coloca '+NAMES[selected]+' y espera lectura estable'
        else:
            if promotion and req.active and req.snapshot and (not candidate or candidate[:4]==promotion['base']) and req.snapshot!=piece_snapshot(board) and '?' in req.snapshot:
                message='Coronacion: lectura incierta; retira la mano y espera'
            else:promotion=None
            if candidate and len(candidate)==5:
                candidate=None;message='Coronacion: coloca la pieza y espera una lectura completa'
        try: gate.observe(req.client_id,req.sequence,candidate,message,active=req.active,frame=req.frame)
        except ValueError as e: raise HTTPException(409,str(e))
        return status()
def choose_promotion(piece,rev):
    with lock:
        if not promotion or promotion['fixed'] or not gate.fresh() or not gate.active or revision!=rev or piece not in promotion['options']:
            raise ValueError('No hay coronacion elegible en esta posicion')
        promotion['selected']=piece;gate.candidate=None;gate.since=gate.clock();gate.samples=0;gate.frame=None
        return status()
class PromotionChoice(BaseModel):
    piece:str;revision:int
class VoiceMove(BaseModel):
    uci:str
@app.post('/api/promotion',dependencies=[Depends(auth)])
def promotion_api(req:PromotionChoice):
    try:return choose_promotion(req.piece,req.revision)
    except ValueError as e:raise HTTPException(409,str(e))

@app.post('/api/confirm',dependencies=[Depends(auth)])
def confirm_api():
    try: return confirm_with_feedback('web')
    except ValueError as e: raise HTTPException(409,str(e))

@app.post('/api/voice/move',dependencies=[Depends(auth)])
def voice_move_api(req:VoiceMove):
    return submit_voice_move(req.uci)

@app.post('/api/reset',dependencies=[Depends(auth)])
def reset_api(req:Reset):
    with reset_lock: return do_reset(req)
def do_reset(req:Reset):
    global board,mode,expected,revision,match,outbox,fault,lichess_pending,lichess_status,switching,confirmation,promotion,azure_result,lichess_result,local_result,action_feedback,printer_bridge_expected,printer_bridge_status
    if not req.confirmed or req.mode not in ('local','engine','remote','lichess','azure'): raise HTTPException(400,'Confirma una partida nueva y selecciona modo')
    try:
        m={}
        if req.mode=='azure':
            configured(BOARD_ID)
            if req.kind not in ('human','bot') or req.bot_level not in BOT_LEVELS or req.color not in ('white','black','random'):raise ValueError('Configuracion Azure no valida')
            m={'board':BOARD_ID,'game':'','kind':req.kind,'bot_level':req.bot_level,'color':req.color,'player_name':req.player_name or BOARD_ID,'time_control_sec':req.time_control_sec}
        if req.mode in ('remote','lichess'):
            if req.color not in ('white','black'): raise ValueError('Color invalido')
            m={'game':identifier(req.game),'color':req.color,'board':BOARD_ID}
            if req.mode=='remote':
                m['peer']=identifier(req.peer)
                if m['peer']==BOARD_ID or not os.getenv('VISION_REMOTE_HOST'): raise ValueError('Configura broker y tablero rival distinto')
                if os.getenv('VISION_REMOTE_TLS','1')=='1' and not all(os.getenv(k) for k in ('VISION_REMOTE_USER','VISION_REMOTE_PASSWORD')): raise ValueError('Faltan credenciales del broker remoto')
                if os.getenv('VISION_REMOTE_TLS','1')!='1' and os.getenv('VISION_REMOTE_HOST') not in ('127.0.0.1','localhost'): raise ValueError('TLS requerido para servidor externo')
            elif not all(os.getenv(k) for k in ('VISION_LICHESS_TOKEN','VISION_LICHESS_USER')): raise ValueError('Configura Lichess token y usuario')
        with lock:
            if outbox or lichess_pending: raise ValueError('Hay un envio pendiente; no reinicies hasta reconciliar')
            if req.mode in ('remote','lichess') and req.mode+':'+m['game'] in used_games: raise ValueError('Usa un ID de partida nuevo; no reutilices una partida iniciada')
            if mode=='azure' and (not azure_result or expected): raise ValueError('Termina o cancela la partida Azure antes de reiniciar')
            if mode=='lichess' and (not lichess_result or expected): raise ValueError('Finaliza primero la partida en Lichess')
            if switching: raise ValueError('Cambio de modo en curso')
            switching=True
        try:
            close_links()
            with lock:
                board=chess.Board(); mode=req.mode; match=m; expected=None; outbox=None; fault=''; lichess_pending=None; lichess_status=''; azure_result=None;lichess_result=None;local_result=None;action_feedback=None;promotion=None; gate.clear(); confirmation=None; revision+=1
                printer_bridge_expected=None; printer_bridge_queue.clear()
                printer_bridge_status={'state':'idle' if os.getenv('VISION_PRINTER_BRIDGE_URL','').strip() else 'disabled','uci':None,'detail':None}
                if mode in ('remote','lichess'): used_games.add(mode+':'+m['game'])
                save(); switching=False
            try: open_link()
            except Exception as e: LOG.error('Enlace externo no disponible: %s',type(e).__name__)
            return status()
        finally:
            with lock: switching=False
    except (ValueError,KeyError,OSError) as e: raise HTTPException(400,str(e))
@app.post('/api/engine',dependencies=[Depends(auth)])
def engine_api():
    global expected
    with lock:
        if mode!='engine' or board.turn or board.is_game_over() or local_result or action_busy: raise HTTPException(409,'Solo juega Stockfish con negras en modo motor')
        if expected: return status()
        try:
            with chess.engine.SimpleEngine.popen_uci(os.getenv('VISION_STOCKFISH','stockfish'),timeout=5) as engine: result=engine.play(board,chess.engine.Limit(time=.3))
            if result.move not in board.legal_moves: raise ValueError('Motor no devuelve jugada legal')
            expect_external_move(result.move.uci())
        except Exception as e: raise HTTPException(503,f'Stockfish no disponible: {e}')
        return status()
@app.get('/api/pgn',dependencies=[Depends(auth)])
def pgn_api():
    with lock:
        game=chess.pgn.Game.from_board(board)
        result=status().get('outcome')
        if result:game.headers['Result']=result
        return {'pgn':str(game)}

class AzureAction(BaseModel):
    action:str
@app.post('/api/azure/action',dependencies=[Depends(auth)])
def azure_action(req:AzureAction):
    import sys
    from game_controls import perform
    if mode!='azure':raise HTTPException(409,'No hay partida Azure activa')
    return perform(sys.modules[__name__],req.action)
