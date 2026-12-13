import chess
from typing import Optional, Tuple


def grid_to_bitboard(grid_8x8: list[list[bool]]) -> int:
    """Convierte matriz booleana [fila 0..7][col 0..7] (a1..h8) en bitboard de python-chess."""
    bb = 0
    for rank in range(8):
        for file in range(8):
            if grid_8x8[rank][file]:
                bb |= 1 << (rank * 8 + file)
    return bb


class ChessArbiter:
    def __init__(self) -> None:
        self.board = chess.Board()
        self.lifted_origin: Optional[int] = None
        self.lifted_enemy_target: Optional[int] = None
        self.pending_promotion: Optional[Tuple[int, int]] = None

    def reset(self) -> None:
        self.board.reset()
        self.lifted_origin = None
        self.lifted_enemy_target = None
        self.pending_promotion = None

    def sync_external_move(self, uci_move: str) -> dict:
        """Registra una jugada recibida de Lichess o Stockfish."""
        move = chess.Move.from_uci(uci_move)
        is_capture = self.board.is_capture(move)
        self.board.push(move)
        self.lifted_origin = None
        self.lifted_enemy_target = None
        return {
            "uci": uci_move,
            "is_capture": is_capture,
            "is_castling": self.board.is_castling(move),
            "in_check": self.board.is_check(),
            "game_over": self.board.is_game_over(),
            "result": self.board.result() if self.board.is_game_over() else None,
        }

    def update_sensors(self, physical_bb: int) -> dict:
        """
        Procesa el estado estable de los 64 sensores Hall tras un movimiento humano libre.
        Devuelve un diccionario con el estado: 'IDLE', 'MOVING', 'LEGAL_MOVE', 'PROMOTION_REQUIRED' o 'ILLEGAL'.
        """
        if self.pending_promotion:
            return {"status": "PROMOTION_REQUIRED"}

        expected_bb = self.board.occupied
        if physical_bb == expected_bb:
            self.lifted_origin = None
            self.lifted_enemy_target = None
            return {"status": "IDLE"}

        removed_bb = expected_bb & ~physical_bb
        added_bb = physical_bb & ~expected_bb
        removed_sqs = list(chess.SquareSet(removed_bb))
        added_sqs = list(chess.SquareSet(added_bb))

        # Fase intermedia: el humano aún tiene una o dos piezas levantadas en la mano
        if len(removed_sqs) == 1 and len(added_sqs) == 0:
            sq = removed_sqs[0]
            piece = self.board.piece_at(sq)
            if piece and piece.color == self.board.turn:
                self.lifted_origin = sq
                return {"status": "MOVING", "origin": chess.square_name(sq)}
            elif self.lifted_origin is not None:
                # Levantó primero la pieza rival que va a capturar
                self.lifted_enemy_target = sq
                return {"status": "MOVING", "target": chess.square_name(sq)}

        if len(removed_sqs) == 2 and len(added_sqs) == 0 and self.lifted_origin in removed_sqs:
            other = [s for s in removed_sqs if s != self.lifted_origin][0]
            piece = self.board.piece_at(other)
            if piece and piece.color != self.board.turn:
                self.lifted_enemy_target = other
                return {"status": "MOVING", "capture_target": chess.square_name(other)}

        # Reconstrucción de jugada candidata cuando posa la pieza
        candidate: Optional[chess.Move] = None

        # 1. Movimiento normal (1 origen -> 1 destino vacío)
        if len(removed_sqs) == 1 and len(added_sqs) == 1:
            candidate = chess.Move(removed_sqs[0], added_sqs[0])

        # 2. Captura (1 origen desaparece, destino ya estaba ocupado y vuelve a estarlo)
        elif len(removed_sqs) == 1 and len(added_sqs) == 0 and self.lifted_origin == removed_sqs[0]:
            if self.lifted_enemy_target is not None:
                candidate = chess.Move(self.lifted_origin, self.lifted_enemy_target)
            else:
                # Si quitó la rival y posó la suya en el mismo ciclo de muestreo
                captures = [
                    m for m in self.board.legal_moves
                    if m.from_square == self.lifted_origin and self.board.is_capture(m)
                ]
                if len(captures) == 1:
                    candidate = captures[0]

        # 3. Enroque (Rey y Torre cambian simultáneamente)
        elif len(removed_sqs) == 2 and len(added_sqs) == 2:
            for m in self.board.legal_moves:
                if self.board.is_castling(m) and m.from_square in removed_sqs and m.to_square in added_sqs:
                    candidate = m
                    break

        # 4. Captura al paso (2 desaparecen, 1 aparece)
        elif len(removed_sqs) == 2 and len(added_sqs) == 1:
            for m in self.board.legal_moves:
                if self.board.is_en_passant(m) and m.from_square in removed_sqs and m.to_square == added_sqs[0]:
                    candidate = m
                    break

        if candidate is None:
            return {"status": "MOVING"}

        # Comprobar si es coronación
        promo_queen = chess.Move(candidate.from_square, candidate.to_square, promotion=chess.QUEEN)
        if promo_queen in self.board.legal_moves:
            self.pending_promotion = (candidate.from_square, candidate.to_square)
            return {"status": "PROMOTION_REQUIRED"}

        if candidate in self.board.legal_moves:
            uci = candidate.uci()
            self.board.push(candidate)
            self.lifted_origin = None
            self.lifted_enemy_target = None
            return {
                "status": "LEGAL_MOVE",
                "uci": uci,
                "in_check": self.board.is_check(),
                "game_over": self.board.is_game_over(),
                "result": self.board.result() if self.board.is_game_over() else None,
            }

        return {"status": "ILLEGAL", "attempted": candidate.uci()}

    def confirm_promotion(self, piece_char: str) -> dict:
        if not self.pending_promotion:
            return {"status": "ERROR"}
        promo_map = {"q": chess.QUEEN, "r": chess.ROOK, "b": chess.BISHOP, "n": chess.KNIGHT}
        orig, dest = self.pending_promotion
        move = chess.Move(orig, dest, promotion=promo_map.get(piece_char.lower(), chess.QUEEN))
        self.pending_promotion = None
        if move in self.board.legal_moves:
            self.board.push(move)
            return {"status": "LEGAL_MOVE", "uci": move.uci()}
        return {"status": "ILLEGAL"}