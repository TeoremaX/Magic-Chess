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

// Estimated outcome expectation (white perspective), not the proprietary
// accuracy/rating of any external chess platform. Only completed samples count.
export const grades=[
  {id:'best',name:'Mejor',symbol:'★',color:'#83bfa0'},
  {id:'excellent',name:'Excelente',symbol:'!',color:'#84b896'},
  {id:'good',name:'Buena',symbol:'✓',color:'#a7bd79'},
  {id:'inaccuracy',name:'Imprecisión',symbol:'?!',color:'#ddc181'},
  {id:'mistake',name:'Error',symbol:'?',color:'#e4a36f'},
  {id:'blunder',name:'Error grave',symbol:'??',color:'#e2847a'},
];
export function expectation(e){
  if(!e)return null;
  if(e.terminal)return e.winner==='white'?1:e.winner==='black'?0:.5;
  if(Number.isFinite(e.expectation))return Math.min(1,Math.max(0,e.expectation));
  // Older engine responses: monotone approximate fallback, not calibrated WDL.
  if(Number.isFinite(e.mate))return e.mate>0?1:0;
  if(Number.isFinite(e.cp))return 1/(1+Math.exp(-e.cp/180));
  return null;
}
export function judgeMove(before,after,uci,white){
  const a=expectation(before),b=expectation(after);
  if(a===null||b===null||!uci)return null;
  const best=before.best_uci===uci;
  const loss=best?0:Math.max(0,(white?a-b:b-a)*100);
  const grade=grades[best?0:loss<=2+1e-8?1:loss<=5+1e-8?2:loss<=10+1e-8?3:loss<=20+1e-8?4:5];
  return {grade,loss,accuracy:100*Math.exp(-loss/30),best:before.best,best_uci:before.best_uci,played:uci};
}
export function reviewSummary(positions,results){
  const sides=[{n:0,accuracy:0,loss:0,counts:{}},{n:0,accuracy:0,loss:0,counts:{}}],moves=new Map();
  for(let i=1;i<positions.length;i++){
    const white=positions[i-1].fen.split(' ')[1]==='w';
    const j=judgeMove(results.get(i-1),results.get(i),positions[i].uci,white);
    if(!j)continue;moves.set(i,j);
    const side=sides[white?0:1];side.n++;side.accuracy+=j.accuracy;side.loss+=j.loss;
    side.counts[j.grade.id]=(side.counts[j.grade.id]||0)+1;
  }
  for(const s of sides){s.accuracy=s.n?s.accuracy/s.n:null;s.loss=s.n?s.loss/s.n:null;}
  return {sides,moves};
}
