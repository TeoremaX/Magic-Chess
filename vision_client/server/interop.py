"""MQTT v2.0: payload compatible with Magic-Chess original, sequence in topic."""
import re, time
import chess
PROMOTIONS={chess.QUEEN:'queen',chess.ROOK:'rook',chess.BISHOP:'bishop',chess.KNIGHT:'knight'}

def identifier(s):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', s or ''): raise ValueError('ID invalido (letras, numeros, guiones)')
    return s

def topic(game, board, seq):
    return f'magic/v2/games/{identifier(game)}/moves/{identifier(board)}/{seq}'

def make_event(board, move, board_id):
    if move not in board.legal_moves: raise ValueError('Jugada ilegal')
    name=chess.square_name
    pairs=[{'from':name(move.from_square),'to':name(move.to_square)}]; removals=[]
    if board.is_en_passant(move): removals=[{'at':name(move.to_square+(-8 if board.turn else 8))}]
    elif board.is_capture(move): removals=[{'at':name(move.to_square)}]
    castle=board.is_castling(move)
    if castle:
        rank=0 if board.turn else 7; kingside=move.to_square>move.from_square
        pairs.append({'from':name(chess.square(7 if kingside else 0,rank)),'to':name(chess.square(5 if kingside else 3,rank))})
    after=board.copy(stack=False); after.push(move)
    return {'event_type':'move','timestamp':int(time.time()),'board_id':board_id,'atomic_actions':{'moves':pairs,'removals':removals},'game_context':{'is_castling':castle,'is_en_passant':board.is_en_passant(move),'promoted_to':PROMOTIONS.get(move.promotion),'is_check':after.is_check(),'is_mate':after.is_checkmate()}}

def decode(board, payload, peer):
    if not isinstance(payload,dict) or payload.get('event_type')!='move' or payload.get('board_id')!=peer: raise ValueError('Evento/autor remoto invalido')
    context=payload.get('game_context',{})
    if not isinstance(context,dict): raise ValueError('Contexto invalido')
    for m in board.legal_moves:
        e=make_event(board,m,peer)
        if e['atomic_actions']==payload.get('atomic_actions') and e['game_context']['promoted_to']==context.get('promoted_to','queen' if m.promotion else None): return m
    raise ValueError('Acciones remotas no corresponden a una jugada legal')
