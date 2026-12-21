"""Optional unpacked UI check on Linux with Playwright and Chromium."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys,os
pagefile=Path(sys.argv[1]).resolve().as_uri()
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'])
    for width,height in [(320,640),(430,932),(1024,768)]:
        page=browser.new_page(viewport={'width':width,'height':height})
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(pagefile)
        page.locator('#word').click()
        assert '没有命中' in page.inner_text('#out')
        page.locator('#expand').click()
        assert '04' in page.inner_text('#out')
        page.locator('.card').nth(3).click()
        assert '04' not in page.inner_text('#out')
        page.locator('.card').nth(0).click()
        assert '还缺一面' in page.inner_text('#out')
        page.locator('#reset').click()
        assert '04' in page.inner_text('#out')
        page.locator('summary').click()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert page.evaluate('''() => {
            for(let m=0;m<16;m++) {
                mask=m;render()
                if(!el("out").innerText.includes("找到 "+buttons.filter(x=>x.getAttribute("aria-pressed")==="true").length+" 条"))return false
            }
            return true
        }''')
        assert not errors,errors
        print('PASS',width,height,'mode switch, hide/restore, 16 states, width and runtime checks')
        page.close()
    browser.close()
