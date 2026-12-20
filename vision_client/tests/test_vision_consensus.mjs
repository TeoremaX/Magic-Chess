import test from 'node:test';
import assert from 'node:assert/strict';
import {Consensus,validFit} from '../web/vision_consensus.js';
function row(i,p){const a=Array(13).fill((1-p)/12);a[i]=p;return a;}
function image(i,p){return Array.from({length:64},()=>row(i,p));}
test('recent repeated marginal labels, no history from official FEN',()=>{
 const c=new Consensus();assert.equal(c.observe(image(12,.75),100),' '.trim()+'.'.repeat(64));
 c.observe(image(12,.74),300);c.observe(image(12,.74),500);
 assert.equal(c.observe(image(12,.70),700),'.'.repeat(64));
 assert.equal(c.observe(image(4,.59),900),'?'.repeat(64)); // different weak label
 assert.equal(c.observe(image(4,.95),1100),'q'.repeat(64));
});
test('stale or invalid evidence never fills uncertain squares',()=>{
 const c=new Consensus();c.observe(image(12,.74),100);c.observe(image(12,.74),300);c.observe(image(12,.74),500);
 assert.equal(c.observe(image(12,.68),1800),'?'.repeat(64));
 c.clear();assert.equal(c.observe(image(12,.74),2000),'?'.repeat(64));
 assert.equal(c.observe([],2100),'');
});
test('board fit must be geometrically valid',()=>{
 const fit={corners:[[0,0],[10,0],[10,10],[0,10]],inliers:56,sigma:.4};
 assert.ok(validFit(fit));assert.ok(!validFit({...fit,inliers:39}));
 assert.ok(!validFit({...fit,sigma:.8}));assert.ok(!validFit({...fit,corners:[[0,0],[10,10],[0,10],[10,0]]}));
});
