export function scoreText(e) {
  if (!e) return '—';
  if (e.terminal) return e.result || '—';
  if (e.mate !== null && e.mate !== undefined) return (e.mate >= 0 ? '+' : '−') + 'M' + Math.abs(e.mate);
  if (!Number.isFinite(e.cp)) return '—';
  return e.cp === 0 ? '0.00' : (e.cp > 0 ? '+' : '−') + (Math.abs(e.cp)/100).toFixed(2);
}
export function whiteShare(e) {
  if (!e) return 50;
  if (e.terminal) return e.winner === 'white' ? 100 : e.winner === 'black' ? 0 : 50;
  if (e.mate !== null && e.mate !== undefined) return e.mate > 0 ? 99 : 1;
  return Number.isFinite(e.cp) ? 50 + 49*Math.tanh(e.cp/400) : 50;
}
