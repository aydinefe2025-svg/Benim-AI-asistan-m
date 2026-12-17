import pathlib, urllib.request, hashlib, re, sys, json
kind=sys.argv[1]
dest=pathlib.Path(sys.argv[2]); dest.mkdir(parents=True,exist_ok=True)
base={'energy':'https://enerji-analiz-panel.vercel.app/','battery':'https://smart-battery-diagnostics-panel.vercel.app/'}[kind]
files=['index.html','styles.css','interface.css','exact.css','engine.js','app.js','exact-v7.js','revision-v6.css','revision-v7.css','hero.png','icon-192.png','icon-512.png','install.js','privacy.html']
if kind=='battery': files+=['exact-v8.js','revision-v8.css','device-v8.html','device-v8.js','device.css']
for f in files:
    with urllib.request.urlopen(base+('' if f=='index.html' else f),timeout=30) as r: b=r.read()
    if f=='engine.js': assert hashlib.sha256(b).hexdigest()=='010866fd33b5d8e87af265772d8fb14f761cf1219d97407943179dc0ce1d8431'
    (dest/f).write_bytes(b)
html=(dest/'index.html').read_text()
assert ('exact-v8.js' if kind=='battery' else 'exact-v7.js') in html
html=html.replace('<link rel="manifest" href="./manifest.webmanifest">','')
# install dialog remains available but no service-worker registration in native shell
html=html.replace('</body>','<script src="./native-bridge.js"></script></body>')
(dest/'index.html').write_text(html)
(dest/'install.js').write_text("""(()=>{const d=document.getElementById('install-info');if(!d)return;document.querySelectorAll('[data-install]').forEach(b=>b.onclick=()=>{document.getElementById('install-status').textContent='Yerel uygulamada çalışıyorsun; yeniden yükleme gerekmez.';document.getElementById('install-native').hidden=true;d.showModal()});document.getElementById('install-close').onclick=()=>d.close()})();""")
app=(dest/'app.js').read_text()
needle="function download(name,content,type){"
assert needle in app
app=app.replace(needle,needle+"if(typeof window.nativeExport==='function'){window.nativeExport(name,content,type);return;}")
(dest/'app.js').write_text(app)
if kind=='battery':
    device=(dest/'device-v8.html').read_text().replace('href="./web-v8.html"','href="./index.html"')
    (dest/'device-v8.html').write_text(device)
for f in dest.glob('*.html'):
    for path in re.findall(r'(?:src|href)="\./([^"#?]+)"',f.read_text()):
        assert (dest/path).is_file(),(f.name,path)

(dest/'native-bridge.js').write_bytes(pathlib.Path('native-diagnostics/bridge.js').read_bytes())
print(kind,'bundled',len(files),'files; engine hash verified')
