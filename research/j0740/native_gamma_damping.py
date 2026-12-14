import pathlib,hashlib,os,difflib,json,re
p=pathlib.Path(os.environ['GAMMA_SRC'])
assert hashlib.sha256(p.read_bytes()).hexdigest()=='1637e62c750164b79dbebd78d516c363924edde1b14a2273bb9469af91fe41f0'
damping=float(os.environ['DAMPING']);assert damping in (.001,.01)
# The actual Cactus schedule uses the three split kernels, not EvolutionInterior.
paths=sorted(p.parent.glob('ML_BSSN_EvolutionInteriorSplitBy*.cc'))
assert len(paths)==3,paths
changes=[];diffs=[];components=[]
for path in paths:
    raw=path.read_bytes();s=raw.decode();t=s
    for i in (1,2,3):
        marker=f'CCTK_REAL_VEC Xt{i}rhsL CCTK_ATTRIBUTE_UNUSED ='
        if marker not in s: continue
        assert s.count(marker)==1 and re.search(r'\bdotXt'+str(i)+r'\b',s)
        calc=f'kmadd(gtu11,Gt{i}11,kmadd(gtu22,Gt{i}22,kmadd(gtu33,Gt{i}33,kmul(ToReal(2),kmadd(gtu12,Gt{i}12,kmadd(gtu13,Gt{i}13,kmul(gtu23,Gt{i}23)))))))'
        assert calc.count('(')==calc.count(')')
        # Alter only the stored connection RHS. Leave dotXt and the B driver expression unchanged.
        pattern=re.escape(marker)+r'\s*([^;]+);'
        matches=list(re.finditer(pattern,t));assert len(matches)==1,(path,i)
        rhs=matches[0].group(1)
        replacement=marker+f' kmadd(kmul(ToReal({damping}),alphaL),ksub({calc},Xt{i}L),({rhs}));'
        t,count=re.subn(pattern,lambda _:replacement,t);assert count==1
        components.append(i)
    if t!=s:
        path.write_text(t)
        diffs.append(''.join(difflib.unified_diff(s.splitlines(True),t.splitlines(True),fromfile=path.name,tofile=path.name+'.fixed')))
        changes.append({'file':path.name,'original_sha256':hashlib.sha256(raw).hexdigest(),'patched_sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
assert sorted(components)==[1,2,3],(components,paths)
d=pathlib.Path('/evidence')
(d/'native_gamma.patch').write_text(''.join(diffs))
(d/'gamma_source.json').write_text(json.dumps({'damping':damping,'active_split_kernels':changes,'components':components,'scope':'Xt RHS only; dotXt and B driver untouched'}))
print('ACTIVE_SPLIT_PATCH',json.dumps(changes),flush=True)
