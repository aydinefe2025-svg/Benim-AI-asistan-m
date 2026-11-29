import pathlib,hashlib,os,difflib,json
p=pathlib.Path(os.environ['GAMMA_SRC']);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1637e62c750164b79dbebd78d516c363924edde1b14a2273bb9469af91fe41f0'
s=raw.decode();damping=float(os.environ['DAMPING']);assert damping in (.1,1.)
marker='    CCTK_REAL_VEC Xt1rhsL CCTK_ATTRIBUTE_UNUSED = '
assert s.count(marker)==1
lines=[]
for i in (1,2,3):
    calc=f'kmadd(gtu11,Gt{i}11,kmadd(gtu22,Gt{i}22,kmadd(gtu33,Gt{i}33,kmul(ToReal(2),kmadd(gtu12,Gt{i}12,kmadd(gtu13,Gt{i}13,kmul(gtu23,Gt{i}23)))))))'
    assert calc.count('(')==calc.count(')')
    lines.append(f'    dotXt{i} = kmadd(kmul(ToReal({damping}),alphaL),ksub({calc},Xt{i}L),dotXt{i});')
t=s.replace(marker,'\n'.join(lines)+'\n\n'+marker)
assert t!=s
d=pathlib.Path('/evidence')
(d/'native_gamma.patch').write_text(''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),fromfile=p.name,tofile=p.name+'.fixed')))
p.write_text(t)
(d/'gamma_source.json').write_text(json.dumps({'damping':damping,'original_sha256':hashlib.sha256(raw).hexdigest(),'patched_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))
