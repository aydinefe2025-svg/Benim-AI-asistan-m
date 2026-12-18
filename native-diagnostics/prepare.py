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
(dest/'native-bridge.js').write_bytes(pathlib.Path('native-diagnostics/bridge.js').read_bytes())
for f in dest.glob('*.html'):
    for path in re.findall(r'(?:src|href)="\./([^"#?]+)"',f.read_text()):
        assert (dest/path).is_file(),(f.name,path)

print(kind,'bundled',len(files),'files; engine hash verified')

# Keep dynamic values inside their own grid tracks on iPhone and narrow screens.
responsive = """
.blue-hero > *,.blue-stats > *,.blue-stats > * > div,.app-title,.energy-content { min-width:0; }
.charge-value { white-space:normal; overflow-wrap:anywhere; max-width:100%; }
.blue-stats small,.blue-stats strong,.app-title h1,.app-title p { overflow-wrap:anywhere; }
@media (max-width:520px) {
  .blue-hero { grid-template-columns:64px minmax(0,1fr); gap:10px; padding:14px 12px; }
  .blue-main { align-self:center; }
  .charge-value { font-size:clamp(23px,7vw,36px); letter-spacing:-0.8px; line-height:1.15; }
  .blue-stats { grid-column:1 / -1; grid-template-columns:repeat(3,minmax(0,1fr)); border-left:0; border-top:1px solid #ffffff55; padding:10px 0 0; gap:6px; align-items:stretch; }
  .blue-stats .health-status,.blue-stats .blue-stat { padding:6px; gap:4px; align-items:flex-start; }
  .blue-stats .blue-stat-icon,.blue-stats .health-status > svg { display:none; }
  .blue-stats strong { font-size:13px; }
  .blue-stats small { font-size:11px; }
  .app-top { gap:6px; }
  .app-title h1 { line-height:1.15; }
  .card-heading { flex-wrap:wrap; }
  .module,.test-copy { overflow-wrap:anywhere; }
}
@media (max-width:340px) {
  .blue-hero { grid-template-columns:48px minmax(0,1fr); }
  .blue-stats { grid-template-columns:1fr; }
}
"""
(dest/'responsive-fix.css').write_text(responsive, encoding='utf-8')
html=(dest/'index.html').read_text()
html=html.replace('</head>','<link rel="stylesheet" href="./responsive-fix.css"></head>')
(dest/'index.html').write_text(html)
