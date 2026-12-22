"""Local authoritative physical state; optional calibrated printer, no Hall impersonation."""
import uuid, sys
from datetime import datetime, timezone
from game_archive import register_archive, save_board
import os, io, json, hmac, logging, threading, time, copy
from pathlib import Path
from collections import deque
from contextlib import asynccontextmanager
import chess, chess.pgn, chess.engine
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Depends
from pydantic import BaseModel, Field
from vision_state import Gate, conflicting_squares, exact_successor
from interop import identifier, topic, make_event, decode
from links import RemoteLink,LichessLink
from azure_link import AzureLink, assignment, configured, BOT_LEVELS
from promotion import detect as detect_promotion, NAMES
from robot_bridge import RobotBridge
from server_python.path_planner import PathUnavailable
load_dotenv(Path(__file__).with_name('.env'))
LOG=logging.getLogger('vision')
TOKEN=os.getenv('VISION_TOKEN',''); BOARD_ID=identifier(os.getenv('VISION_BOARD_ID','board_01'))
PATH=Path(os.getenv('VISION_STATE','vision_state_v03.json')); TOPIC=f'magic/{BOARD_ID}/vision/button'
lock=threading.RLock(); gate=Gate(); board=chess.Board(); mode='local'; expected=None; page=0; revision=0
match={}; outbox=None; fault=''; lichess_status=''; lichess_pending=None; used_games=set(); switching=False; reset_lock=threading.Lock()
confirmation=None; confirmation_count=0; promotion=None; azure=None; azure_result=None; lichess_result=None
local_result=None;action_busy=False;action_feedback=None;voice_controller=None
robot=RobotBridge();robot_pending=None;robot_slot=0;robot_skip=None
seen_ids=deque(maxlen=256); mqtt_client=None; mqtt_online=False; remote=None; lichess=None; stop_event=threading.Event()

def history(b): return [m.uci() for m in b.move_stack]
def piece_snapshot(b): return ''.join(b.piece_at(i).symbol() if b.piece_at(i) else '.' for i in chess.SQUARES)
def san_history(b):
    p=chess.Board(); out=[]
    for m in b.move_stack:
        if p.turn: out.append(f'{p.fullmove_number}.')
        out.append(p.san(m)); p.push(m)
    return ' '.join(out)
def new_identity():
    return uuid.uuid4().hex, datetime.now(timezone.utc).strftime('%Y.%m.%d')

game_id, game_date = new_identity()

def archive_confirmed():
    result = local_result or (board.result() if board.is_game_over() else None)
    if not expected and not lichess_pending:
        result = result or (azure_result if mode=='azure' else lichess_result if mode=='lichess' else None)
    save_board(PATH, game_id, game_date, mode, match, board, result)

def save():
    PATH.parent.mkdir(parents=True,exist_ok=True); tmp=PATH.with_suffix(PATH.suffix+'.tmp')
    tmp.write_text(json.dumps({'game_id':game_id,'game_date':game_date,'moves':history(board),'mode':mode,'match':match,'expected':expected,'outbox':outbox,'fault':fault,'lichess_pending':lichess_pending,'used_games':sorted(used_games),'azure_result':azure_result,'lichess_result':lichess_result,'local_result':local_result,'robot_pending':robot_pending,'robot_slot':robot_slot,'robot_inventory':robot.inventory},indent=2),encoding='utf-8'); os.replace(tmp,PATH)
    archive_confirmed()
def load():
    global game_id,game_date
    global board,mode,match,expected,outbox,fault,lichess_pending,used_games,azure_result,lichess_result,local_result,robot_pending,robot_slot
    if PATH.exists():
        d=json.loads(PATH.read_text(encoding='utf-8')); b=chess.Board()
        game_id,game_date = d.get('game_id') or uuid.uuid4().hex,d.get('game_date','????.??.??')
        for u in d['moves']: b.push_uci(u)
        if d['mode'] not in ('local','engine','remote','lichess','azure'): raise ValueError('Modo guardado no valido')
        board=b; mode=d['mode']; match=d.get('match',{}); expected=d.get('expected'); outbox=d.get('outbox'); fault=d.get('fault',''); lichess_pending=d.get('lichess_pending')
        used_games=set(d.get('used_games',[])); azure_result=d.get('azure_result');lichess_result=d.get('lichess_result');local_result=d.get('local_result')
        robot_pending=d.get('robot_pending');robot_slot=int(d.get('robot_slot',0))
        robot.inventory={int(k):v for k,v in d.get('robot_inventory',{}).items()}
        if robot_pending and not fault: fault='Impresora: reinicio con trabajo pendiente; inspecciona y recupera manualmente'
        if mode in ('remote','lichess'): used_games.add(mode+':'+match.get('game',''))
        if mode in ('remote','lichess','azure') and match.get('board')!=BOARD_ID: raise ValueError('Estado pertenece a otro tablero')
        save()  # Backfill a legacy state or recover a write interrupted after JSON commit.

def local_turn(): return board.turn==(match.get('color','white')=='white')
def link_online(): return bool(remote and remote.subscribed) if mode=='remote' else bool(lichess and lichess.online) if mode=='lichess' else bool(azure and azure.online and match.get('game')) if mode=='azure' else True
def can_confirm():
    if robot_pending and robot_pending['phase'] in ('home','moving'): return False
    if switching or action_busy or local_result or fault or outbox or lichess_pending or board.is_game_over() or (mode=='azure' and (not match.get('game') or (azure_result and not expected))) or (mode=='lichess' and (lichess_result or lichess_status not in ('started','created','')) and not expected): return False
    if mode in ('remote','lichess','azure') and local_turn(): return link_online()
    return True

def ready_reason():
    if fault:return fault
    if robot_pending and robot_pending['phase'] in ('home','moving'):return 'Impresora en movimiento; no toques el tablero'
    if switching or action_busy: return 'Cambio de partida en curso'
    if local_result:return 'Partida terminada'
    if outbox or lichess_pending: return 'Esperando confirmacion externa'
    if mode=='lichess' and lichess_result and not expected:return 'Partida terminada'
    if mode=='azure' and not match.get('game'): return 'Esperando emparejamiento Azure'
    if board.is_game_over() or (azure_result and not expected): return 'Partida terminada'
    if mode in ('remote','lichess','azure') and local_turn() and not link_online(): return 'Enlace remoto desconectado'
    if robot_handles_rival():return 'Espera a que la impresora ejecute la jugada rival automaticamente'
    if not gate.fresh(): return 'Sin observacion reciente'
    if not gate.active or gate.candidate is None: return gate.message
    if not gate.ready(): return f'Estabilizando {gate.candidate}: {min(2, max(0, gate.clock()-gate.since)):.1f}/2.0 s; {gate.samples} lecturas'
    return 'Verificando automáticamente la jugada rival' if expected_required() else 'Jugada legal y estable'

def status():
    with lock:
        return {'vision_quality':gate.diagnostics(piece_snapshot(board)),'fen':board.fen(),'moves':history(board),'san':san_history(board),'mode':mode,'match':match,'local_turn':local_turn(),'revision':revision,'turn':'white' if board.turn else 'black','last':board.peek().uci() if board.move_stack else None,'candidate':gate.candidate if gate.fresh() else None,'ready':gate.ready() and can_confirm() and not expected_required(),'robot':robot_status(),'camera_connected':gate.fresh() and gate.active,'ready_reason':ready_reason(),'confirmation':confirmation,'message':gate.message if gate.fresh() else 'Sin observacion reciente','expected':expected,'page':page,'mqtt_connected':mqtt_online,'remote_connected':bool(remote and remote.subscribed),'azure_connected':bool(azure and azure.online),'promotion':promotion if gate.fresh() and gate.active else None,'lichess_connected':bool(lichess and lichess.online),'external_status':lichess_status,'fault':fault,'sending':bool(outbox or lichess_pending),'external_finished':bool((mode=='azure' and azure_result) or (mode=='lichess' and lichess_result)),'action_busy':action_busy,'action_feedback':action_feedback,'outcome':local_result or (board.result() if board.is_game_over() else (azure_result if mode=='azure' and not expected else (lichess_result if mode=='lichess' and not expected and not lichess_pending else None)))}
def expected_required(): return mode in ('engine','remote','lichess','azure') and not local_turn()
def push(m):
    global action_feedback,revision,expected,promotion
    promotion=None; action_feedback=None; board.push(m); gate.candidate=None; gate.since=gate.clock(); gate.clear_evidence(); gate.message='Jugada confirmada'; revision+=1; expected=None

def confirm(manual=False,verified_rival=False,robot_rival=False,robot_local=False):
    # manual/robot_rival are internal sources; never accepted from web input.
    global outbox,lichess_pending
    with lock:
        if not can_confirm(): raise ValueError(fault or 'Esperando conexion o confirmacion externa')
        if robot_pending and robot_pending['phase']=='complete' and not (robot_rival or robot_local):
            raise ValueError('Espera al registro de la impresora')
        if robot_local:
            uci=completed_robot_local_move()
            if not uci:raise ValueError('Impresora aun no ha terminado la jugada propia')
        elif robot_rival:
            uci=completed_robot_rival_move()
            if not uci:raise ValueError('Impresora aun no ha terminado la jugada rival')
        elif verified_rival:
            uci=verified_rival_move()
            if not uci:raise ValueError('Jugada rival aun no verificada')
        elif expected_required() and not manual:
            raise ValueError('La jugada rival se registra automaticamente; espera la impresora o la lectura visual')
        elif manual:
            if robot_pending or robot_handles_rival():raise ValueError('Espera la ejecucion automatica de la impresora')
            if voice_controller is None:raise ValueError('Control de voz no disponible')
            uci=voice_controller.manual_ready_move()
            if not expected_required() and robot_voice_local_enabled():
                schedule_local_voice_move(uci, manual=True)
                return status()
        else:
            if voice_controller is not None: voice_controller.guard_confirmation()
            if not gate.ready(): raise ValueError('No hay jugada visual estable; espera y vuelve a confirmar')
            uci=gate.candidate
        move=chess.Move.from_uci(uci)
        if move not in board.legal_moves: raise ValueError('Jugada ilegal')
        if expected_required() and move.uci()!=expected: raise ValueError('No coincide con la jugada recibida')
        def consume():
            if manual or robot_local:
                # Not visual evidence: discard it rather than fabricating a candidate.
                gate.candidate=None;gate.samples=0;gate.frame=None;gate.clear_evidence()
                gate.message='Jugada propia ejecutada por la impresora' if robot_local else 'Jugada confirmada por voz; sin verificacion visual'
            else:gate.consume()
            if robot_local:clear_robot_move()
        if mode=='azure' and local_turn():
            event=make_event(board,move,BOARD_ID);event['uci']=move.uci();event['ply']=len(board.move_stack)+1
            lichess_pending={'uci':move.uci(),'attempted':False,'event':event,'topic':topic(match['game'],BOARD_ID,len(board.move_stack)+1)}
            consume();save()
            if voice_controller:voice_controller.complete()
            return status()
        if mode=='lichess' and local_turn():
            if lichess_status!='started': raise ValueError('La partida Lichess no esta activa')
            lichess_pending={'uci':move.uci(),'attempted':False}; consume(); save()
            if voice_controller:voice_controller.complete()
            return status()
        if mode=='remote' and local_turn():
            # Persist the exact event together with the local move before publishing.
            seq=len(board.move_stack)//2+1
            outbox={'topic':topic(match['game'],BOARD_ID,seq),'event':make_event(board,move,BOARD_ID)}
        push(move)
        if verified_rival or robot_rival or robot_local:clear_robot_move()
        if robot_rival:
            robot.note='Jugada rival ejecutada automaticamente (sin comprobacion visual posterior)'
            gate.message=robot.note
        if robot_local:gate.message='Jugada propia ejecutada por la impresora'
        if manual:gate.message='Jugada confirmada por voz; sin verificacion visual'
        save()
        if voice_controller:voice_controller.complete()
        return status()

def confirm_with_feedback(source):
    global confirmation,confirmation_count
    with lock:
        confirmation_count+=1
        try:
            before=len(board.move_stack)
            manual=source=='voice-manual'
            confirm(manual=manual,verified_rival=source=='vision-rival',robot_rival=source=='robot-rival',robot_local=source=='robot-local')
            if manual and robot_pending and robot_pending.get('local'):return status()
            msg='Jugada confirmada: '+board.peek().uci() if len(board.move_stack)>before else 'Enviada; esperando confirmacion externa'
            if manual:msg+=' (sin verificacion visual)'
            if source=='robot-local':msg='Impresora: jugada propia ejecutada'
            if source=='robot-rival':msg='Impresora: jugada rival ejecutada '+board.peek().uci()
            confirmation={'count':confirmation_count,'source':source,'ok':True,'message':msg}
            LOG.info('%s: %s',source,msg)
            return status()
        except (ValueError,OSError) as exc:
            msg=str(exc)
            if source=='voice-manual':
                if voice_controller:voice_controller.cancel('Confirmacion de voz rechazada: '+msg)
            elif source not in ('vision-rival','robot-rival','robot-local') and not gate.ready() and not gate.candidate: msg=ready_reason()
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
            if expected!=m.uci(): expected=m.uci(); gate.candidate=None; gate.since=gate.clock(); save()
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
            if expected!=m.uci(): expected=m.uci(); gate.candidate=None; gate.since=gate.clock()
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
                    expected=tail[0];gate.candidate=None;gate.since=gate.clock();promotion=None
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

def worker():
    global outbox,lichess_pending,fault
    while not stop_event.wait(.5):
        with lock:
            try:maybe_rival()
            except (ValueError,OSError) as exc:LOG.warning('Arbitro rival: %s',str(exc)[:180])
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
    global robot
    robot=RobotBridge.from_env(); load(); mqtt_start()
    try: open_link()
    except Exception as e: LOG.error('Enlace externo no disponible: %s',type(e).__name__)
    stop_event.clear(); th=threading.Thread(target=worker,daemon=True); th.start()
    yield
    stop_event.set(); close_links(); th.join(timeout=15)
    if mqtt_client: mqtt_client.disconnect(); mqtt_client.loop_stop()
    robot.close()
app=FastAPI(title='Magic Chess Vision',lifespan=lifespan)
def auth(x_magic_token:str|None=Header(default=None)):
    if not TOKEN or not hmac.compare_digest(x_magic_token or '',TOKEN): raise HTTPException(401,'Token incorrecto')

def robot_status():
    return {'mode':robot.mode,'armed':robot.armed,'pending':robot_pending,
            'automatic_rival':robot_handles_rival(),'automatic_local_voice':robot_voice_local_enabled(),'note':robot.note,'capture_slot':robot_slot,'manual_required':robot_skip==(revision,expected)}

def clear_robot_move():
    global robot_pending,robot_skip
    robot_pending=None;robot_skip=None;robot.note=''

def robot_handles_rival():
    # A real, explicitly armed printer owns the received move unless planning
    # found a manoeuvre it cannot execute. Dry-run never claims a physical move.
    return bool(robot.real and robot.armed and not fault and expected and expected_required()
                and robot_skip!=(revision,expected))

def robot_voice_local_enabled():
    # Opt-in: spoken own moves use the calibrated pinza after explicit consent.
    # Hand-moved/vision-confirmed own moves are never sent back to the robot.
    return robot.mode=='klipper' and robot.armed and os.getenv('VISION_PRINTER_VOICE_LOCAL','0')=='1'

def completed_robot_local_move():
    if not robot.real or not robot.armed or robot.future is not None or not can_confirm():return None
    if not robot_pending or not robot_pending.get('local') or robot_pending['phase']!='complete':return None
    if robot_pending['revision']!=revision or expected or expected_required():return None
    move=chess.Move.from_uci(robot_pending['uci'])
    return move.uci() if move in board.legal_moves else None

def schedule_local_voice_move(uci,manual=False):
    global robot_pending,robot_slot,fault
    if not robot_voice_local_enabled() or robot_pending or expected or expected_required() or not can_confirm():
        raise ValueError('Impresora no disponible para esta jugada')
    if not manual and not gate.synchronized(piece_snapshot(board)):
        raise ValueError('Espera tablero sincronizado antes de mover con la impresora')
    move=chess.Move.from_uci(uci)
    if move not in board.legal_moves:raise ValueError('Jugada ilegal')
    commands,captures=robot.plan(board,move,robot_slot)
    if not commands:raise ValueError('Plan de movimiento vacio')
    robot_pending={'phase':'moving','uci':uci,'revision':revision,'local':True}
    robot_slot+=captures;robot.reserve(board,move,commands)
    robot.note='Jugada de voz autorizada; no toques el tablero'
    if voice_controller:voice_controller.cancel('La impresora ejecuta tu jugada de voz')
    try:
        save();robot.start(commands)
    except Exception as exc:
        robot.armed=False;fault='Impresora: '+str(exc)[:180]+'; inspeccion manual requerida';save()
        raise ValueError(fault) from exc


def completed_robot_rival_move():
    # This evidence is the successful real printer task, not a fabricated camera
    # reading or a spoken acknowledgement. No internal completion in dry-run.
    if not robot_handles_rival() or not can_confirm() or robot.future is not None:return None
    if not robot_pending or robot_pending.get('local') or (robot_pending['phase'],robot_pending['uci'],robot_pending['revision'])!=('complete',expected,revision):return None
    try:move=chess.Move.from_uci(expected)
    except ValueError:return None
    return expected if move in board.legal_moves else None

def verified_rival_move():
    # If the move was manually reproduced (or simulated), require exact vision.
    if not expected_required() or not expected or not can_confirm():return None
    if voice_controller and voice_controller.manual:return None
    if robot_pending and (robot_pending['phase']!='verify' or robot_pending['uci']!=expected
                          or robot_pending['revision']!=revision):return None
    if gate.candidate!=expected:return None
    move=chess.Move.from_uci(expected)
    if move not in board.legal_moves:return None
    after=board.copy(stack=False);after.push(move)
    return expected if gate.physical_ready(expected,piece_snapshot(after)) else None

def poll_robot():
    global robot_pending,fault
    if robot.future is None:return
    try:
        result=robot.poll()
        if not result:return
        if (result=='home' and robot_pending and robot_pending['phase']=='home'
                and robot_pending['revision']==revision and not fault):
            robot_pending=None;robot.note='Impresora armada; comprueba el tablero y sincroniza la camara'
        elif (result=='transfer' and robot_pending and robot_pending['phase']=='moving'
              and robot_pending['revision']==revision and not fault
              and ((robot_pending.get('local') and not expected and not expected_required())
                   or (not robot_pending.get('local') and robot_pending['uci']==expected and expected and expected_required()))):
            if robot.real:
                robot_pending['phase']='complete';robot.note='Movimiento terminado; registrando jugada automaticamente'
            else:
                robot_pending['phase']='verify';robot.note='Simulacion terminada; reproduce y verifica visualmente'
        else:
            raise ValueError('La partida cambio durante el movimiento')
        gate.clear_evidence();gate.candidate=None;gate.samples=0;gate.frame=None
        save()
    except Exception as exc:
        robot.armed=False
        if not fault:fault='Impresora: '+str(exc)[:180]+'; inspeccion manual requerida'
        save()

def maybe_rival():
    global robot_pending,robot_slot,robot_skip,fault
    poll_robot()
    if completed_robot_local_move():
        confirm_with_feedback('robot-local')
        return
    if completed_robot_rival_move():
        confirm_with_feedback('robot-rival')
        return
    if robot_pending and robot_pending['phase']=='complete':
        # The worker may have finished during an action on the remote game.
        # Do not commit against a changed turn/history or re-run the movement.
        if (robot_pending['revision']!=revision
                or (robot_pending.get('local') and (expected or expected_required()))
                or (not robot_pending.get('local') and (robot_pending['uci']!=expected or not expected_required()))):
            robot.armed=False
            if not fault:
                fault='Impresora: la partida cambio tras el movimiento; inspeccion manual requerida'
                save()
        return
    if verified_rival_move():
        confirm_with_feedback('vision-rival')
        return
    if (robot.mode=='off' or not robot.armed or robot_pending or not expected_required() or not expected
            or not can_confirm() or robot_skip==(revision,expected)):
        return
    # In normal vision modes preserve the safety precheck before moving motors.
    # Explicit fallback delegates physical setup/local moves to the player, so
    # a real calibrated printer can execute the rival even with no camera.
    if voice_controller and voice_controller.manual:
        if not robot.real:return
    elif not gate.synchronized(piece_snapshot(board)):
        return
    move=chess.Move.from_uci(expected)
    if move not in board.legal_moves:return
    try:
        commands,captures=robot.plan(board,move,robot_slot)
        if not commands:raise PathUnavailable('Plan de movimiento vacio')
    except (ValueError,PathUnavailable) as exc:
        robot_skip=(revision,expected);robot.note='Reproduce manualmente: '+str(exc)[:180]
        return
    # Persist before side effects. Reserve capture slots conservatively even on failure.
    # Cancel an old voice ticket before the printer takes ownership.
    if voice_controller and voice_controller.active:
        voice_controller.cancel('La impresora ejecuta automaticamente la jugada rival')
    robot_pending={'phase':'moving','uci':expected,'revision':revision}
    robot_slot+=captures;robot.reserve(board,move,commands);robot.note='No toques el tablero durante el movimiento'
    try:
        save();robot.start(commands)
    except Exception as exc:
        robot.armed=False;fault='Impresora: '+str(exc)[:180]+'; inspeccion manual requerida';save()

class PrinterAction(BaseModel):
    confirmed:bool=False

@app.post('/api/printer/arm',dependencies=[Depends(auth)])
def printer_arm(req:PrinterAction):
    global robot_pending,fault
    with lock:
        if not req.confirmed or robot.mode=='off' or robot.armed or robot_pending or fault or action_busy or switching or board.move_stack or expected or mode!='local':
            raise HTTPException(409,'Arma solo al iniciar en local, con zona despejada y sin partida activa')
        robot_pending={'phase':'home','uci':None,'revision':revision}
        try:
            save();robot.arm()
        except Exception as exc:
            fault='Impresora: '+str(exc)[:180];save();raise HTTPException(409,fault)
        return status()

@app.post('/api/printer/disarm',dependencies=[Depends(auth)])
def printer_disarm(req:PrinterAction):
    with lock:
        if not req.confirmed or robot_pending or robot.future is not None:
            raise HTTPException(409,'Hay trabajo pendiente; espera su verificacion o recupera')
        robot.disarm();robot.note='Impresora desarmada; reproduccion manual del rival'
        return status()

@app.post('/api/printer/recover',dependencies=[Depends(auth)])
def printer_recover(req:PrinterAction):
    global robot_pending,fault,robot_skip
    with lock:
        if not req.confirmed or robot.future is not None or not robot_pending:
            raise HTTPException(409,'Inspecciona la impresora y espera su parada antes de recuperar')
        robot.disarm();robot_pending=None;robot_skip=(revision,expected)
        if fault.startswith('Impresora:'):fault=''
        robot.note='Impresora desarmada; sincroniza el tablero manualmente';gate.clear();save()
        return status()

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
        candidate=None; synchronized=False; message=req.diagnostic or 'Camara pausada o sin imagen reciente'
        if req.active:
            try:
                game=chess.pgn.read_game(io.StringIO(req.pgn))
                if game is None or game.errors or game.board().fen()!=chess.Board().fen(): raise ValueError('PGN no valido desde la posicion inicial')
                visual=game.end().board(); moves=history(visual); accepted=history(board)
                if visual.fen()!=chess.Board(req.fen).fen(): raise ValueError('PGN y FEN no coinciden')
                if moves[:len(accepted)]!=accepted: message='Lectura contradice historial oficial. Recoloca las piezas y pulsa Iniciar / resincronizar'
                elif len(moves)==len(accepted):
                    conflicts=conflicting_squares(req.snapshot,piece_snapshot(board))
                    message='Posicion fisica distinta; revisa '+', '.join(conflicts) if conflicts else 'Posicion sincronizada' if req.snapshot==piece_snapshot(board) else 'Posicion sin cambios claros; faltan casillas fiables'
                    synchronized=req.snapshot==piece_snapshot(board)
                elif len(moves)!=len(accepted)+1: message='Mas de una jugada sin confirmar; recoloca y reinicia reconocimiento'
                elif board.is_game_over(): message='Partida terminada'
                elif expected_required() and (not expected or moves[-1]!=expected): message='Espera o reproduce fisicamente la jugada recibida'
                else:
                    conflicts=conflicting_squares(req.snapshot,piece_snapshot(visual))
                    if conflicts: message='Lectura fisica contradice la propuesta; revisa '+', '.join(conflicts)
                    else: candidate=moves[-1]; message='Jugada candidata: '+candidate
            except (ValueError,TypeError) as e: message=str(e)
        # A complete independent snapshot can recover a speculative tracker's drift.
        # It never rewrites history: the only alternatives are the official board
        # and a unique one-ply legal successor, still subject to confirmation.
        if req.active and req.revision==revision and req.frame is not None and len(req.snapshot)==64 and '?' not in req.snapshot:
            match_raw=exact_successor(board,req.snapshot,piece_snapshot,expected_required(),expected)
            if match_raw=='':
                candidate=None;synchronized=True;message='Posicion sincronizada'
            elif match_raw is not None:
                candidate=match_raw;synchronized=False;message='Jugada candidata: '+candidate
            else:
                candidate=None;synchronized=False;message='Posicion fisica distinta: no coincide con una jugada legal'
        if candidate and req.snapshot and len(req.snapshot)==64 and '?' in req.snapshot:
            try:
                trial=board.copy();trial.push_uci(candidate)
                old=piece_snapshot(board);new=piece_snapshot(trial)
                if any(a!=b and r!=b for a,b,r in zip(old,new,req.snapshot)):
                    candidate=None;message='Espera una lectura fiable de las casillas movidas'
            except ValueError:
                candidate=None;message='Jugada visual no valida'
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
            voice_piece=voice_controller.promotion_piece(detected['base']) if voice_controller else None
            selected=expected[-1] if expected_required() else voice_piece or previous.get('selected')
            promotion={**detected,'selected':selected,'fixed':bool(expected_required() or voice_piece),'revision':revision}
            candidate=detected['base']+selected if selected and selected==detected['observed'] else None
            message='Selecciona pieza para coronar' if not selected else 'Coloca '+NAMES[selected]+' y espera lectura estable'
        else:
            if promotion and req.active and req.snapshot and (not candidate or candidate[:4]==promotion['base']) and req.snapshot!=piece_snapshot(board) and '?' in req.snapshot:
                message='Coronacion: lectura incierta; retira la mano y espera'
            else:promotion=None
            if candidate and len(candidate)==5:
                candidate=None;message='Coronacion: coloca la pieza y espera una lectura completa'
        try: gate.observe(req.client_id,req.sequence,candidate,message,active=req.active,frame=req.frame,snapshot=req.snapshot if req.revision==revision else '',synchronized=synchronized and req.revision==revision)
        except ValueError as e: raise HTTPException(409,str(e))
        maybe_rival()
        return status()
def choose_promotion(piece,rev):
    with lock:
        if not promotion or promotion['fixed'] or not gate.fresh() or not gate.active or revision!=rev or piece not in promotion['options']:
            raise ValueError('No hay coronacion elegible en esta posicion')
        promotion['selected']=piece;gate.candidate=None;gate.since=gate.clock();gate.samples=0;gate.frame=None;gate.clear_evidence()
        return status()
class PromotionChoice(BaseModel):
    piece:str;revision:int
@app.post('/api/promotion',dependencies=[Depends(auth)])
def promotion_api(req:PromotionChoice):
    try:return choose_promotion(req.piece,req.revision)
    except ValueError as e:raise HTTPException(409,str(e))

@app.post('/api/confirm',dependencies=[Depends(auth)])
def confirm_api():
    try: return confirm_with_feedback('web')
    except ValueError as e: raise HTTPException(409,str(e))
@app.post('/api/reset',dependencies=[Depends(auth)])
def reset_api(req:Reset):
    with reset_lock: return do_reset(req)
def do_reset(req:Reset):
    global game_id,game_date
    global board,mode,expected,revision,match,outbox,fault,lichess_pending,lichess_status,switching,confirmation,promotion,azure_result,lichess_result,local_result,action_feedback,robot_slot,robot_skip
    if not req.confirmed or req.mode not in ('local','engine','remote','lichess','azure'): raise HTTPException(400,'Confirma una partida nueva y selecciona modo')
    try:
        m={}
        if req.mode=='engine':
            if req.color not in ('white','black'):raise ValueError('Color invalido')
            m={'color':req.color}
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
            if robot_pending: raise ValueError('Trabajo de impresora pendiente; verifica o recupera primero')
            if outbox or lichess_pending: raise ValueError('Hay un envio pendiente; no reinicies hasta reconciliar')
            if req.mode in ('remote','lichess') and req.mode+':'+m['game'] in used_games: raise ValueError('Usa un ID de partida nuevo; no reutilices una partida iniciada')
            if mode=='azure' and (not azure_result or expected): raise ValueError('Termina o cancela la partida Azure antes de reiniciar')
            if mode=='lichess' and (not lichess_result or expected): raise ValueError('Finaliza primero la partida en Lichess')
            if switching: raise ValueError('Cambio de modo en curso')
            archive_confirmed()
            switching=True
        try:
            close_links()
            with lock:
                game_id,game_date = new_identity()
                if robot.real and (robot_slot or robot.inventory):
                    robot.disarm()
                    robot.note='Nueva partida: vacia cementerio, repone reservas y vuelve a armar en local'
                board=chess.Board(); mode=req.mode; match=m; expected=None; outbox=None; fault=''; lichess_pending=None; lichess_status=''; azure_result=None;lichess_result=None;local_result=None;action_feedback=None;promotion=None; gate.clear(); confirmation=None; revision+=1;robot_slot=0;robot.inventory.clear();robot_skip=None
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
        if mode!='engine' or local_turn() or board.is_game_over() or local_result or action_busy: raise HTTPException(409,'Solo se solicita una jugada en el turno de Stockfish')
        if expected: return status()
        try:
            with chess.engine.SimpleEngine.popen_uci(os.getenv('VISION_STOCKFISH','stockfish'),timeout=5) as engine: result=engine.play(board,chess.engine.Limit(time=.3))
            if result.move not in board.legal_moves: raise ValueError('Motor no devuelve jugada legal')
            expected=result.move.uci(); gate.candidate=None; gate.since=gate.clock(); save()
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


register_archive(sys.modules[__name__])
