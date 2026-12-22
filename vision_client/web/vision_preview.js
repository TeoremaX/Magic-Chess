import {validFit} from './vision_consensus.js';

// A rough fit may guide the camera framing, but is NEVER used as evidence for
// the referee. The library's AutoCrop also permits sigma <= 1.5 for proposals.
export function previewRoi(board,width,height){
  if(!Number.isFinite(width)||!Number.isFinite(height)||width<=0||height<=0||!validFit(board,1.5))return null;
  const xs=board.corners.map(c=>c[0]),ys=board.corners.map(c=>c[1]);
  const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
  if(right-left<32||bottom-top<32||right-left>2*width||bottom-top>2*height)return null;
  const x=Math.max(0,left),y=Math.max(0,top),w=Math.min(width,right)-x,h=Math.min(height,bottom)-y;
  return w>=32&&h>=32?{x,y,width:w,height:h}:null;
}

// readPosition already averages three frames. Observe those SAME detections
// rather than starting a competing inference loop or changing probabilities.
export function previewModel(model,onDetection){
  return {detect:async (...args)=>{
    const detection=await model.detect(...args);
    onDetection(detection);
    return detection;
  }};
}

const placement=fen=>typeof fen==='string'?fen.trim().split(/\s+/)[0]:'';
function squares(fen){
  const ranks=placement(fen).split('/');
  if(ranks.length!==8)return null;
  const expanded=ranks.map(r=>r.replace(/[1-8]/g,n=>'.'.repeat(Number(n))));
  return expanded.every(r=>r.length===8&&/^[.prnbqkPRNBQK]+$/.test(r))?expanded.join(''):null;
}
export function positionMatches(position,official){
  return !!position?.ok&&!!squares(position.fen)&&placement(position.fen)===placement(official);
}
export function positionDifferences(visual,official){
  const a=squares(visual),b=squares(official);
  if(!a||!b)return [];
  return [...a].flatMap((piece,i)=>piece===b[i]?[]:['abcdefgh'[i%8]+(8-Math.floor(i/8))]);
}
