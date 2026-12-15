import sys,sqlite3,zipfile,hashlib,shutil,urllib.request,urllib.parse,os, pathlib,json,concurrent.futures,re
import audit_pudl as a
import duckdb
FILES={"duckdb":("pudl.duckdb",10593775616,"278940cb06a9bcdd0548930b5ffbe291"),"sqlite":("pudl.sqlite.zip",3480698979,"ef908c06fba8759ee7d744bc068d8b2d"),"parquet":("pudl_parquet.zip",12004391507,"74eca9c04392e8d5b77ed01cde2e1669")}
def emit(x):a.emit(x)
def retrieve(k):
    name,size,expected=FILES[k]
    p=a.DATA/name
    if shutil.disk_usage(a.DATA).free<size+1024**3:raise OSError("insufficient space for archive")
    md5=hashlib.md5(); sha=hashlib.sha256();n=0
    with urllib.request.urlopen(a.BASE+name,timeout=120) as r,p.open("wb") as f:
        assert r.status==200 and int(r.headers["Content-Length"])==size
        while b:=r.read(8*1024*1024):
            f.write(b);md5.update(b);sha.update(b);n+=len(b)
    assert n==size and md5.hexdigest()==expected
    emit({"event":"ARCHIVE_HASH","name":name,"bytes":n,"md5":md5.hexdigest(),"sha256":sha.hexdigest(),"status":"PASS"})
    return p
def archive(k):
    rs,counts,expected=a.sources();p=retrieve(k)
    if k=="parquet":
        with zipfile.ZipFile(p) as z:
            infos=z.infolist();names=[pathlib.PurePosixPath(i.filename).name for i in infos if not i.is_dir() and i.filename.endswith(".parquet")]
            assert len(names)==len(set(names))
            catalog={pathlib.PurePosixPath(r["path"]).name for r in rs.values()}
            assert set(names)==catalog
            assert z.testzip() is None
            emit({"event":"ARCHIVE_CONTENT","kind":k,"members":len(infos),"parquet_tables":len(names),"crc":"PASS","status":"PASS"})
    elif k=="sqlite":
        with zipfile.ZipFile(p) as z:
            infos=[i for i in z.infolist() if not i.is_dir() and i.filename.endswith(".sqlite")]
            assert len(infos)==1
            i=infos[0]
            if shutil.disk_usage(a.DATA).free<i.file_size+1024**3:raise OSError("insufficient extraction space")
            db=a.DATA/"pudl.sqlite"
            with z.open(i) as r,db.open("wb") as f:shutil.copyfileobj(r,f,8*1024*1024)
            assert db.stat().st_size==i.file_size
            assert z.testzip() is None
        p.unlink()
        c=sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)
        c.execute("PRAGMA temp_store=FILE")
        check=c.execute("PRAGMA integrity_check").fetchall()
        assert check==[("ok",)],str(check[:5])
        fk=c.execute("PRAGMA foreign_key_check").fetchmany(10)
        assert not fk,str(fk)
        names=[x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        actual={n:c.execute("SELECT count(*) FROM "+a.q(n)).fetchone()[0] for n in names if n in expected}
        mismatch={n:[v,expected[n]] for n,v in actual.items() if v!=expected[n]}
        emit({"event":"ARCHIVE_CONTENT","kind":k,"integrity":"ok","declared_fk_violations":len(fk),"tables":len(names),"catalog_overlap":len(actual),"rows":sum(actual.values()),"mismatch":mismatch,"missing_catalog":sorted(set(expected)-set(actual)),"status":"PASS" if actual and not mismatch else "FAIL"})
        assert actual and not mismatch
    else:
        c=duckdb.connect(str(p),read_only=True)
        c.execute("SET threads=2");c.execute("SET memory_limit='5GB'")
        names=c.execute("SELECT table_schema,table_name,table_type FROM information_schema.tables WHERE table_schema NOT IN ('information_schema','pg_catalog')").fetchall()
        actual={};mismatch={}
        for schema,n,t in names:
            if n not in expected:continue
            if n in actual:raise ValueError("duplicate catalog name")
            v=c.execute("SELECT count(*),bit_xor(hash(t)) FROM "+a.q(schema)+"."+a.q(n)+" t").fetchone()
            actual[n]=v[0]
            if v[0]!=expected[n]:mismatch[n]=[v[0],expected[n]]
            emit({"event":"DB_TABLE","name":n,"rows":v[0],"expected":expected[n],"xor":str(v[1]),"type":t,"status":"PASS" if v[0]==expected[n] else "FAIL"})
        emit({"event":"ARCHIVE_CONTENT","kind":k,"tables_and_views":len(names),"catalog_overlap":len(actual),"rows":sum(actual.values()),"mismatch":mismatch,"missing_catalog":sorted(set(expected)-set(actual)),"status":"PASS" if actual and not mismatch else "FAIL"})
        assert actual and not mismatch
def replay():
    rs,counts,expected=a.sources();codes={n for n in rs if "__codes_" in n}
    names=sorted((n for n,r in rs.items() if n not in codes and 50000<counts.get(n,0)<=250000 and any(f["reference"]["resource"] in codes for f in r["schema"].get("foreignKeys",[]))),key=lambda n:(counts[n],n))
    assert len(names)==27
    selected=[(n,i,f) for n in names[:15] for i,f in enumerate(rs[n]["schema"].get("foreignKeys",[])) if f["reference"]["resource"] in codes]
    assert len(selected)==134
    total=0
    for n,i,f in selected:
        t=f["reference"]["resource"];p=a.download(rs[n]["path"]);parent=a.download(rs[t]["path"],keep=(p,))
        c=a.connect()
        try:r=a.fk(c,p,parent,f["fields"],f["reference"]["fields"],(expected[n],expected[t]))
        finally:c.close()
        emit({"event":"REPLAY_FK","name":n,"ordinal":i,"target":t,"fields":f["fields"],"ref":f["reference"]["fields"],**r,"status":"PASS" if not r["orphans"] else "FAIL"})
        assert not r["orphans"];total+=r["checked"]
    assert total==3906956
    emit({"event":"REPLAY_FINAL","selected":134,"passed":134,"checked":total,"status":"PASS"})
if __name__=="__main__":
    a.selftest()
    if sys.argv[1]=="replay":replay()
    else:archive(sys.argv[1])
