const {JSDOM,VirtualConsole}=require('jsdom'),fs=require('fs'),assert=require('node:assert/strict'),cp=require('node:child_process'),readline=require('node:readline');
async function check(live){
 const child=live&&cp.spawn('python3',['-B','tests/owner_pipe.py'],{stdio:['pipe','pipe','inherit']});
 try{
 const it=live&&readline.createInterface({input:child.stdout})[Symbol.asyncIterator](),read=async()=>JSON.parse((await it.next()).value);
 const {key,html}=live?await read():{key:'',html:fs.readFileSync(process.argv[2],'utf8')};
 const errors=[],vc=new VirtualConsole();
 vc.on('jsdomError',e=>errors.push(e.message));
 const dom=new JSDOM(html,{runScripts:'dangerously',url:'http://127.0.0.1:4500/#'+key,virtualConsole:vc,beforeParse(w){
   w.scrollTo=()=>{};
   w.fetch=async(path,options)=>{
    assert(live);child.stdin.write(JSON.stringify({path,...options})+'\n');
    const r=await read();return {ok:r.status===200,status:r.status,json:async()=>r.value};
   };
 }});
 const w=dom.window,d=w.document,txt=()=>d.querySelector('main').textContent,wait=async()=>{
 for(let n=0;n<300&&w.eval('busy');n++)await new Promise(r=>setTimeout(r,5));
 assert.deepEqual(errors,[]);assert(!w.eval('busy'));};
 const click=async(op,id)=>{const b=d.querySelector('button[data-op="'+op+'"]'+(id===undefined?'':'[data-id="'+id+'"]'));assert(b,op+' '+id+' '+txt().slice(0,150));b.click();await wait()};
 const submit=async(op,obj)=>{let f=d.querySelector('form[data-op="'+op+'"]');assert(f);for(const k in obj)f.elements.namedItem(k).value=obj[k];f.querySelector('button').click();await wait()};
 await wait();assert.equal(d.querySelectorAll('.index button').length,7);
 await click('flip');assert(txt().includes('记录来源'));await click('move',-1);assert(txt().includes('才开灯'));
 await click('tab',1);await click('filter','语言');await click('filter','关系');assert.equal(d.querySelectorAll('article').length,2);
 await click('open',7);await click('tab',2);await click('quick','陶杯');assert(!txt().includes('弯月'));
 await click('tab',3);await click('yes');await click('approve');await click('tab',2);await click('quick','陶杯');assert(txt().includes('弯月'));
 await click('quick','唱片');assert(txt().includes('有时只听一首'));await click('open',7);await click('flip');assert(txt().includes('旧版'));
 await click('tab',4);assert(txt().includes('25.0%'));
 if(live){
 await submit('assess',{good:'两边接缝坐标怎么换算',bad:'修改纯色背景'});await click('approve');await click('pause');await click('resume');
 await click('tab',0);await submit('add',{note:'小城下了第一场雪。',tags:'小城',lenses:'时间,日常'});
 await click('tab',3);await click('approve');await click('tab',2);await submit('ask',{q:'小城'});assert(txt().includes('第一场雪'));
 await click('open',11);await submit('request',{note:'小城下了第二场雪。'});await click('tab',3);await click('no');await click('tab',2);await submit('ask',{q:'小城'});assert(txt().includes('第一场雪'));
 }
 await wait();w.close();console.log('PASS',live?'owner WSGI + SQLite':'standalone preview');
 }finally{if(child)child.stdin.end()}
}
(async()=>{await check(false);await check(true)})().catch(e=>{console.error(e);process.exitCode=1})
