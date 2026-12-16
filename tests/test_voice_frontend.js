// Node VM executes the actual destination resolver; Python bridge uses the
// actual backend voice matcher. Camera/microphone APIs are not simulated here.
const fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const root=path.resolve(__dirname,'..');
function harness() {
 const elements=new Map();
 function el(id){if(!elements.has(id))elements.set(id,{value:id==='navigationStart'?'A301':'',textContent:'',style:{},
  classList:{add(){},remove(){}},addEventListener(){},setAttribute(){}});return elements.get(id);}
 const state={routeRequests:[],speech:[],failSearch:false,failRoute:false};
 const window={addEventListener(){},feedbackAudio:{say:text=>state.speech.push(text)}, naturalNavigationController:{build:async()=>{const node=window.naturalLandmarkNavigationBridge.getSelectedDestination();if(state.failRoute)return false;state.routeRequests.push({destination:node.id});return true;}}};
 const context=vm.createContext({window,document:{getElementById:el},console:{error(){}},
  setTimeout,clearTimeout,
  fetch:async(url,options)=>{
   if(url.startsWith('/navigation/search')){
    if(state.failSearch)return {ok:false,status:503};
    const query=new URL(url,'http://local').searchParams.get('q');
    const data=JSON.parse(execFileSync('python3',['-c',
      'import json,sys;from navigation.destination_voice import search_voice;from services.natural_navigation_service import NaturalNavigationService;n,k=search_voice(sys.argv[1],NaturalNavigationService().catalog());print(json.dumps(dict(success=True,match_kind=k,results=n)))',query],{cwd:root,encoding:'utf8'}));
    return {ok:true,json:async()=>data};
   }
   if(url==='/navigation/route'){
    const body=JSON.parse(options.body);state.routeRequests.push(body);
    if(state.failRoute)return {ok:false,json:async()=>({success:false,error:'No path'})};
    const start={id:'A301',label:'A301',nx:.1,ny:.2};
    const dest={id:body.destination,label:body.destination,nx:.3,ny:.2};
    return {ok:true,json:async()=>({success:true,path:[start,dest],path_ids:[start.id,dest.id],start,destination:dest,total_distance_m:10})};
   }
   return {ok:true,json:async()=>({success:true,text:'Continue'})};
  }});
 vm.runInContext(fs.readFileSync(path.join(root,'static/js/navigation.js'),'utf8'),context);
 return {...state,state,api:window.navigationApi};
}
(async()=>{
 let count=0;
 for(const [query,expected,alternatives] of [
  ['A three hundred one','A301',[]],['A three zero one','A301',[]],
  ['A three hundred two','A302',[]],['A three zero four','A304',[]],
  ['Hall Start.','HALL_START',[]],['Please take me to Discussion Room','DISCUSSION_ROOM',[]],
  ['A303','A303',[]],['unrecognized destination','A301',['A three hundred one']],
  ['room','A302',['A three hundred two']],['hall','HALL_START',['Hall Start']],
 ]){
  const h=harness();assert.equal(await h.api.buildRouteFromSpeech(query,alternatives),true,query);
  assert.equal(h.state.routeRequests.length,1);assert.equal(h.state.routeRequests[0].destination,expected,query);
  assert.equal(h.api.getLastSpeechResolved().id,expected);count++;
 }
 for(const query of ['B31','A999','lab','right','left lobby']){
  const h=harness();assert.equal(await h.api.buildRouteFromSpeech(query),false,query);
  assert.equal(h.state.routeRequests.length,0);assert.ok(h.api.getLastSpeechError());count++;
 }
 let h=harness();h.state.failSearch=true;
 assert.equal(await h.api.buildRouteFromSpeech('A301'),false);assert.equal(h.api.getLastSpeechErrorType(),'service');count++;
 h=harness();h.state.failRoute=true;
 assert.equal(await h.api.buildRouteFromSpeech('A301'),false);assert.equal(h.api.getLastSpeechErrorType(),'route');
 assert.equal(h.api.getLastSpeechResolved().id,'A301');count++;
 h=harness();await h.api.buildRouteFromSpeech('A301');
 assert.equal(await h.api.buildRouteFromSpeech('A999'),false);
 assert.equal(h.api.getLastSpeechResolved(),null);assert.equal(h.state.routeRequests.length,1);count++;
 console.log(`PASS ${count} destination voice frontend/backend scenarios`);
})().catch(e=>{console.error(e);process.exitCode=1;});
