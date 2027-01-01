import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import worker from './worker.mjs';

const read = f => readFileSync(new URL(f,import.meta.url), 'utf8');
const wf=JSON.parse(read('workflow.json')), obs=JSON.parse(read('observations.json'));
const report = new Function('$',wf.nodes.at(-1).parameters.jsCode);
const ref = 'refs/heads/main';
const upstream={ref, object:{type:'commit',sha:obs.main}};
const expect={schema:'zohraya.ref.v1',repo:'zurvanproject/zohraya',ref,sha:obs.main};
const req=(path='/',method='GET')=>new Request('https://worker.example'+path, {method});
const resp=(body,statusCode=200)=>({statusCode,body});
function digest(change={}) {
  const sources={
    'GitHub main':resp(JSON.stringify(upstream)), 'Cloudflare Worker':resp(expect),
    'Crossref':resp({message:{items:obs.Crossref.map(DOI=>({DOI,title:['LLM agent memory']}))}}),
    'OpenAlex':resp({results:obs.OpenAlex.map(d=>({doi:'https://doi.org/'+d,title:'Memory for agents'}))}),
    ...change
  };
  return report(name=>({first:()=>({json:sources[name]})}))[0].json;
}

test('portable template matches code, manually triggered, four reads only',()=>{
  assert.equal(wf.nodes.at(-1).parameters.jsCode,read('report.js'));
  assert.equal(wf.active,false);
  assert.equal(wf.nodes[0].type,'n8n-nodes-base.manualTrigger');
  assert.equal(wf.nodes.length,6);
  assert.deepEqual(wf.nodes.slice(1,5).map(n=>new URL(n.parameters.url).hostname),
    ['api.github.com','your-worker.example.invalid','api.crossref.org','api.openalex.org']);
  for (const [i,n] of wf.nodes.entries()) {
    assert.ok(!n.credentials && !n.parameters.sendBody);
    assert.equal(n.parameters.method ?? 'GET','GET');
    if(i>0) assert.equal(wf.connections[wf.nodes[i-1].name].main[0][0].node,n.name);
  }
});
test('headers from the caller never go upstream, response verifies end to end',async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async (u,o)=>{
    assert.equal(u,'https://api.github.com/repos/zurvanproject/zohraya/git/ref/heads/main');
    assert.equal(o.method,'GET');
    assert.equal(o.redirect,'error');
    assert.equal(new Headers(o.headers).get('authorization'),null);
    return Response.json({...upstream,extra:'drop'});
  });
  const result=await worker.fetch(new Request(req(),{headers:{authorization:'example'}}));
  assert.equal(result.status,200);
  assert.equal(fetch.mock.callCount(),1);
  const body=await result.text();
  assert.deepEqual(JSON.parse(body),expect);
  assert.equal(digest({'Cloudflare Worker':resp(body)}).bridge,'matched');
});
test('path, query and method restrictions do not fetch',async t=>{
  const mock=t.mock.method(globalThis,'fetch',async()=>Response.json(upstream));
  for (const [request,status] of [[req('/x'),404],[req('/?url=x'),404],[req('/','POST'),405]]) {
    assert.equal((await worker.fetch(request)).status,status);
  }
  assert.equal(mock.mock.callCount(),0);
});
test('rate limit, server error, bad ref, wrong object, malformed SHA, timeout',async t=>{
  const returns=[new Response('',{status:429}),new Response('',{status:500}),
    Response.json({...upstream,ref:'refs/heads/other'}),
    Response.json({ref,object:{type:'tree',sha:obs.main}}),
    Response.json({ref,object:{type:'commit',sha:'xyz'}})];
  t.mock.method(globalThis,'fetch',async()=>{if(!returns.length) throw Error('test');return returns.shift()});
  for (const expected of [503,502,502,502,502,502]) {
    const out=await worker.fetch(req());
    assert.equal(out.status,expected);
    assert.equal(out.headers.get('cache-control'),'no-store');
  }
});
test('cache reuse within TTL and cold cache recovery',async t=>{
  const mock=t.mock.method(globalThis,'fetch',async()=>Response.json(upstream));
  const pending=[], ctx={waitUntil:p=>pending.push(p)};
  const map=new Map();
  globalThis.caches={default:{match:async k=>map.get(k.url)?.clone(),put:async(k,v)=>map.set(k.url,v)}};
  try {
    for(let i=0;i<3;i++) {
      const out=await worker.fetch(req(),{},ctx);
      assert.equal(out.headers.get('cache-control'),'public, max-age=120');
      assert.deepEqual(await out.json(),expect);
      await Promise.all(pending);
    }
    assert.equal(mock.mock.callCount(),1);
    map.clear();
    assert.equal((await worker.fetch(req(),{},ctx)).status,200);
    assert.equal(mock.mock.callCount(),2);
  } finally {delete globalThis.caches}
});
test('HTTP 200 alone never proves a bridge',()=>{
  for(const [w,state] of [['Hello World!','starter'],['<html>','invalid'],[{...expect,sha:'a'.repeat(40)},'mismatch'],[{...expect,repo:'other'},'invalid']]){
    assert.equal(digest({'Cloudflare Worker':resp(w)}).bridge,state);
  }
  assert.equal(digest({'GitHub main':{error:'timeout'}}).bridge,'unverified');
  assert.equal(digest({'Cloudflare Worker':resp(expect,503)}).bridge,'unavailable');
});
test('replay transcribed DOI sets with placeholder titles and shared provenance',()=>{
  const result=digest();
  assert.equal(result.unique_dois,19);
  assert.equal(result.reading_list[0].doi,'10.52202/085713-0593');
  assert.deepEqual(result.reading_list[0].via,['Crossref','OpenAlex']);
  assert.equal(digest({'OpenAlex':resp(null,429)}).unique_dois,10);
  assert.equal(digest({'Crossref':{error:'offline'}}).unique_dois,10);
});
test('malformed, duplicate, noisy and off-topic metadata',()=>{
  const rows=[
    {title:'Memory for agents',doi:'https://doi.org/10.1000/aBc'},
    {title:'Agent Memory',doi:'10.1000/ABC'},
    {title:'Memory for robots',doi:'10.1000/def'},
    {title:'Agent memory',doi:'javascript:bad'},null
  ];
  const out=digest({Crossref:resp(null,500),OpenAlex:resp({results:rows})});
  assert.equal(out.unique_dois,1);
  assert.deepEqual(out.reading_list[0].via,['OpenAlex']);
});
