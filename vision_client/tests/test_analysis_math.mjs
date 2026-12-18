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
