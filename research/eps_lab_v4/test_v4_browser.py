import functools,http.server,threading,pathlib,json,os
from playwright.sync_api import sync_playwright
root=pathlib.Path(__file__).parent
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(root)))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}/CANO_EPS_operating_simulator_V4.html'
with sync_playwright() as p:
    opts={'args':['--no-sandbox']}
    if os.environ.get('CHROMIUM_PATH'):opts['executable_path']=os.environ['CHROMIUM_PATH']
    browser=p.chromium.launch(**opts);ctx=browser.new_context(accept_downloads=True);page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url)
    page.wait_for_function("document.getElementById('journal').textContent.includes('HAZIR')")
    def step(f,n=1):
        page.locator('#fault').select_option(f)
        page.evaluate('(n)=>{return (async()=>{for(let i=0;i<n;i++)await document.getElementById("step").onclick()})()}',n)
    step('baseline',5);step('shared20',2);assert 'NO_COMMON_LOW' in page.locator('#common').inner_text();page.reload();page.wait_for_function("document.getElementById('info').textContent.includes('Ölçüm 7')");step('shared20');assert page.locator('#state').inner_text()=='ALARM';step('refdrop');assert 'UNAVAILABLE' in page.locator('#common').inner_text();step('shared0');assert page.locator('#state').inner_text()=='ALARM';step('bothloss');assert page.locator('#state').inner_text()=='UNAVAILABLE';step('baseline',2040)
    assert 'Ölçüm 2051' in page.locator('#info').inner_text()
    for segment,expected in [('1',list(range(1,2049))),('2',list(range(2049,2052)))]:
        page.locator('#segment').fill(segment)
        with page.expect_download() as d:page.locator('#save').click()
        events=json.loads(d.value.path().read_text())['events'];assert [x['position'] for x in events]==expected;assert all(x['control']=='DISABLED' and 'commonState' in x for x in events)
        if segment=='1':assert events[7]['commonState']=='COMMON_LOW' and events[8]['commonState']=='UNAVAILABLE'
    assert not errors,errors
    print('PASS real Chromium: 2051 durable measurements, reload preserves filter, two segments, event export, loss and reference-failure states')
    browser.close()
server.shutdown()
