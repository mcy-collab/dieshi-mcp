"""Run against the rendered offline page and an isolated live owner service."""
import sys,os,threading,tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dieshi_trial.desk import server
from dieshi_trial.store import initialize,Store
from dieshi_trial.bench import bench

b=bench()
rows=sum(b['batches'].values(),[])
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'])
    for w,h in [(320,640),(430,932),(1024,768)]:
        p=browser.new_page(viewport=dict(width=w,height=h),offline=True)
        p.set_default_timeout(4000)
        errors=[]
        p.on('pageerror',lambda e: errors.append(str(e)))
        p.goto(Path(sys.argv[1]).resolve().as_uri())
        def fit():
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth') and not errors,errors
        assert p.is_hidden('[data-tab=owner]')
        assert p.is_visible('#n15')
        for stage in range(4):
            for j in range(5):
                p.select_option('#pick15',str(j))
                assert ('仅供参考' in p.inner_text('#result15'))==(j==4 or (stage==2 and j<2))
                fit()
            p.click('#next15')
        print('PASS',w,h,'candidate review 20 states')
        p.click('[data-tab=duet]')
        assert p.is_visible('#duet')
        p.click('#duet summary')
        for stage in range(4):
            for j in range(6):
                p.select_option('#pick14',str(j))
                assert ('带回原卡，仅' in p.inner_text('#result14'))==(j==4 or (stage==2 and j==0))
                fit()
            p.click('#next14')
        print('PASS',w,h,'paired recall 24 states')
        p.click('[data-tab=gap13]')
        assert p.is_visible('#gap13')
        for stage in range(4):
            for j in range(4):
                p.locator('#chooser button').nth(j).click()
                assert ('找到一条' in p.inner_text('#gh'))==(stage==2 and j<2)
                fit()
            p.click('#gnext')
        p.click('[data-tab=scope12]')
        print('PASS',w,h,'new vocabulary 16 states')
        assert p.is_visible('#scope12')
        p.click('#scope12 summary')
        for q in range(10):
            for i in range(4):
                p.locator('#phase12 button').nth(i).click()
                seen=p.inner_text('#marker12')
                assert ('仅此一次' in seen)==((q==0 and i in (1,3)) or (q==3 and i>0))
                assert ('同类情境' in seen)==(i==2 and q in (1,2))
                fit()
            p.click('#next12')
        print('PASS',w,h,'10 scope examples x 4 states')
        p.click('[data-tab=pieces]')
        assert p.is_visible('#pieces')
        p.click('#pieces summary')
        for q in range(8):
            for i in [0,1,2]:
                p.locator('#stage11 button').nth(i).click()
                assert ('找到一张' in p.inner_text('#state11'))==(i==1 and q in (0,1,4,6))
                assert ('已暂停' in p.inner_text('#examples11'))==(i==2)
                fit()
            p.click('#next11')
        print('PASS',w,h,'8 fragment cases, 24 states')
        p.click('[data-tab=fix]')
        assert p.is_visible('#fix')
        for q in range(4):
            for i,n in enumerate([36,37,36]):
                p.locator('#stage10 button').nth(i).click()
                assert str(n) in p.inner_text('#count10')
                assert ('找回一张' in p.inner_text('#reply10'))==(i==1 and q<2)
                fit()
            p.click('#loop10')
        p.click('#fix summary')
        assert '纸质信件' in p.inner_text('#eg10')
        print('PASS',w,h,'12 repair snapshots')
        p.click('[data-tab=hear]')
        assert p.is_visible('#hear')
        for i in range(10):
            assert p.locator('#cue9 p').count()==[1,1,0,0,0,0,0,1,2,0][i]
            if i==5:assert '跳过' in p.inner_text('#result9')
            if i==7:assert '第1行' in p.inner_text('#cue9')
            fit()
            p.click('#next9')
        p.click('#prev9')
        assert p.locator('#say9').input_value()=='9'
        p.select_option('#say9','0')
        assert '讨厌' in p.inner_text('#quote9')
        print('PASS',w,h,'10 statement, refusal, source and withdrawal replays')
        p.click('[data-tab=bridge]')
        assert '围巾' in p.inner_text('#again8')
        for i in range(9):
            p.select_option('#casepick',str(i))
            for j,label in enumerate(('可以参考','先问清楚','不能照搬')):
                p.locator('#conditions button').nth(j).click()
                assert label in p.inner_text('#verdict8')
                assert p.is_hidden('#proof8')==(j!=0)
                if j==0:
                    p.click('#proof8 summary')
                    assert '练习' in p.inner_text('#from8') or '演练' in p.inner_text('#from8')
                fit()
            p.locator('#conditions button').first.click()
            p.click('#toggle8')
            assert ('已停用' in p.inner_text('#verdict8'))==(i<3)
            if i<3:assert not p.inner_text('#original8') and not p.inner_text('#path8')
            fit()
            p.click('#toggle8')
        print('PASS',w,h,'27 transfer choices and 9 reversible deactivations')
        p.click('[data-tab=school]')
        for step in range(6):
            assert p.inner_text('#phase').startswith('0'+str(step+1))
            assert p.locator('#tip').get_attribute('cx')==('170' if step in (3,4) else '220')
            fit()
            p.click('#go')
        p.click('[data-tab=review]')
        for mode in ('classic','lexical','full'):
            p.click('[data-mode='+mode+']')
            for i,r in enumerate(rows):
                p.select_option('#pick',str(i))
                assert p.inner_text('#question')==r['q']
                assert p.inner_text('#reply')==(' / '.join(b['cards'][k-1] for k in r[mode]) or '这一轮没有返回卡片。')
                fit()
        p.click('#miss')
        assert '漏' in p.inner_text('#outcome')
        p.click('#next')
        assert p.inner_text('#question')==rows[0]['q']
        p.click('[data-tab=cost]')
        for i,r in enumerate(b['turns']):
            p.select_option('#turn',str(i))
            assert ('超出' if r['limited'] else dict(keep='沿用',replace='放入',clear='不带')[r['action']]) in p.inner_text('#action')
            fit()
        p.click('[data-tab=learn]')
        for i,a in enumerate(b['revision']):
            p.locator('#choices button').nth(i).click()
            assert ('找到' in p.inner_text('#change'))==a['found']
            fit()
        p.click('[data-tab=cross]')
        for t,n in [('关系',3),('哲学',2),('语言',0),('哲学',1)]:
            p.locator('#angles button',has_text=t).click()
            assert p.locator('#cross-cards article').count()==n
            fit()
        print('PASS',w,h,'4 intersections','111 recall results, 8 budget actions, 5 revisions; offline')
        p.close()
    with tempfile.TemporaryDirectory() as d:
        db=initialize(Path(d)/'profile')
        http,url=server(db)
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        p=browser.new_page(viewport=dict(width=390,height=844))
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.set_default_timeout(4000)
        def click(css):
            with p.expect_response('**/owner') as event:p.click(css)
            assert event.value.status==200,event.value.text()
            p.locator("body:not([aria-busy])").wait_for(state="attached")
        try:
            p.goto(url)
            p.locator("#status").filter(has_text="0 张").wait_for(state="attached")
            p.click('#create summary')
            for k,v in dict(origin='本人记录',tags='窗帘',note='窗帘用杏色').items():p.fill('#'+k,v)
            p.select_option('#who','self')
            p.fill('#lenses','视觉，日常')
            click('#submitCard')
            p.fill('#query','窗帘')
            def ask(yes='',no=''):
                click('#ask')
                answer=p.inner_text('#answer')
                assert yes in answer and (not no or no not in answer),answer
            def op(s):click('[data-op='+s+']')
            ask('clear','杏色')
            op('approve')
            p.click('[data-tab=cross]')
            assert '杏色' in p.inner_text('#cross-cards')
            p.click('[data-tab=owner]')
            ask('杏色')
            ask('keep')
            p.click('#forget')
            ask('replace')
            op('pause')
            ask('clear','杏色')
            assert p.locator('#cross-cards article').count()==0
            op('resume')
            answers=iter(['窗帘用青色','窗帘','窗帘用灰色','窗帘',''])
            p.on('dialog',lambda a:a.accept(next(answers)))
            op('evolve')
            ask('青色','杏色')
            op('correct')
            ask('灰色','青色')
            op('history')
            assert '杏色' in p.inner_text('#answer') and '青色' not in p.inner_text('#answer')
            fit()
            op('remove')
            ask('clear','灰色')
            assert not Store(db.home).cards() and not db.revisions(1)
            fit()
            print('PASS loopback 390x844 pending, approve, keep, forget, pause, resume, evolve, correct, history, remove and re-open')
        finally:
            http.shutdown()
            http.server_close()
            thread.join()
    browser.close()
