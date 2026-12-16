const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
function setup() {
    let time = 0, cancels = 0;
    const played = [];
    const context = vm.createContext({window: {speechSynthesis: {
        resume() {}, cancel() { cancels++; }, speak(u) { played.push(u); u.onstart?.(); }
    }}, SpeechSynthesisUtterance: function(text) {this.text=text;}, performance: {now:()=>time}});
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/js/audio.js'),'utf8'),context);
    return {a:context.window.feedbackAudio,played,end:()=>played.at(-1).onend(),
        advance:ms=>time+=ms,cancels:()=>cancels};
}
const tests = {
    fifo_ignores_priority_and_retains_same_source_messages() {
        const t=setup();
        t.a.say('First.',{source:'navigation',priority:1});
        t.a.say('Second.',{source:'navigation',priority:1});
        t.a.say('Stop. Wall ahead.',{source:'wall',priority:99});
        assert.equal(t.played.length,1);
        t.end();t.end();t.end();
        assert.deepEqual(t.played.map(u=>u.text),['First.','Second.','Stop. Wall ahead.']);
        assert.equal(t.cancels(),0);
    },
    long_speech_scene_change_and_ttl_never_drop_accepted_messages() {
        const t=setup();let valid=true;
        t.a.say('Long navigation sentence.');
        t.a.say('Wall ahead.',{source:'wall',ttl:1,isValid:()=>valid});
        valid=false;t.advance(60000);t.a.invalidateDetection();t.a.setHazard(3);
        t.end();assert.equal(t.played.at(-1).text,'Wall ahead.');assert.equal(t.cancels(),0);
    },
    simultaneous_obstacle_wall_and_apriltag_are_all_spoken() {
        const t=setup();t.a.say('Current instruction.');
        t.a.updateDetection({speech_messages:[{source:'obstacle',text:'Chair left.'},{source:'wall',text:'Wall ahead. Slow down.'}]});
        t.a.say('Turn right.',{source:'natural-navigation'});
        t.end();t.end();t.end();t.end();
        assert.deepEqual(t.played.map(u=>u.text),['Current instruction.','Chair left.','Wall ahead. Slow down.','Turn right.']);
    },
    no_invented_warning_or_hazard_hold() {
        const t=setup();t.a.updateDetection({hazard_priority:3,should_speak:false});
        t.a.say('Continue forward.',{source:'natural-navigation'});
        assert.deepEqual(t.played.map(u=>u.text),['Continue forward.']);assert.equal(t.a.getState().routeHeld,'');
    },
   _duplicate_polling_does_not_grow_queue() {
        const t=setup();t.a.say('First.');
        for(let i=0;i<20;i++) t.a.say('Turn left.',{source:'navigation',force:true});
        assert.equal(t.a.getState().queued.length,1);
        t.end();t.end();assert.equal(t.played.length,2);
    },
    explicit_stop_finishes_current_sentence() {
        const t=setup();t.a.say('Playing.',{source:'navigation'});t.a.say('Waiting.',{source:'navigation'});
        t.a.cancelSource('navigation');t.a.reset();assert.equal(t.a.isSpeaking(),true);
        t.end();assert.equal(t.a.isSpeaking(),false);assert.equal(t.played.length,1);assert.equal(t.cancels(),0);
    },
    errors_advance_queue_and_duplicate_browser_callbacks_are_ignored() {
        const t=setup();const ended=[];t.a.say('First.',{onEnd:ok=>ended.push(ok)});t.a.say('Second.');
        const first=t.played[0];first.onerror();first.onend();
        assert.deepEqual(ended,[false]);assert.equal(t.played.length,2);assert.equal(t.played[1].text,'Second.');
    },
    detection_toggle_does_not_cut_current_audio() {
        const t=setup();t.a.updateDetection({should_speak:true,speech_text:'Wall ahead.'});
        t.a.say('Turn left.',{source:'navigation'});t.a.setDetectionEnabled(false);t.a.stopDetection();
        assert.equal(t.played.length,1);t.end();assert.equal(t.played[1].text,'Turn left.');assert.equal(t.cancels(),0);
    },
};
for(const [name,run] of Object.entries(tests)){run();console.log('PASS',name);}
