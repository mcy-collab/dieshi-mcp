"""Offline mechanical UI regression. Optional Chromium runtime."""
import os,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'])
    for w,h in [(320,640),(430,932),(1024,768)]:
        page=browser.new_page(viewport=dict(width=w,height=h))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(Path(sys.argv[1]).resolve().as_uri())
        page.locator('#jump').click()
        assert page.locator('.extra').count()==1
        page.locator('#fix').click()
        assert page.locator('.extra').count()==0
        page.locator('#fix').click()
        assert page.locator('.extra').count()==1
        page.locator('#next').click()
        page.locator('#prev').click()
        assert page.locator('#choose').input_value()=='4'
        page.locator('summary').click()
        for i in range(10):
            page.select_option('#choose',str(i))
            for mode in ('literal','extended'):
                page.click('#'+mode)
                assert page.evaluate('''() => {
                    let x=data.cases[i][mode];
                    return el("metrics").textContent==="找对 "+x.correct.length+" 条　·　多找 "+x.extra.length+" 条　·　漏掉 "+x.missed.length+" 条" && document.documentElement.scrollWidth<=innerWidth
                }''')
        assert not errors,errors
        print('PASS',w,h,'all 20 sets, count labels, feedback and undo, no width overflow')
        page.close()
    browser.close()
