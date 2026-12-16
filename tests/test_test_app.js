/* Interface contract test against a RUNNING disposable server.
   npm install --no-save linkedom
   BTP_DATA_DIR=<temporary folder> python app.py
   TEST_APP_URL=http://localhost:5000 node tests/test_test_app.js
   Creates its own layout; camera/TTS are controlled substitutes, HTTP/SQLite/AprilTags are real. */
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const assert = require('node:assert/strict');
const {parseHTML} = require('linkedom');
const base = process.env.TEST_APP_URL || 'http://127.0.0.1:5000';
const frameDir = process.env.TEST_FRAMES;
const wait = ms => new Promise(r => setTimeout(r, ms));

(async () => {
    const {document, window} = parseHTML(await (await fetch(base)).text());
    const $ = id => document.getElementById(id);
    Object.defineProperty(window.HTMLSelectElement.prototype, 'value', {
        get() {return [...this.options].find(o => o.selected)?.getAttribute('value') ?? this.options[0]?.getAttribute('value') ?? '';},
        set(value) {for (const o of this.options) o.removeAttribute('selected'); const option=[...this.options].find(o=>o.getAttribute('value')===String(value)); if(option) option.setAttribute('selected','');},
    });
    for (const input of document.querySelectorAll('input[type=checkbox]')) input.checked = input.hasAttribute('checked');
    const spoken = [], errors = [], intervals = [];
    let cookie = '', stoppedTracks = 0, frame = null, hazard = 0;
    const fakeVideo = $('video'); fakeVideo.videoWidth = 640; fakeVideo.videoHeight = 480; fakeVideo.play = async () => {};
    for (const canvas of document.querySelectorAll('canvas')) {
        canvas.getContext = () => ({drawImage(){}});
        canvas.toBlob = callback => callback(frame ? new Blob([frame], {type:'image/png'}) : null);
    }
    window.speechSynthesis = {resume(){}, cancel(){}, speak(u){spoken.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(), 20);}};
    const navigator = {mediaDevices:{enumerateDevices:async()=>[{kind:'videoinput',deviceId:'test',label:'Test camera'}],
        getUserMedia:async()=>({getTracks:()=>[{stop(){stoppedTracks++;}}]})}};
    const fetchApp = async (url, options = {}) => {
        if (url === '/detect') return new Response(JSON.stringify({hazard_priority:hazard, should_speak:false, wall:{feedback_state:hazard ? 'CENTER_CLOSE' : 'CLEAR'}, all_objects:[]}), {headers:{'Content-Type':'application/json'}});
        const result = await fetch(base + url, {...options, headers:{...options.headers, ...(cookie ? {Cookie:cookie} : {})}});
        const set = result.headers.get('set-cookie'); if (set) cookie = set.split(';')[0];
        return result;
    };
    const context = vm.createContext({document, window, navigator, fetch:fetchApp, FormData, Blob, AbortController, URLSearchParams,
        performance, SpeechSynthesisUtterance:function(text){this.text=text;}, confirm:()=>true,
        console:{...console,error:(...e)=>errors.push(e.join(' '))}, setTimeout, clearTimeout,
        setInterval:(fn,ms)=>{const timer=setInterval(fn,ms);intervals.push(timer);return timer;}, clearInterval});
    const root = path.resolve(__dirname, '..');
    for (const script of ['audio.js','obstacle.js','test_app.js']) vm.runInContext(fs.readFileSync(path.join(root,'static/js',script),'utf8'),context);
    async function until(check, description, timeout=8000) {
        const end=Date.now()+timeout;
        while(Date.now()<end) {if(check()) return;await wait(30);}
        throw new Error(`${description}: ${$('message').textContent} / ${$('sourceValue').textContent}`);
    }
    const click = id => $(id).dispatchEvent(new window.Event('click', {bubbles:true,cancelable:true}));
    const submit = id => $(id).dispatchEvent(new window.Event('submit', {bubbles:true,cancelable:true}));
    await until(()=>$('dataSummary').textContent.includes('checkpoints'),'initial render');
    $('layoutName').value='Interface test '+Date.now();click('newLayoutBtn');
    await until(()=>$('dataSummary').textContent.startsWith('0 checkpoints'),'new layout');await wait(80);
    click('recordStartBtn');await until(()=>!$('recordSaveBtn').disabled,'start recording');
    $('pointPhoto').checked=false;
    const names=['Entrance','Corner A','Corner B','Office'];
    for(let i=0;i<4;i++) {
        $('pointName').value=names[i];$('pointTags').value=String([42,7,99,2][i]);$('recordTurn').value=i>1?'left':'forward';
        submit('checkpointForm');await until(()=>$('recordSteps').children.length===i+1,'save checkpoint');await wait(60);
    }
    click('recordFinishBtn');await until(()=>$('recordStatus').textContent.startsWith('No active'),'finish recording');
    const data=await (await fetchApp('/data')).json();const ids=names.map(name=>Object.keys(data.graph.nodes).find(id=>data.graph.nodes[id].label===name));
    assert.equal(data.graph.edges.length,3);
    await wait(100);
    $('destinationSelect').value=ids[3];$('previewStart').value=ids[0];click('previewBtn');
    await until(()=>$('previewSteps').children.length===3,'forward preview');
    assert.match($('previewSteps').textContent,/Turn left/);
    await wait(80);$('destinationSelect').value=ids[0];$('previewStart').value=ids[3];click('previewBtn');
    await until(()=>$('previewSteps').textContent.includes('Turn right'),'reverse preview');
    await wait(80);$('editNode').value=ids[0];$('editNode').dispatchEvent(new window.Event('change'));
    $('editLabel').value='Entry';$('editAliases').value='front door';submit('nodeForm');
    await until(()=>$('nodeTable').textContent.includes('Entry'),'edit checkpoint');
    await wait(80);
    if(frameDir) {
        frame=fs.readFileSync(path.join(frameDir,'tag42.png'));
        $('destinationSelect').value=ids[3];click('navigateBtn');
        await until(()=>spoken.some(x=>x.includes('Starting navigation')),'spoken start acknowledgement');
        await until(()=>$('cameraStatus').textContent==='Running','start camera');
        for(let i=0;i<4;i++) {
            if(i===3) hazard=3;
            frame=fs.readFileSync(path.join(frameDir,`tag${[42,7,99,2][i]}.png`));
            await until(()=>$('locationValue').textContent===(i===0?'Entry':names[i]),'live AprilTag progress',15000);
            if(i===1||i===2) assert.match($('navigationInstruction').textContent,/Turn left/);
        }
        await until(()=>$('navigationInstruction').textContent.includes('Destination reached'),'arrival');
        await until(()=>spoken.some(x=>x.includes('Destination reached')),'spoken arrival during hazard');
        assert(spoken.some(x=>x.includes('Continue forward'))); assert(spoken.some(x=>x.includes('Turn left')));
        click('cameraStopBtn');await until(()=>$('cameraStatus').textContent==='Stopped','stop camera');
        assert.equal($('navigationInstruction').textContent,'No active route.');assert(stoppedTracks>0);
    }
    assert.deepEqual(errors,[]);
    intervals.forEach(clearInterval);
    console.log('PASS interface contract: forms, recording, data editing, forward/reverse preview'+(frameDir?', camera lifecycle, live tag progression, speech and arrival.':'.'));
    process.exit(0);
})().catch(e=>{console.error(e);process.exit(1);});
