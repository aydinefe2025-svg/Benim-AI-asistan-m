"""Export a private relocatable runtime for the already-built t=0-only engine.
No recompilation or stellar evolution. Only executable dependencies and known
MPI runtime files are copied; no home directory, environment or secrets.
"""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys
root=pathlib.Path(sys.argv[1]).resolve()
exe=pathlib.Path(sys.argv[2]).resolve()
lib=root/'lib';bin=root/'bin'
lib.mkdir(parents=True);bin.mkdir()
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(*args):
    return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT)
def add(p,d):
    p=pathlib.Path(p)
    if not p.is_file():return
    target=d/p.name
    if target.exists():
        assert digest(target)==digest(p),('basename collision',str(p),str(target))
        return
    shutil.copy2(p,target,follow_symlinks=True)
def linked(p):
    log=run('ldd',str(p))
    assert 'not found' not in log,log
    for line in log.splitlines():
        match=re.search(r'=>\s+(/\S+)\s+\(',line)
        if match:add(match.group(1),lib)
        elif re.match(r'\s*/\S+\s+\(',line):add(line.split()[0],lib)
    return log
log=linked(exe)
(root/'original-ldd.txt').write_text(log)
loaders=list(lib.glob('ld-linux*'));assert len(loaders)==1,loaders
loader=loaders[0]
for name in ('mpiexec','mpiexec.hydra','mpirun','hydra_pmi_proxy','hydra_bstrap_proxy','hydra_nameserver','mpichversion','prterun','prted','orterun','orted'):
    p=shutil.which(name)
    if p:
        add(p,bin)
        with open(p,'rb') as f:elf=f.read(4)==b'\x7fELF'
        if elf:linked(pathlib.Path(p).resolve())
# Include dynamically loaded MPI/transport backends which are not DT_NEEDED
# dependencies of the MPI ABI shim.
for d in map(pathlib.Path,('/usr/local/lib','/usr/local/lib64','/usr/lib/x86_64-linux-gnu')):
    for pattern in ('libmpi*.so*','libmpich*.so*','libpmi*.so*','libpmix*.so*','libprrte*.so*','libopen-pal*.so*','libopen-rte*.so*','libfabric*.so*','libuc*.so*','libibverbs*.so*','librdmacm*.so*','libnuma*.so*','libhwloc*.so*'):
        for p in sorted(d.glob(pattern)):
            if p.is_file():
                add(p,lib)
                if not p.is_symlink():linked(p)
# Include runtime plugins using only the library directories, not user files.
for d in map(pathlib.Path,('/usr/local/lib','/usr/local/lib64','/usr/lib/x86_64-linux-gnu')):
    for sub in ('openmpi','mpich','libfabric','libibverbs','ucx','pmix'):
        src=d/sub
        if src.is_dir():
            for p in sorted(src.rglob('*.so*')):
                if p.is_file():
                    dest=lib/sub/p.relative_to(src).parent
                    dest.mkdir(parents=True,exist_ok=True);add(p,dest)
                    if not p.is_symlink():linked(p)
# Verify the actual archived native executable resolves against this copy.
out=run(str(loader),'--library-path',str(lib),'--list',str(exe))
assert 'not found' not in out
for line in out.splitlines():
    if '=>' in line:
        resolved=line.split('=>',1)[1].strip().split()[0]
        assert resolved.startswith(str(lib)+'/'),line
(root/'bundled-ldd.txt').write_text(out)
assert (bin/'mpiexec').exists()
# Retain exact build-time runtime fingerprint, but no sensitive env values.
version=run('mpiexec','--version')
(root/'mpi-version.txt').write_text(version)
meta={'engine_sha256':digest(exe),'loader':loader.name,'library_files':sum(p.is_file() for p in lib.rglob('*')),'mpi_launchers':sorted(p.name for p in bin.iterdir()),'scope':'runtime export only; no t0 or evolution certification'}
(root/'runtime.json').write_text(json.dumps(meta,indent=2)+'\n')
with (root/'SHA256SUMS').open('w') as f:
    for p in sorted(root.rglob('*')):
        if p.is_file() and p.name!='SHA256SUMS':f.write(f'{digest(p)}  {p.relative_to(root)}\n')
print(json.dumps(meta,indent=2),flush=True)
print('PINNED_RUNTIME_LIBRARY_CLOSURE_PASS',flush=True)
