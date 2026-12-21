"""Optional local UI checks. Run with the generated page as argument."""
import os,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dieshi_trial.practice import report
from dieshi_trial.phrases import score
r=report()
pairs=[[row['q'],t] for row in r['rows'] for card in r['deck'] for s in card[2:] for t in s.split('|')]
expected=[score(a,b) for a,b in pairs]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'])
    for w,h in [(320,640),(430,932),(1024,768)]:
        page=browser.new_page(viewport=dict(width=w,height=h),offline=True)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(Path(sys.argv[1]).resolve().as_uri())
        assert page.evaluate('pairs=>pairs.map(([s,t])=>score(s,t))',pairs)==expected
        assert page.locator('#stats tr').count()==3
        page.locator('summary').first.click()
        for i,row in enumerate(r['rows']):
            page.select_option('#pick',str(i))
            for stage in ['before','got','extra']:
                page.click('[data-step='+stage+']')
                assert page.inner_text('#question')==row['q']
                assert page.inner_text('#reply')==(r['deck'][row[stage]-1][0] if row[stage] else '没有带回记忆卡。')
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.click('#next')
        assert page.input_value('#pick')=='0'
        page.click('#prev')
        assert page.input_value('#pick')=='14'
        page.click('#miss')
        assert page.input_value('#pick')=='12'
        page.click('[data-go="11"]')
        assert '两扇门' in page.inner_text('#reason')
        for i in range(4):
            page.select_option('#deck',str(i))
            assert page.inner_text('#note')==r['deck'][i][0]
        page.select_option('#deck','0')
        assert '先留空' in page.inner_text('#trymsg')
        page.fill('#teach','无权决定目的地')
        page.click('#yes')
        assert '带回原卡' in page.inner_text('#trymsg')
        page.click('#no')
        assert '先留空' in page.inner_text('#trymsg')
        page.click('#reset')
        assert not page.input_value('#teach') and not page.inner_text('#feedback')
        page.fill('#teach','<i>这里是测试</i>')
        page.click('#yes')
        assert not page.locator('#feedback i').count()
        page.reload()
        assert '先留空' in page.inner_text('#trymsg') and not page.inner_text('#feedback')
        assert not errors,errors
        print('PASS',w,h,'45 states, 4 cards, add/replace/undo, offline reload, width,',len(pairs),'score comparisons')
        page.close()
    browser.close()
