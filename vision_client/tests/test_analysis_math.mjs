import assert from 'node:assert/strict';
import test from 'node:test';
import {scoreText,whiteShare} from '../web/analysis_math.js';
test('sign and evaluation orientation',()=>{
  assert.equal(scoreText({cp:125,mate:null}),'+1.25');
  assert.equal(scoreText({cp:-80,mate:null}),'−0.80');
  assert.equal(whiteShare({cp:0}),50);
  assert.ok(whiteShare({cp:125})>50);
  assert.ok(whiteShare({cp:-80})<50);
});
test('mate and final result',()=>{
  assert.equal(scoreText({cp:null,mate:-3}),'−M3');
  assert.equal(whiteShare({mate:-3}),1);
  assert.equal(whiteShare({terminal:true,winner:'white'}),100);
  assert.equal(whiteShare({terminal:true,winner:null}),50);
  assert.equal(scoreText({terminal:true,result:'0-1'}),'0-1');
});

import {judgeMove,reviewSummary} from '../web/analysis_math.js';
test('move quality from the mover viewpoint and best move UCI',()=>{
 const before={expectation:.6,best_uci:'e2e4',best:'e4'};
 assert.equal(judgeMove(before,{expectation:.4},'e2e4',true).grade.id,'best');
 assert.equal(judgeMove(before,{expectation:.3},'d2d4',true).grade.id,'blunder');
 assert.equal(judgeMove(before,{expectation:.9},'e7e5',false).grade.id,'blunder');
 assert.equal(judgeMove(before,{expectation:.58},'d2d4',true).grade.id,'excellent');
 assert.equal(judgeMove(null,{expectation:.5},'d2d4',true),null);
});
test('review does not count unanalysed positions',()=>{
 const p=[{fen:'x w'},{fen:'x b',uci:'e2e4'},{fen:'x w',uci:'e7e5'}];
 const r=new Map([[0,{expectation:.5,best_uci:'e2e4'}],[1,{expectation:.51}]]);
 const s=reviewSummary(p,r);assert.equal(s.moves.size,1);assert.equal(s.sides[0].accuracy,100);assert.equal(s.sides[1].accuracy,null);
});
