import test from 'node:test';
import assert from 'node:assert/strict';
import {lowLatencyProfile} from '../replay/obs.mjs';

const options='bframes=0 rc-lookahead=0 sync-lookahead=0 mbtree=0 sliced-threads=1 threads=4 keyint=15';
test('an existing simple profile must enable its custom low latency settings',()=>{
 const ini='[General]\nName=AE-Live-test\n[SimpleOutput]\nUseAdvanced=false\nx264Settings=keyint=250\nVBitrate=6000\n[Video]\nOutputCX=1920\nFPSCommon=120\n';
 const actual=lowLatencyProfile(ini);
 assert.match(actual,/^UseAdvanced=true$/m);assert.ok(actual.includes('x264Settings='+options));
 assert.match(actual,/^VBitrate=6000$/m);assert.match(actual,/^OutputCX=1920$/m);assert.match(actual,/^FPSCommon=120$/m);
 assert.equal(lowLatencyProfile(actual),actual);
});
test('older profiles missing the gate or options get both in SimpleOutput',()=>{
 const actual=lowLatencyProfile('[SimpleOutput]\nVBitrate=6000\n[Video]\nFPSCommon=60\n');
 const simple=actual.split('[Video]')[0];assert.match(simple,/^UseAdvanced=true$/m);assert.ok(simple.includes('x264Settings='+options));
});
test('only the streaming section is repaired and CRLF is retained',()=>{
 const actual=lowLatencyProfile('[Other]\r\nUseAdvanced=false\r\n[SimpleOutput]\r\nUseAdvanced=false\r\nx264Settings=old\r\n[Video]\r\nFPSCommon=60\r\n');
 assert.ok(actual.startsWith('[Other]\r\nUseAdvanced=false\r\n'));assert.ok(actual.includes('UseAdvanced=true\r\nx264Settings='+options+'\r\n'));assert.equal(actual.replaceAll('\r\n','').includes('\n'),false);
});
test('a malformed profile is not silently treated as a usable streaming profile',()=>{
 assert.throws(()=>lowLatencyProfile('[Video]\nFPSCommon=60\n'),/SimpleOutput/);
});
