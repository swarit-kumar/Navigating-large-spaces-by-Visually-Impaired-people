// Run with: node tests/test_frontend.js (no browser or packages required).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
let clock = 0;
let timers = new Map(); let nextTimer = 0;
const played = [];
const synth = {resume() {}, cancel() {}, speak(u) { played.push(u); }};
const win = {speechSynthesis: synth};
const context = vm.createContext({window:win, speechSynthesis:synth,
  SpeechSynthesisUtterance: function(text){this.text=text;},
  performance:{now:()=>clock}, console,
  setTimeout:(fn,ms)=>{const id=++nextTimer;timers.set(id,{fn,ms});return id;},
  setInterval:()=>0,
  clearTimeout:id=>timers.delete(id),
  FormData:class{append(){}}, navigator:{},
});
vm.runInContext(fs.readFileSync(path.join(root,'static/js/audio.js'),'utf8'), context);
const audio=win.feedbackAudio;
audio.say('Route ready.',{source:'navigation'});
audio.updateDetection({hazard_priority:3,should_speak:true,speech_text:'Stop. Wall ahead.'});
assert.equal(played.length,1);
played[0].onend();assert.equal(played[1].text,'Stop. Wall ahead.');
played[1].onend();
console.log('PASS navigation finishes before queued warning');

let resolveFetch; let fetches=0;
context.fetch=()=>{fetches++;return new Promise(resolve=>resolveFetch=resolve);};
vm.runInContext(fs.readFileSync(path.join(root,'static/js/obstacle.js'),'utf8'),context);
const api=win.obstacleApi;
const video={videoWidth:640,videoHeight:480};
const canvas={getContext:()=>({drawImage(){}}),toBlob:fn=>fn({})};
let results=0, stale=0;
const cb={onStart(){},onDetecting(){},onResult(){results++;},onError(e){throw e;},onStop(){},onStale(){stale++;}};
const controls={startBtn:{},stopBtn:{}};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 api.startDetectionLoop(video,canvas,cb,controls);await flush();
 assert.equal(fetches,1);
 // Stop/restart while request pending must not create another backend request.
 api.stopDetectionLoop(cb,controls);
 api.startDetectionLoop(video,canvas,cb,controls);await flush();
 assert.equal(fetches,1);
 resolveFetch({ok:true,json:async()=>({})});await flush();
 assert.equal(results,0);
 let scheduled=[...timers.values()].find(t=>t.ms<=200);
 assert.ok(scheduled);timers.clear();scheduled.fn();await flush();
 assert.equal(fetches,2);
 clock+=300;
 resolveFetch({ok:true,json:async()=>({})});await flush();
 assert.equal(results,1);
 scheduled=[...timers.values()].find(t=>t.ms<=200);
 assert.ok(scheduled,'completion schedules next capture without 900 ms wait');
 timers.clear();scheduled.fn();await flush();
 clock+=3000;
 resolveFetch({ok:true,json:async()=>({})});await flush();
 assert.equal(results,1);assert.ok(stale>0);
 api.stopDetectionLoop(cb,controls);
 console.log('PASS adaptive scheduling, single in-flight request, stop/restart, stale response rejection');
})().catch(e=>{console.error(e);process.exitCode=1;});
