import argparse,csv,hashlib,json,os,pathlib,shutil,time,urllib.request,urllib.parse
import duckdb
BASE="https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/v2026.12.0/"
ROOT=pathlib.Path(os.environ.get("PUDL_WORK", "pudl-work")).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
DATA=ROOT/"data"; DATA.mkdir(exist_ok=True)
TMP=ROOT/"tmp"; TMP.mkdir(exist_ok=True)
MISSING={"_core_eia__forensics_entity_resolution_boilers":234489,"_core_eia__forensics_entity_resolution_generators":1852564,"_core_eia__forensics_entity_resolution_plants":927516,"_core_eia__forensics_entity_resolution_prime_mover_energy_sources":33461,"_core_eia__forensics_entity_resolution_utilities":297030,"_core_rus12__forensics_entity_resolution_borrowers":191,"_core_rus7__forensics_entity_resolution_borrowers":1814,"core_eia923__scd_prime_mover_energy_sources":306658,"core_ferc__entity_companies":6543,"core_rus__codes_fuel_types":15,"core_rus__codes_investment_types":11}
PREV14=[
("core_rus12__yearly_plant_costs","core_rus12__entity_borrowers",("borrower_id_rus",)),
("out_rus12__yearly_plant_costs","core_rus12__entity_borrowers",("borrower_id_rus",)),
("core_ferc1__yearly_steam_plants_fuel_sched402","core_pudl__assn_ferc1_pudl_plants",("utility_id_ferc1","plant_name_ferc1")),
("out_ferc1__yearly_steam_plants_fuel_sched402","core_pudl__assn_ferc1_pudl_plants",("utility_id_ferc1","plant_name_ferc1")),
("out_ferc1__yearly_steam_plants_fuel_sched402","core_pudl__entity_plants_pudl",("plant_id_pudl",)),
("out_ferc1__yearly_steam_plants_fuel_sched402","core_pudl__entity_utilities_pudl",("utility_id_pudl",)),
("core_ferc1__yearly_other_regulatory_liabilities_sched278","core_pudl__assn_ferc1_pudl_utilities",("utility_id_ferc1",)),
("out_ferc1__yearly_other_regulatory_liabilities_sched278","core_pudl__assn_ferc1_pudl_utilities",("utility_id_ferc1",)),
("out_ferc1__yearly_other_regulatory_liabilities_sched278","core_pudl__entity_utilities_pudl",("utility_id_pudl",)),
("out_ferc1__yearly_all_plants","core_pudl__assn_ferc1_pudl_plants",("utility_id_ferc1","plant_name_ferc1")),
("out_ferc1__yearly_all_plants","core_pudl__entity_plants_pudl",("plant_id_pudl",)),
("out_ferc1__yearly_all_plants","core_pudl__entity_utilities_pudl",("utility_id_pudl",)),
("out_pudl__yearly_assn_eia_ferc1_plant_parts","core_pudl__assn_ferc1_pudl_plants",("utility_id_ferc1","plant_name_ferc1")),
("out_pudl__yearly_assn_eia_ferc1_plant_parts","core_pudl__entity_plants_pudl",("plant_id_pudl",))]
def digest(p,alg="sha256"):
    h=hashlib.new(alg)
    with p.open("rb") as f:
        for b in iter(lambda:f.read(4*1024*1024),b""): h.update(b)
    return h.hexdigest()
def emit(o): print(json.dumps(o,sort_keys=True,default=str),flush=True)
def q(x): return '"'+x.replace('"','""')+'"'
def download(name,keep=()):
    if pathlib.PurePosixPath(name).name!=name or "\\" in name: raise ValueError("unsafe path")
    p=DATA/name
    if p.exists():
        os.utime(p,None);return p
    part=p.with_suffix(p.suffix+".part")
    for attempt in range(3):
        try:
            req=urllib.request.Request(BASE+urllib.parse.quote(name),headers={"Accept-Encoding":"identity","User-Agent":"pudl-reproducibility-audit/1.0"})
            with urllib.request.urlopen(req,timeout=90) as r:
                n=int(r.headers["Content-Length"])
                if r.status!=200 or not 0<n<=6000000000: raise ValueError("invalid response length")
                for old in sorted(DATA.glob("*.parquet"),key=lambda x:x.stat().st_mtime):
                    if shutil.disk_usage(DATA).free>=n+5*1024**3:break
                    if old not in keep:old.unlink()
                if shutil.disk_usage(DATA).free<n+5*1024**3:raise OSError("insufficient runner disk reserve")
                with part.open("wb") as f: shutil.copyfileobj(r,f,4*1024*1024)
            if part.stat().st_size!=n:raise IOError("download length mismatch")
            os.replace(part,p);return p
        except Exception:
            part.unlink(missing_ok=True)
            if attempt==2:raise
            time.sleep(2**attempt)
def sources():
    a=download("pudl_parquet_datapackage.json");b=download("etl_full_row_counts.csv")
    if digest(a,"md5")!="09a2196001f0ec42ae2ddc22dfacb7b9" or digest(b,"md5")!="30b017e7b9d8fbd695f36d66f6dc3aac":raise ValueError("source hash mismatch")
    rs=json.loads(a.read_text())["resources"];counts={};seen=set()
    for row in csv.DictReader(b.open(newline="")):
        k=(row["table_name"],row["partition"])
        if k in seen or not row["row_count"].isdigit():raise ValueError("bad count row")
        seen.add(k);counts[k[0]]=counts.get(k[0],0)+int(row["row_count"])
    assert len(rs)==380 and len(counts)==369 and len(seen)==6268
    expected={**MISSING,**counts};assert sum(expected.values())==1722545726
    assert set(expected)=={r["name"] for r in rs}
    return {r["name"]:r for r in rs},counts,expected
def remaining(rs,counts):
    codes={n for n in rs if "__codes_" in n}
    old={n for n,r in rs.items() if n not in codes and r["schema"].get("primaryKey") and any(f["reference"]["resource"] in codes for f in r["schema"].get("foreignKeys",[])) and counts.get(n,10**15)<=50000}
    assert len(old)==17 and len(codes)==46
    done=0;rest=[]
    for n,r in rs.items():
        for i,f in enumerate(r["schema"].get("foreignKeys",[])):
            t=f["reference"]["resource"];c=counts.get(n,10**15);p=counts.get(t,10**15)
            prev=(n in old or (n=="core_eia__codes_balancing_authority_subregions" and t=="core_eia__codes_balancing_authorities") or (n not in codes and c<=50000 and (t in codes or p<=250000)) or (n not in codes and 50000<c<=250000 and t in codes))
            if prev:done+=1
            else:rest.append((n,i,t,tuple(f["fields"]),tuple(f["reference"]["fields"])))
    assert done==365 and len(rest)==391
    old14=[r for r in rest if (r[0],r[2],r[3]) in PREV14]
    assert len(old14)==14
    rest=[r for r in rest if (r[0],r[2],r[3]) not in PREV14]
    assert len(rest)==377
    return sorted(rest)
def connect():
    c=duckdb.connect()
    c.execute("SET threads=2");c.execute("SET memory_limit='5GB'")
    c.execute("SET preserve_insertion_order=false")
    c.execute("SET temp_directory=?", [str(TMP)])
    c.execute("SET max_temp_directory_size='8GB'")
    if c.execute("SELECT count(*) FROM duckdb_settings() WHERE name='enable_geoparquet_conversion'").fetchone()[0]:c.execute("SET enable_geoparquet_conversion=false")
    return c
def fk(c,child,parent,fields,ref,expected):
    if not fields or len(fields)!=len(ref):raise ValueError("invalid FK arity")
    nonnull=" AND ".join("c."+q(x)+" IS NOT NULL" for x in fields)
    equal=" AND ".join("c."+q(x)+" = p."+q(y) for x,y in zip(fields,ref))
    n,checked=c.execute(f"SELECT count(*),count(*) FILTER (WHERE {nonnull}) FROM read_parquet(?) c",[str(child)]).fetchone()
    pn=c.execute("SELECT count(*) FROM read_parquet(?)",[str(parent)]).fetchone()[0]
    if (n,pn)!=expected:raise ValueError("row count mismatch")
    orphan=c.execute(f"SELECT count(*) FROM read_parquet(?) c WHERE {nonnull} AND NOT EXISTS (SELECT 1 FROM read_parquet(?) p WHERE {equal})",[str(child),str(parent)]).fetchone()[0]
    return {"checked":checked,"skipped":n-checked,"orphans":orphan,"child_rows":n,"parent_rows":pn}
def content(c,p,schema,expected):
    actual=[x[0] for x in c.execute("DESCRIBE SELECT * FROM read_parquet(?)",[str(p)]).fetchall()]
    fields=[x["name"] for x in schema["fields"]]
    if set(actual)!=set(fields) or len(actual)!=len(fields):raise ValueError("schema mismatch")
    pk=schema.get("primaryKey") or []
    if isinstance(pk,str):pk=[pk]
    req=[f["name"] for f in schema["fields"] if f.get("constraints",{}).get("required") is True]
    nullpk=" OR ".join(q(x)+" IS NULL" for x in pk) or "FALSE"
    nullreq=" OR ".join(q(x)+" IS NULL" for x in req) or "FALSE"
    n,fp,np,nr=c.execute(f"SELECT count(*),bit_xor(hash(t)),count(*) FILTER (WHERE {nullpk}),count(*) FILTER (WHERE {nullreq}) FROM read_parquet(?) t",[str(p)]).fetchone()
    du=None
    if pk:
        keys=",".join(q(x) for x in pk)
        du=int(c.execute(f"SELECT coalesce(sum(n-1),0) FROM (SELECT count(*) n FROM read_parquet(?) GROUP BY {keys} HAVING count(*)>1)",[str(p)]).fetchone()[0])
    return {"rows":n,"expected":expected,"all_column_xor":str(fp),"null_pk":np if pk else None,"duplicate_pk":du,"null_required":nr,"status":"PASS" if n==expected and np==0 and nr==0 and du in (None,0) else "FAIL"}
def selftest():
    c=connect()
    a=ROOT/"test-child.parquet";b=ROOT/"test-parent.parquet"
    c.execute("COPY (SELECT * FROM (VALUES (1,10),(2,20),(3,NULL),(3,99)) t(id,k)) TO ? (FORMAT PARQUET)",[str(a)])
    c.execute("COPY (SELECT * FROM (VALUES (10),(20)) t(k)) TO ? (FORMAT PARQUET)",[str(b)])
    f=fk(c,a,b,["k"],["k"],(4,2));assert (f["checked"],f["skipped"],f["orphans"])==(3,1,1)
    v=content(c,a,{"fields":[{"name":"id","constraints":{"required":True}},{"name":"k"}],"primaryKey":["id"]},4);assert v["status"]=="FAIL" and v["duplicate_pk"]==1
    v=content(c,b,{"fields":[{"name":"k","constraints":{"required":True}}],"primaryKey":["k"]},2);assert v["status"]=="PASS"
    c.close();emit({"event":"SELFTEST","status":"PASS","checks":3})
def main():
    ap=argparse.ArgumentParser();ap.add_argument("mode",choices=["fk","content","inventory","selftest"]);ap.add_argument("--shard",type=int,default=0);ap.add_argument("--shards",type=int,default=6);ap.add_argument("--table");a=ap.parse_args()
    selftest()
    if a.mode=="selftest":return
    rs,counts,expected=sources();rest=remaining(rs,counts)
    emit({"event":"INVENTORY","prior_fk":379,"remaining_fk":len(rest),"rows":sum(expected.values()),"duckdb":duckdb.__version__})
    if a.mode=="inventory":return
    receipts=[]
    if a.mode=="content":
        n=a.table
        assert n in {"out_vcerare__hourly_available_capacity_factor","core_epacems__hourly_emissions"}
        try:
            p=download(rs[n]["path"]);emit({"event":"DOWNLOADED","table":n,"bytes":p.stat().st_size})
            c=connect()
            try:r=content(c,p,rs[n]["schema"],expected[n])
            finally:c.close()
            r.update(table=n,sha256=digest(p),bytes=p.stat().st_size)
        except Exception as e:r={"table":n,"status":"BLOCKED","error":repr(e)}
        receipts.append(r);emit(r)
    else:
        names=sorted({r[0] for r in rest})
        selected=[r for r in rest if names.index(r[0])%a.shards==a.shard]
        for n,i,t,fields,ref in selected:
            r={"name":n,"ordinal":i,"target":t,"fields":fields,"ref":ref}
            try:
                child=download(rs[n]["path"]);parent=download(rs[t]["path"],keep=(child,))
                c=connect()
                try:r.update(fk(c,child,parent,fields,ref,(expected[n],expected[t])))
                finally:c.close()
                r["status"]="FAIL" if r["orphans"] else "PASS"
            except Exception as e:r.update(status="BLOCKED",error=repr(e))
            receipts.append(r);emit(r)
    failed=[x for x in receipts if x["status"]!="PASS"]
    emit({"event":"FINAL","mode":a.mode,"selected":len(receipts),"passed":len(receipts)-len(failed),"failed":len(failed),"checked":sum(x.get("checked",0) for x in receipts if x["status"]=="PASS")})
    if not receipts or failed:raise SystemExit(1)
if __name__=="__main__":main()
