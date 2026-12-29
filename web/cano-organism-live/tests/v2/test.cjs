const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict'),{webcrypto,createHash}=require('node:crypto'),{test}=require('node:test');
const src=fs.readFileSync(process.env.APP||'app.js','utf8');
const anchor=JSON.parse(fs.readFileSync('anchor.json')), daily=JSON.parse(fs.readFileSync('daily.json'));
function canonical(v){if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';if(v&&typeof v==='object')return '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';return JSON.stringify(v)}
function hash(v){return createHash('sha256').update(canonical(v)+'\n').digest('hex')}
function sign(v){let b={...v};delete b.sha256;return {...b,sha256:hash(b)}}
const state=structuredClone(anchor.state);state.metrics.tick=192;
const v2=sign({schema:'genome-replay-checkpoint-v2',policy:'maintenance-first-budget-v1',anchor,ticks:192,state});
const r2=sign({schema:'cano-calendar-digital-cycle-v2',day:'2026-11-30',tick:192,parameters:anchor.parameters,policy:v2.policy,anchor_sha256:anchor.sha256,transition_tick:184,observed:state.metrics,division_disabled_control:{...daily.division_disabled_control,tick:192},state_sha256:hash(state),interpretation:'Deterministic offline digital-organism simulation; births are not proof of learning, living cells, or physical self-replication.'});
function node(){return {textContent:'',dataset:{},style:{},children:[],setAttribute(){},removeAttribute(){},replaceChildren(){this.children=[]},appendChild(n){this.children.push(n)},addEventListener(){}}}
async function load(s,r){let nodes=new Map(),gets=[];const el=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id)};const context={document:{getElementById:el,createElementNS:()=>node()},crypto:webcrypto,TextEncoder,AbortController,setTimeout,clearTimeout,fetch:async url=>{gets.push(url);return {ok:true,json:async()=>structuredClone(url.endsWith('genome-state.json')?s:r)}}};const cutoff=src.indexOf("\nel('refresh').addEventListener('click',load);");assert.ok(cutoff>0);vm.createContext(context);await vm.runInContext(src.slice(0,cutoff)+'\nload()',context);return {status:el('statusPill').dataset.status,pop:el('population').textContent,error:el('errorDetail').textContent,gets}}
function ok(x){assert.notEqual(x.status,'error',x.error);assert.equal(x.pop,12)}function bad(x){assert.equal(x.status,'error');assert.equal(x.pop,'—')}
test('original actual V1 report remains accepted',async()=>ok(await load(anchor,daily)));
test('V2 next-day isolated fixture displays population',async()=>ok(await load(v2,r2)));
test('migration day retains signed V1 report',async()=>ok(await load(sign({...v2,ticks:184,state:anchor.state}),daily)));
test('forged outer digest rejected',async()=>bad(await load({...v2,sha256:'0'.repeat(64)},r2)));
test('re-signed invalid anchor rejected',async()=>bad(await load(sign({...v2,anchor:{...anchor,sha256:'1'.repeat(64)}}),r2)));
test('re-signed mismatched report anchor rejected',async()=>bad(await load(v2,sign({...r2,anchor_sha256:'2'.repeat(64)}))));
test('re-signed wrong policy rejected',async()=>bad(await load(sign({...v2,policy:'other'}),sign({...r2,policy:'other'}))));
test('re-signed wrong resource settings rejected',async()=>bad(await load(v2,sign({...r2,parameters:{...r2.parameters,resources_per_tick:99}}))));
test('changed migration-day state rejected',async()=>bad(await load(sign({...v2,ticks:184,state:{...anchor.state,next_id:999}}),daily)));
test('wrong transition tick rejected',async()=>bad(await load(v2,sign({...r2,transition_tick:176}))));
test('wrong schema pairing rejected',async()=>bad(await load(v2,sign({...r2,schema:daily.schema}))));
test('nonzero division-disabled control rejected',async()=>bad(await load(v2,sign({...r2,division_disabled_control:{...r2.division_disabled_control,births:1}}))));
