"use strict";
const $=id=>document.getElementById(id);
const copy=(id,text)=>{$(id).textContent=text};
const el=(tag,body,cls)=>{let n=document.createElement(tag);if(body!=null)n.textContent=body;if(cls)n.className=cls;return n};
let token=location.hash.slice(1);
try{
  if(token)sessionStorage.setItem("page-key",token);
  else token=sessionStorage.getItem("page-key");
  if(token)history.replaceState(null,"",location.pathname);
}catch{}
let current={},pending=null,mode="direct",busy=false,last="",channel=1;
function tell(v,bad=false){copy("status",v);$("status").classList.toggle("error",bad)}
function focusBox(id){$(id).scrollIntoView({block:"start",behavior:"smooth"})}
function switchMode(v){
 mode=current.helper?v:"direct";
 $("manual").hidden=mode!=="direct";$("single").hidden=!$("manual").hidden;
 $("natural").classList.toggle("marked",mode==="sentence");
 $("hand").classList.toggle("marked",mode==="direct")
}
async function request(op,extra={}){
 let response=await fetch("/api",{method:"POST",headers:{"X-Desk":token,"Content-Type":"application/json"},
     body:JSON.stringify(op==="quit"?{op}:{window:current.window,op,...extra}),cache:"no-store",referrerPolicy:"no-referrer"});
 let r=await response.json();if(!response.ok)throw Error(r.error);return r
}
function hideConfirm(){pending=null;$("compose").hidden=false;$("confirm").hidden=true}
function clearProbe(){$("result").hidden=true;copy("cost","");copy("reply","");$("answer").value=""}
const stateText={active:"使用中",held:"已暂停",retired:"已撤下",replaced:"曾经"};
function showHistory(){
 let list=$("past"),filter=$("filter").value.trim().toLowerCase();list.replaceChildren();
 let rows=(current.rows||[]).filter(d=>[d.subject,d.note,...d.refs,...d.triggers].join(" ").toLowerCase().includes(filter));
 if(!rows.length)list.append(el("li",filter?"换个词，或清空搜索看看。":"这里会留下你确认过的每一版。","empty"));
 for(let r of rows){
   let li=el("li",null,r.state);li.append(el("span",stateText[r.state]+"　·　"+r.when+"　#"+r.id),el("strong",r.subject),el("p",r.note));
   let detail=el("details");detail.append(el("summary","问法与来源"),el("p","提到「"+r.triggers.join("、")+"」时核对。"));
   if(!r.refs.length)detail.append(el("p","本人在此页确认。"));else for(let s of r.refs)detail.append(el("code",s));
   li.append(detail);
   const actions=el("div",null,"options");
   function button(text,fn){const b=el("button",text);b.onclick=fn;actions.append(b)}
   if(r.state==="active"||r.state==="held"){
     button("核对",()=>{clearProbe();$("question").value=r.triggers[0];focusBox("review");$("question").focus({preventScroll:true})});
     if(r.facet==="note")button("修订",()=>{
       if(pending)return tell("请先完成或取消正在核对的记录。",true);
       switchMode("direct");$("subject").value=r.subject;$("triggers").value=r.triggers.slice(1).join("、");
       $("notein").value=r.note;$("exclude").value="";focusBox("editor");$("notein").focus({preventScroll:true});
       tell("请改成现在认可的说法。保持原主题，再核对一次。")
     });
     let rest=r.state==="held";button(rest?"恢复使用":"暂停",()=>change(rest?"resume":"pause",r));
     if(!rest)button("撤下",()=>change("withdraw",r));
   }
   li.append(actions);list.append(li);
 }
}
function change(op,r){
 let verb={pause:"暂停后这一条将不再被召回，历史仍可查看。",resume:"恢复后，客户端可以按主题查到这一版。",withdraw:"撤下后，当前说法不再提供给客户端。旧版不会复活，历史仍会保留。"}[op];
 if(confirm("「"+r.subject+"」"+verb+"\n继续吗？"))run(op,{id:r.id,confirmed:true},()=>{hideConfirm();clearProbe();tell("已更新当前版本。")})
}
function show(r){
 if(current.window&&current.window!==r.window){hideConfirm();clearProbe();$("snippet").hidden=true}
 current=r;
 $("welcome").hidden=r.ready;$("book").hidden=!r.ready;
 if(!r.ready){copy("location",r.home);return}
 copy("number","本机 · 窗口 "+String(channel).padStart(2,"0"));
 copy("quantity",r.rows.filter(v=>v.state==="active").length);
 copy("helper",r.helper?"移除称呼插件":"开启称呼插件");
 $("helper").hidden=!r.available;$("modes").hidden=!r.helper;$("hint").hidden=!(r.suggested&&r.available);
 switchMode(mode);copy("path",r.home);showHistory();
 if(r.config){$("snippet").hidden=false;copy("snippet",JSON.stringify(r.config,null,2))}
 if(r.backup)copy("saved","已核验 · "+r.backup);
}
async function run(op,args={},then){
 if(busy)return;busy=true;document.querySelectorAll("button").forEach(b=>b.disabled=true);
 try{
    const r=await request(op,args);
    tell("");if(r.ready!=null)show(r);if(then)then(r);
 }catch(e){
    if(op==="decide")hideConfirm();
    let msg=e.name==="TypeError"?"连接中断。请保留输入，检查启动窗口，再点刷新。已确认过的资料可在历史中核对。":e.message;
    tell(msg,true);if(!$("status").getBoundingClientRect().height||$("status").getBoundingClientRect().top>innerHeight)focusBox("status");
 }finally{busy=false;document.querySelectorAll("button").forEach(b=>b.disabled=false)}
}
function renderExclusions(d){
 const terms=d.exclusions, target=$("terms");
 target.replaceChildren();
 $("coverage").hidden=terms.length<=48;
 if(terms.length<=48){
   copy("terms",terms.length?"本次停用　"+terms.join("、"):"没有新增停用词。");
   return
 }
 copy("coverage","提到「"+d.subject+"」时，会核对旧称呼和把话归给当事人的说法。共 "+terms.length+" 个词句，可能误拦。可展开核对，也可取消后直接填写。");
 const labels=[d.subject,"他","她","这","那"];
 const groups=new Map();
 for(const t of terms){
   const key=labels.find(s=>t.startsWith(s))||"";
   if(!groups.has(key))groups.set(key,[]);
   groups.get(key).push(t)
 }
 for(const [key,items] of groups){
   const parent=el("details"),body=el("p",items.join("、"));
   const name=key?"以「"+key+"」开头":"其他相关称呼";
   parent.append(el("summary",name+"　"+items.length+" 项"),body);
   target.append(parent);
 }
}
function openPreview(r){
 let d=r.confirm;pending=d.proposal;last=d.triggers[0];copy("confirmSubject",d.subject);
 copy("previous",d.previous?"此前　"+d.previous+"　确认后仅保留在历史里。":"没有正在使用的旧版。");
 copy("explain",d.reinstate?"将重新启用「"+d.reinstate+"」。":d.locators.length?"根据你在旧窗口的纠正整理。这是一条供你核对的草稿，并非他人的自述。":"确认后，只有当前版本可按主题召回。");
 copy("note",d.note);copy("tokens","遇到这些问法时核对　"+d.triggers.join("、"));
 renderExclusions(d);
 $("locators").replaceChildren(...d.locators.map(s=>el("code",s)));
 $("details").open=false;$("compose").hidden=true;$("confirm").hidden=false;
 focusBox("editor")
}
$("create").onclick=()=>run("create",{confirmed:true},()=>tell("已建立独立空库。先写一句现在想记住的话。"));
$("helper").onclick=()=>run("helper",{enabled:!current.helper},r=>{
 hideConfirm();switchMode(r.helper?"sentence":"direct");tell(r.helper?"称呼插件只在本窗口开启。":"已移除插件，已经确认的资料仍然保留。")
});
$("prior").onclick=()=>run("helper",{enabled:true},()=>queueMicrotask(()=>run("preview",{kind:"hint"},openPreview)));
$("natural").onclick=()=>switchMode("sentence");$("hand").onclick=()=>switchMode("direct");
$("preview").onclick=()=>run("preview",mode==="direct"?{kind:mode,subject:$("subject").value,note:$("notein").value,triggers:$("triggers").value,exclude:$("exclude").value}:{kind:mode,sentence:$("sentence").value},openPreview);
$("yes").onclick=()=>run("decide",{proposal:pending,yes:true},r=>{
 hideConfirm();clearProbe();for(let key of ["sentence","subject","notein","triggers","exclude","filter"])$(key).value="";
 showHistory();$("question").value=last;focusBox("review");tell("已确认。换个窗口，看看现在会带入哪条资料。")
});
$("no").onclick=()=>run("decide",{proposal:pending,yes:false},()=>{hideConfirm();tell("没有保存。可以继续修改。")});
$("new").onclick=()=>run("new",{},()=>{channel++;copy("number","本机 · 窗口 "+String(channel).padStart(2,"0"));tell("已换窗。上一窗口的插件权限已关闭。")});
$("probe").onclick=()=>run("probe",{query:$("question").value,answer:$("answer").value},r=>{
 let a=r.result;copy("cost",a.units+" 字节");$("result").hidden=false;
 $("result").classList.toggle("review",a.status==="review");
 copy("decision",a.status==="skip"?"按要求跳过":a.status==="review"?"已拦住这句回复":a.checked?"已检查，未命中停用词":"本轮可见的资料");
 copy("reply",a.notes.join("\n")||(a.decision==="abstain"?"暂停或有冲突，先不作答。":a.decision==="budget"?"超出本轮长度，请把主题缩短。":"没有带入个人资料。"));
 copy("info",a.status==="review"?"请改用核准的说法。":"这是实际检索结果。词语检查无法判断所有语义。")
});
$("refresh").onclick=()=>run("state",{},()=>{clearProbe();tell("已重新读取原库。")});
$("filter").oninput=showHistory;
$("copy").onclick=()=>run("backup",{},()=>tell("新备份通过完整性检查。原库未变。"));
$("config").onclick=()=>run("config");$("quit").onclick=()=>run("quit",{},()=>{
 try{sessionStorage.removeItem("page-key")}catch{}
 token="";document.querySelector("main").replaceChildren();$("closed").showModal();
 $("closed").oncancel=e=>e.preventDefault()
});
run("state");
