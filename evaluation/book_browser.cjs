const {chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process'),path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
if (!process.argv[2] || !process.argv[3]) throw Error("Provide bundle directory and an empty evidence directory");
const proof=fs.realpathSync(process.argv[3]);
const h=fs.realpathSync(fs.mkdtempSync(path.join(require("os").tmpdir(),"ds-book-")));
const src=path.resolve(process.argv[2]),parent=path.join(h,"中文 试用");
const dir=path.join(parent,"02-本地试用"),personal=path.join(parent,"人工样例"),binary=path.join(dir,"02-打开本人书页.command");
const storage=path.join(h,"Library/Application Support"),db=path.join(storage,"叠时-个人书页");
fs.mkdirSync(storage,{recursive:true});fs.mkdirSync(personal,{recursive:true});
fs.cpSync(src,dir,{recursive:true});
fs.writeFileSync(path.join(personal,'sample.json'),JSON.stringify({subject:"南星",relation:"搭档",exclude:"儿子",references:["Work:00000001-0000-0000-0000-000000000001:00000001-0000-0000-0000-000000000002"]}));
let s,appurl,browser,checks=[],issues=[];
const check=(condition,label)=>{assert.ok(condition,label); checks.push(label)};
const startup=async()=>{
 s=spawn(binary,["--no-browser","--draft",path.join(personal,"sample.json")],{cwd:h,env:{...process.env,HOME:h}});
 return await new Promise((ok,fail)=>{
   const w=setTimeout(()=>fail(new Error("book timeout")),10000);
   s.stdout.on("data",b=>{let m=b.toString().match(/http:\/\/127\.0\.0\.1:\d+\/#\S+/);if(m){clearTimeout(w);ok(m[0])}});
   s.on("error",()=>fail(new Error("launcher error")));s.on("exit",()=>{clearTimeout(w);fail(new Error("book ended"))});
   s.stderr.on("data",b=>issues.push(b.toString().replace(/http\S+/g,"[local]").slice(-155)))
 });
};
const shot=async(p,id)=>{await p.evaluate(()=>document.fonts.ready);await p.screenshot({path:path.join(proof,"book-"+id+".png"),fullPage:true})};
const watch=async(p)=>{
 p.setDefaultTimeout(4200);
 p.on('pageerror',err=>issues.push(err.message));
 p.on('request',r=>{if(!r.url().startsWith(new URL(appurl).origin+'/'))issues.push('external')});
 p.on("dialog",d=>d.accept());await p.goto(appurl);await p.waitForFunction(()=>document.getElementById("status").innerText!=="正在核对本机目录…");
};
const act=async(p,id)=>{await p.click("#"+id);await p.waitForFunction(()=>!document.getElementById("probe").disabled)};
const eq=async(p,id,part)=>{await p.waitForFunction(([id,str])=>document.getElementById(id).innerText.includes(str),[id,part]);check(true,id+" "+part)};
const closed=async(p)=>{
 await p.click("#quit");await p.waitForSelector("#closed[open]");
 check(await p.locator("#closed").isVisible(),"quit dialog visible");
 if(s.exitCode===null)await new Promise((ok,fail)=>{let timer=setTimeout(()=>fail(Error("service did not stop")),4000);s.once("exit",()=>{clearTimeout(timer);ok()})});
 check(s.exitCode===0,"service exited cleanly");
 try{await p.request.get(new URL("/api",appurl).href,{timeout:1000});throw Error("old service still listening")}
 catch(e){check(/ECONNREFUSED|connection refused/i.test(e.message),"old listener closed")}
};
(async()=>{
 try{
 appurl=await startup();browser=await chromium.launch({executablePath:process.env.CHROME_BIN||"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",headless:true,args:['--disable-background-networking','--disable-sync','--no-default-browser-check','--disable-extensions']});
 const ctx=await browser.newContext({viewport:{width:1366,height:940},reducedMotion:"reduce",locale:"zh-CN"});
 let p=await ctx.newPage();await watch(p);await eq(p,"location","个人书页");await shot(p,"first");
 check(!p.url().includes('#'),"fragment removed");
 check(!fs.existsSync(db),"no DB before confirmation");
 let api=new URL("/api",appurl).href;
 for(let [type,headers] of [["no-token",{Origin:new URL(api).origin}],["wrong-origin",{Origin:"https://invalid.example","X-Desk":appurl.split("#")[1]}],["wrong-host",{Host:"example.test",Origin:new URL(api).origin,"X-Desk":appurl.split("#")[1]}]]){
 const resp=await ctx.request.post(api,{headers,data:{op:"state"}});check(resp.status()===403,type)}
 await act(p,"create");await eq(p,"quantity","0");check(fs.existsSync(path.join(db,"pilot.sqlite")),"isolated data path");
 const size=fs.statSync(path.join(db,"pilot.sqlite")).size;
 await act(p,"prior");await eq(p,"note","南星是用户的搭档");await eq(p,"quantity","0");
 await eq(p,"coverage","可能误拦");
 await p.locator("#details > summary").click();await eq(p,"locators","00000001");
 await p.locator("#terms details summary").filter({hasText:"以「他」"}).click();
 await eq(p,"terms","他是我的崽");
 await p.setViewportSize({width:320,height:740});
 check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"expanded checks fit 320");
 await p.setViewportSize({width:1280,height:840});
 await act(p,"no");await eq(p,"quantity","0");
 check(fs.statSync(path.join(db,"pilot.sqlite")).size===size,"preview did not populate");
 await act(p,"prior");await eq(p,"note","搭档");await act(p,"yes");await eq(p,"quantity","1");await eq(p,"past","搭档");
 await act(p,"new");await eq(p,"helper","开启");await act(p,"probe");await eq(p,"reply","搭档");await shot(p,"paired");
 await p.fill("#question","那他呢？");await p.fill("#answer","他是我亲儿子。");await act(p,"probe");await eq(p,"decision","拦住");await eq(p,"cost","0 字节");
 await p.fill("#question","写南星的故事");await act(p,"probe");await eq(p,"decision","拦住");await eq(p,"cost","0 字节");
 await p.fill("#answer","南星是我家崽。");await act(p,"probe");await eq(p,"decision","拦住");
 await p.fill("#question","刚才是南星说的吗？");await p.fill("#answer","是他自己讲的。");await act(p,"probe");await eq(p,"decision","拦住");
 await p.fill("#answer","你说南星是你的搭档。小海豚是我的崽。");await act(p,"probe");await eq(p,"decision","未命中停用词");
 await p.fill("#question","别查南星");await act(p,"probe");await eq(p,"decision","跳过");
 await p.fill("#subject","书房钥匙");await p.fill("#notein","钥匙在木盒里。");await act(p,"preview");await eq(p,"note","木盒");await act(p,"yes");await eq(p,"quantity","2");
 await act(p,"probe");await eq(p,"reply","木盒");
 await p.locator("#past button").filter({hasText:"修订"}).first().click();await p.fill("#notein","钥匙在笔筒下。");
 await act(p,"preview");await eq(p,"previous","木盒");await act(p,"yes");await eq(p,"quantity","2");await act(p,"probe");await eq(p,"reply","笔筒");check(!(await p.innerText("#reply")).includes("木盒"),"older fact hidden");
 let latest=()=>p.locator("#past li").first();
 await latest().getByRole("button",{name:"暂停"}).click();await eq(p,"quantity","1");await act(p,"probe");await eq(p,"cost","0 字节");
 await latest().getByRole("button",{name:"恢复使用"}).click();await eq(p,"quantity","2");await act(p,"probe");await eq(p,"reply","笔筒");
 await act(p,"copy");await eq(p,"saved","已核验");let backup=(await p.textContent("#saved")).split(" · ")[1];check(fs.existsSync(path.join(backup,"pilot.sqlite")),"backup present");
 const restore=(target)=>spawnSync("python3",["-ISB",path.join(dir,"程序"),"personal","--home",target,"--restore-from",backup],{cwd:h,env:{...process.env,HOME:h},encoding:"utf8"});
 check(restore(db).status===2,"refuses restore over original");
 let target=path.join(h,"复原");check(restore(target).status===0,"restore into unused directory");
 const verify=spawnSync("python3",["-ISB","-c",'import sys;sys.path.insert(0,sys.argv[1]);from dieshi_host.reader import Reader;print("笔筒" in Reader(sys.argv[2]).call("recall",dict(query="书房钥匙"))["block"])',path.join(dir,"程序"),target],{encoding:"utf8"});check(verify.status===0&&verify.stdout.trim()==="True","recovered book readable");
 await p.click("#local summary");await act(p,"config");await eq(p,"snippet","personal-readonly");
 await p.fill("#filter","00000001");check(await p.locator("#past li").count()===1,"find by source");await p.fill("#filter","");
 for(const [w,height] of [[390,844],[320,760],[768,1024],[1280,800]]){
 await p.setViewportSize({width:w,height});check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"layout "+w);if(w===390)await shot(p,"mobile")}
 await p.reload();await eq(p,"quantity","2");await eq(p,"past","木盒");await closed(p);await p.close();
 appurl=await startup();p=await ctx.newPage();await watch(p);await eq(p,"quantity","2");await eq(p,"past","南星");
 await p.fill("#question","书房钥匙");await act(p,"probe");await eq(p,"reply","笔筒");await closed(p);
 check(!issues.length,"no page errors or external requests");
 console.log(JSON.stringify({version:browser.version(),checks,issues},null,2));
 }catch(e){console.error(e.message.replace(/http\S+/g,"[local]").slice(0,320),checks.slice(-3),issues.slice(-1));process.exitCode=1}
 finally{if(s&&s.exitCode===null)s.kill("SIGINT");if(browser)await browser.close();fs.rmSync(h,{recursive:true,force:true})}
})();
