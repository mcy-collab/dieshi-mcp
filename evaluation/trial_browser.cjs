const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
if (!process.argv[2] || !process.argv[3]) throw Error("Provide bundle directory and an empty evidence directory");
const proof=fs.realpathSync(process.argv[3]);
const h=fs.realpathSync(fs.mkdtempSync(path.join(require("os").tmpdir(),"ds-local-")));

const binary=path.resolve(process.argv[2],"01-打开纸上试用室.command");fs.mkdirSync(path.join(h,"Library/Application Support"),{recursive:true});
let s,appurl,browser,checks=[],issues=[];
const check=(condition,label)=>{assert.ok(condition,label); checks.push(label)};
const startup=async()=>{
 s=spawn(binary,["--no-browser"],{cwd:h,env:{...process.env,HOME:h}});
 return await new Promise((ok,fail)=>{
   const w=setTimeout(()=>fail(new Error("demo timeout")),10000);
   s.stdout.on("data",b=>{let m=b.toString().match(/http:\/\/127\.0\.0\.1:\d+\/#\S+/);if(m){clearTimeout(w);ok(m[0])}});
   s.on("exit",()=>{clearTimeout(w);fail(new Error("demo ended"))})
 });
};
const closed=async(p)=>{
 await act(p,"quit");await p.locator("#closed").waitFor({state:"visible",timeout:3500});
 check(await p.locator("#closed").isVisible(),"quit dialog visible");
 if(s.exitCode===null)await new Promise((ok,fail)=>{let timer=setTimeout(()=>fail(Error("service did not stop")),4000);s.once("exit",()=>{clearTimeout(timer);ok()})});
 check(s.exitCode===0,"service exited cleanly");
 try{await p.request.get(new URL("/api",appurl).href,{timeout:1000});throw Error("old service still listening")}
 catch(e){check(/ECONNREFUSED|connection refused/i.test(e.message),"old listener closed")}
};
const shot=async(p,id)=>{await p.evaluate(()=>document.fonts.ready);await p.screenshot({path:path.join(proof,"trial-"+id+".png"),fullPage:true})};
const watch=async(p)=>{
 p.setDefaultTimeout(5000);
 p.on('pageerror',err=>issues.push(err.message));
 p.on('request',req=>{if(!req.url().startsWith(new URL(appurl).origin+"/"))issues.push("nonlocal")});
 await p.goto(appurl,{waitUntil:"load"});
 await p.waitForFunction(()=>document.querySelector("#active").innerText!=="正在翻页");
};
const act=async(p,id)=>{await p.click("#"+id);await p.waitForFunction(()=>!document.getElementById("send").disabled)};
const eq=async(p,id,part)=>{await p.waitForFunction(([id,str])=>document.getElementById(id).innerText.includes(str),[id,part]);check(true,id+" "+part)};
(async()=>{
 try{
 appurl=await startup();browser=await chromium.launch({executablePath:process.env.CHROME_BIN||"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",headless:true,args:['--disable-background-networking','--disable-sync','--no-default-browser-check','--disable-extensions']});
 const ctx=await browser.newContext({viewport:{width:1366,height:940},reducedMotion:"reduce",locale:"zh-CN"});
 let p=await ctx.newPage();await watch(p);await eq(p,"active","船长");await shot(p,"home");
 check(!p.url().includes('#'),"fragment removed");
 let api=new URL("/api",appurl).href;
 for(let [type,headers] of [["no-token",{Origin:new URL(api).origin}],["wrong-origin",{Origin:"https://invalid.example","X-Desk":appurl.split("#")[1]}],["wrong-host",{Host:"example.test",Origin:new URL(api).origin,"X-Desk":appurl.split("#")[1]}]]){
 const resp=await ctx.request.post(api,{headers,data:{op:"state"}});check(resp.status()===403,type)}
 await act(p,"draft");await eq(p,"note","阿禾");await eq(p,"active","船长");await act(p,"no");await eq(p,"active","船长");
 await act(p,"draft");await act(p,"yes");await eq(p,"active","阿禾");
 await act(p,"atoggle");await eq(p,"astate","已移除");await act(p,"new");await eq(p,"number","02");
 await act(p,"send");await eq(p,"reply","阿禾，欢迎回来");await eq(p,"cost","289 字节");await eq(p,"past","船长");await shot(p,"corrected");
 await p.click("#challenge summary");await p.fill("#answer","船 长，你好呀。");await act(p,"send");await eq(p,"decision","拦住");
 check(!(await p.textContent("#reply")).includes("船"),"blocked answer not returned");
 await p.click("[data-q^=小说]");await act(p,"send");await eq(p,"cost","0 字节");
 await p.click("[data-q^=别查]");await act(p,"send");await eq(p,"decision","不查");await eq(p,"cost","0 字节");
 await act(p,"htoggle");await p.click("[data-q^=和我]");await act(p,"send");await eq(p,"trace","1 次更新");await eq(p,"trace","回读");
 await p.reload();await eq(p,"active","阿禾");await eq(p,"trace","1 次更新");
 await p.click("[data-sample^=南星]");await act(p,"draft");await eq(p,"note","伴侣");await act(p,"yes");
 await act(p,"new");await eq(p,"htoggle","开启");await eq(p,"atoggle","开启");await act(p,"send");await eq(p,"basis","伴侣");
 for(const [w,height] of [[390,844],[320,760],[768,1024],[1280,800]]){
 await p.setViewportSize({width:w,height});
 check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"layout "+w);
 if(w===390)await shot(p,"mobile")}
 await p.setViewportSize({width:390,height:844});await p.click("[data-sample^=小说]");await act(p,"draft");await eq(p,"status","转述");
 await closed(p);await eq(p,"closed","原来的示例目录");await p.close();
 appurl=await startup();
 p=await ctx.newPage();await watch(p);await eq(p,"active","阿禾");await eq(p,"past","南星");await eq(p,"trace","0 次更新");
 await act(p,"send");await eq(p,"reply","阿禾，欢迎回来");await closed(p);
 check(!issues.length,"no page errors or external requests");
 console.log(JSON.stringify({version:browser.version(),checks,issues},null,2));
 }catch(e){console.error(e.message.replace(/http\S+/g,"[local]").slice(0,320),checks.slice(-2),issues.slice(-1));process.exitCode=1}
 finally{if(s&&s.exitCode===null)s.kill("SIGINT");if(browser)await browser.close();fs.rmSync(h,{recursive:true,force:true})}
})();
