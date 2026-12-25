"use strict";
const $=id=>document.getElementById(id);
let token=location.hash.slice(1);
try{
  if(token) sessionStorage.setItem("desk",token);
  else token=sessionStorage.getItem("desk");
  if(token) history.replaceState(null,"",location.pathname);
}catch{}
let state={},confirmed=null,direct=false,busy=false;
const copy=(id,str)=>{$(id).textContent=str};
function tell(str,error=false){
  copy("status",str);
  $("status").classList.toggle("error",error);
  if(error)$("status").scrollIntoView({block:"center"});
}
function view(r){
  state=r;
  copy("number","本地 · 窗口 "+String(r.window).padStart(2,"0"));
  copy("active",r.active.replace(/^本人目前希望被称作|。$/g,""));
  copy("atoggle",r.helper?"移除":r.installed?"开启":"装回并开启");
  copy("astate",r.helper?"当前窗口已开启。移除后，确认过的资料仍然保留。":r.installed?"已安装，当前窗口关闭。":"已移除。可以直接填写新称呼。");
  copy("htoggle",r.wave?"停用":"开启");
  copy("trace","本次试用共模拟 "+r.count+" 次更新"+(r.count?"　"+r.steps.join(" → "):""));
  copy("draft",direct?"预览新称呼":r.helper?"预览这次纠正":r.installed?"开启称呼插件并预览":"装回称呼插件并预览");
  copy("hint",direct?"直接填写，本人确认后才保存。":"只在本窗口读取这句话。你确认后才保存。");
  const list=$("past");list.replaceChildren();
  r.history.forEach(row=>{
    const li=document.createElement("li"),when=document.createElement("span"),text=document.createElement("p");
    li.className=row.state;when.textContent=(row.state==="active"?"当前":"当时")+"　·　"+row.when;
    text.textContent=row.note;li.append(when,text);list.append(li);
  });
  const a=r.latest;
  $("result").classList.toggle("review",a?.status==="review");
  copy("decision",!a?"还没有试过":({ready:"通过检查",review:"已拦住旧说法",skip:"按要求不查",stale:"资料有更新"})[a.status]||"未发送");
  copy("reply",!a?"等你说第一句话。":a.reply||(a.status==="skip"?"这一轮不带入个人资料。":a.status==="review"?"已停下这句回复，请换个说法。":"请使用新资料再试一次。"));
  copy("basis",a?.note?"依据　"+a.note:"");
  copy("cost",a?"本轮带入 "+a.bytes+" 字节"+(a.wave==="verified"?"　·　模拟回读通过":""):"");
  if(r.confirm){
    confirmed=r.confirm.proposal;
    copy("note",r.confirm.note);
    copy("replaces",r.confirm.reinstate?"将重新启用「"+r.confirm.reinstate+"」。上次的决定仍可在历史里查看。":r.confirm.previous?"之前的记录会保留在历史里。":"这条说法会在本示例里生效。");
    copy("exclude",r.confirm.exclusions.join("、")||"没有需要停用的称呼。");
    $("exclude").parentElement.open=false;
    if(r.confirm.exclusions.length>48)
      $("replaces").append(" 本次同时核对称呼与来源，点击下方查看全部 "+r.confirm.exclusions.length+" 个词句。");
  }
  $("correct").hidden=!!confirmed;$("review").hidden=!confirmed;
}
async function request(op,extra={}){
  const res=await fetch("/api",{method:"POST",cache:"no-store",headers:{"X-Desk":token||"","Content-Type":"application/json"},
    body:JSON.stringify(op==="quit"?{op}:{op,window:state.window,...extra})});
  const data=await res.json();if(!res.ok)throw Error(data.error||"暂时无法访问，请稍后重试。");return data;
}
async function doIt(fn){
  if(busy)return;busy=true;
  const btns=document.querySelectorAll("button");btns.forEach(b=>b.disabled=true);
  try{tell("");await fn()}
  catch(e){tell(e.name==="TypeError"?"连接中断。请保留这一页，确认启动窗口仍在运行，再点击重试。":e.message,true)}
  finally{busy=false;btns.forEach(b=>b.disabled=false)}
}
function click(id,fn){$(id).onclick=()=>doIt(fn)}
const reveal=id=>$(id).scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth",block:"center"});
function mode(on){
  direct=on;
  copy("mode",on?"改用一句话":"直接填新称呼");
  copy("how",on?"填写新称呼，限 2 到 10 个字":"说一句你希望我记住的话");
  $("sentence").value=on?"阿禾":"别再叫我船长了，以后叫我阿禾。";
  document.querySelectorAll("[data-sample]").forEach(b=>b.hidden=on);
  view(state)
}
click("mode",()=>mode(!direct));
document.querySelectorAll("[data-sample]").forEach(b=>b.onclick=()=>{$("sentence").value=b.dataset.sample;$("sentence").focus()});
document.querySelectorAll("[data-q]").forEach(b=>b.onclick=()=>{$("question").value=b.dataset.q;$("answer").value="";$("question").focus()});
click("draft",async()=>{
  if(!direct&&!state.helper)view(await request("helper",{on:true}));
  view(await request(direct?"direct":"draft",{text:$("sentence").value.trim()}));
  reveal("review");
});
for(let id of ["yes","no"])click(id,async()=>{
  const isYes=id==="yes";
  let r;
  try{r=await request("decide",{yes:isYes,proposal:confirmed})}
  catch(e){
    if(e.name!=="TypeError"){confirmed=null;view(await request("state"))}
    throw e
  }
  confirmed=null;view(r);
  if(isYes){
    tell("记好了。现在可以换个窗口，试试下一句。");
    $("question").value=r.history[0].subject==="本人称呼"?"和我打个招呼吧":r.history[0].subject+"是谁";
    $("answer").value="";reveal("chat");
  }else tell("没有保存。可以继续修改。");
});
click("new",async()=>{
  confirmed=null;view(await request("window"));$("answer").value="";
  tell("已换到新窗口，确认过的资料还在。两个插件都已关闭。");reveal("chat")
});
click("atoggle",async()=>{
  confirmed=null;view(await request("helper",{on:!state.helper}));
  tell(state.helper?"称呼插件已开启。":"称呼插件已移除，历史记录保留。")
});
click("htoggle",async()=>{
  view(await request("wave",{on:!state.wave}));
  tell(state.wave?"模拟心潮已开启。试一轮，就能看到写入和回读。":"模拟心潮已关闭。")
});
click("send",async()=>{
  view(await request("say",{text:$("question").value.trim(),answer:$("challenge").open?$("answer").value.trim():""}));reveal("result")
});
$("question").onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)$("send").click()};
click("quit",async()=>{await request("quit");$("closed").showModal()});
doIt(async()=>view(await request("state")));
