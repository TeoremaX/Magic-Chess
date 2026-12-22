// Short, independent history of camera probabilities (a1..h8). No expected-FEN bias.
// A confident current frame is accepted immediately; marginal labels need repeated,
// recent agreement INCLUDING the current top label. Never carry a stale label
// across a detected change, loss of fit, pause, or a revision change.
const labels='bknpqrBKNPQR.';
export function validFit(f,maxSigma=0.6){
  if(!f||f.inliers<40||!Number.isFinite(f.sigma)||f.sigma>maxSigma||f.corners?.length!==4||!f.corners.every(c=>c.length===2&&c.every(Number.isFinite)))return false;
  const t=f.corners.map((a,i)=>{const b=f.corners[(i+1)%4],c=f.corners[(i+2)%4];return(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]);});
  return t.every(x=>x>0)||t.every(x=>x<0);
}
function top(row){
  if(!row||row.length!==13||!Array.from(row).every(p=>Number.isFinite(p)&&p>=0&&p<=1))return null;
  let a=-1,b=-1,i=-1;
  for(let j=0;j<13;j++){const v=row[j];if(v>a){b=a;a=v;i=j;}else if(v>b)b=v;}
  return {i,p:a,margin:a-b};
}
export class Consensus{
  constructor(){this.clear();}
  clear(){this.frames=[];this.last=null;}
  observe(update,now){
    if(!Array.isArray(update)||update.length!==64){this.clear();return '';}
    if(this.last!==null&&(now<=this.last||now-this.last>1000))this.clear();
    const latest=update.map(top);
    this.last=now;this.frames.push({now,latest});
    this.frames=this.frames.filter(f=>now-f.now<=1600).slice(-5);
    return latest.map((r,i)=>{
      if(!r)return '?';
      if(r.p>=.75&&r.margin>=.20)return labels[r.i];
      if(r.p<.55||r.margin<.12||this.frames.length<3)return '?';
      const history=this.frames.map(f=>f.latest[i]).filter(Boolean);
      // A clearly contradictory observation invalidates temporal evidence.
      if(history.some(t=>t.i!==r.i&&t.p>=.65&&t.margin>=.15))return '?';
      const peers=history.filter(t=>t.i===r.i&&t.p>=.60&&t.margin>=.14);
      if(peers.length>=3&&peers.length/history.length>=.75&&peers.reduce((a,t)=>a+t.p,0)/peers.length>=.72)return labels[r.i];
      return '?';
    }).join('');
  }
}
