import test from 'node:test';
import assert from 'node:assert/strict';
import {previewRoi,previewModel,positionMatches,positionDifferences} from '../web/vision_preview.js';
import {validFit} from '../web/vision_consensus.js';
const official='rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const mistaken='r1b1kbnr/pp1p1ppp/8/8/8/8/PPPPPPPP/RNB1KBNR';
const board={corners:[[100,80],[500,100],[520,480],[80,450]],inliers:50,sigma:.4};
test('preview bounds use camera pixels and clip at the frame',()=>{
 assert.deepEqual(previewRoi(board,640,480),{x:80,y:80,width:440,height:400});
 assert.deepEqual(previewRoi(board,500,450),{x:80,y:80,width:420,height:370});
 assert.equal(previewRoi(board,0,480),null);
 assert.equal(previewRoi(null,640,480),null);
 assert.equal(previewRoi({...board,corners:[[700,80],[900,80],[900,200],[700,200]]},640,480),null);
});
test('rough geometry is visual guidance only; invalid fits show no box',()=>{
 const rough={...board,sigma:1.2};
 assert.ok(previewRoi(rough,640,480));assert.equal(validFit(rough),false);
 assert.equal(previewRoi({...board,sigma:1.6},640,480),null);
 assert.equal(previewRoi({...board,inliers:39},640,480),null);
 assert.equal(previewRoi({...board,corners:[[100,80],[520,480],[500,100],[80,450]]},640,480),null);
});
test('initial synchronization still requires the exact official placement',()=>{
 assert.equal(positionMatches({ok:true,fen:official},official),true);
 assert.equal(positionMatches({ok:true,fen:official.split(' ')[0]+' b - - 0 1'},official),true);
 assert.equal(positionMatches({ok:true,fen:mistaken},official),false);
 assert.equal(positionMatches({ok:false,fen:official},official),false);
 assert.equal(positionMatches({ok:true,fen:'invalid'},'invalid'),false);
 assert.deepEqual(positionDifferences(mistaken,official),['b8','d8','c7','e7','d1']);
 assert.deepEqual(positionDifferences(official,official),[]);
 assert.deepEqual(positionDifferences('invalid',official),[]);
});
test('preview taps the original inference, without changing its input or result',async()=>{
 const detection={board,update:[[.1,.9]]},video={},seen=[];
 const model={async detect(...args){assert.equal(this,model);assert.deepEqual(args,[video,null]);return detection;}};
 const reader=previewModel(model,d=>seen.push(d));
 assert.equal(await reader.detect(video,null),detection);
 assert.deepEqual(seen,[detection]);
});
