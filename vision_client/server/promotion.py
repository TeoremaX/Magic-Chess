"""Manual promotion selection never overrides actual camera piece recognition."""
import chess
PIECES=('q','r','b','n')
NAMES={'q':'Dama','r':'Torre','b':'Alfil','n':'Caballo'}
def snapshot(board):
    return ''.join(board.piece_at(i).symbol() if board.piece_at(i) else '.' for i in chess.SQUARES)
def detect(board,observed):
    if len(observed)!=64 or any(c not in 'bknpqrBKNPQR.' for c in observed):return None
    for move in board.legal_moves:
        if not move.promotion:continue
        after=board.copy(stack=False);after.push(move)
        exact=snapshot(after)
        pawn='P' if board.turn else 'p'
        unpromoted=exact[:move.to_square]+pawn+exact[move.to_square+1:]
        if observed in (exact,unpromoted):
            base=move.uci()[:4]
            return {'base':base,'options':list(PIECES),'observed':move.uci()[-1] if observed==exact else None}
    return None
