import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {collect,indexRows,compare,receipt} from './direct.mjs';
const read=f=>JSON.parse(readFileSync(new URL(f,import.meta.url),'utf8'));
const obs=read('observations.json'),wf=read('direct.json');
const ok=body=>({statusCode:200,body:JSON.stringify(body)});
const success={
  'GitHub main':ok({ref:'refs/heads/main',object:{type:'commit',sha:obs.main}}),
  'GitHub branch':ok({name:'main',commit:{sha:obs.main}}),
  Crossref:ok({message:{items:obs.Crossref.map(DOI=>({title:['Agent memory'],DOI}))}}),
  OpenAlex:ok({results:obs.OpenAlex.map(d=>({title:'LLM Memory',doi:'https://doi.org/'+d}))})
};
const go=over=>collect(k=>({...success,...over})[k]);
test('manual direct route needs no worker or credential',()=>{
  assert.equal(wf.active,false);
  assert.deepEqual(wf.nodes.filter(n=>n.parameters.url).map(n=>new URL(n.parameters.url).hostname),
    ['api.github.com','api.github.com','api.crossref.org','api.openalex.org']);
  assert.ok(wf.nodes.every(n=>!n.credentials && !n.parameters.sendBody));
  assert.deepEqual(wf.nodes.filter(n=>n.parameters.operation).map(n=>n.parameters.operation),
    ['get','upsert','get']);
  assert.deepEqual(wf.connections['Has changes'].main.map(p=>p[0].node),['Changed records','Check memory']);
});
test('direct comparison is independent of the two discovery replies',()=>{
  assert.equal(go().check,'agree');
  assert.equal(go({'GitHub branch':ok({name:'main',commit:{sha:'a'.repeat(40)}})}).check,'different');
  assert.equal(go({'GitHub main':{statusCode:403}}).check,'incomplete');
  assert.equal(go({'GitHub main':ok({ref:'refs/heads/other',object:{type:'commit',sha:obs.main}})}).check,'incomplete');
  assert.equal(go({Crossref:{statusCode:429}}).coverage,'partial');
  assert.equal(go({OpenAlex:{error:'x'},Crossref:{error:'x'}}).coverage,'unavailable');
});
test('compiled code nodes read back three runs and skip unchanged items',()=>{
  let saved=[];
  for(const count of [19,0,0]){
    const results={};
    const run=(name,incoming)=>{
      const src=wf.nodes.find(n=>n.name===name).parameters.jsCode;
      const fn=new Function('$','$input',src);
      const data=(incoming||[]).map(json=>({json}));
      const items=fn(key=>({first:()=>({json:results[key]??success[key]})}),
        {all:()=>data,first:()=>data[0]});
      results[name]=items[0]?.json;
      return items.map(x=>x.json);
    };
    run('Public report');
    const [plan]=run('Plan',saved.length?saved:[{}]);
    assert.equal(plan.writes.length,count);
    if(count) saved=run('Changed records',[plan]);
    const [out]=run('Persian receipt',saved);
    assert.deepEqual([out.stored,out.new_count,out.written],[19,count,count]);
  }
});
test('recovery only adds missing links and titles cannot act as expressions',()=>{
  const first=compare(go({Crossref:{statusCode:503}}),new Map());
  const back=compare(go(),indexRows(first.writes));
  assert.deepEqual([back.fresh.length,back.writes.length],[9,10]);
  assert.equal(back.writes.find(x=>x.doi===obs.Crossref[0]).via,'Crossref|OpenAlex');
  assert.equal(compare(go({OpenAlex:{}}),indexRows(compare(go(),new Map()).writes)).writes.length,0);
  assert.equal(go({Crossref:ok({message:{items:[{title:['=Agent Memory'],DOI:'10.1000/a'}]}})}).unique_dois,10);
});
test('no false receipt on missing rows, duplicates, failed writes or unsafe scale',()=>{
  const plan=compare(go(),new Map());
  assert.throws(()=>receipt(plan,new Map()));
  assert.throws(()=>indexRows([...plan.writes,...plan.writes]));
  assert.throws(()=>indexRows(Array.from({length:2001},(_,i)=>({doi:String(i)}))));
  const m=indexRows(plan.writes);
  m.set(plan.writes[0].doi,{via:'mismatch'});
  assert.throws(()=>receipt(plan,m));
});
