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
html=html.replace('<script src="./install.js"></script>','').replace('<link rel="manifest" href="./manifest.webmanifest">','')
# install dialog remains available but no service-worker registration in native shell
if kind=='battery':html=html.replace('</body>','<script src="./native-bridge.js"></script></body>')
(dest/'index.html').write_text(html)
(dest/'native-bridge.js').write_bytes(pathlib.Path('native-diagnostics/bridge.js').read_bytes())
print(kind,'bundled',len(files),'files; engine hash verified')
