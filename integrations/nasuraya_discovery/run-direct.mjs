// One-shot direct reader. --live makes public GETs, --example never calls a network.
// The selected database receives only normalized DOI and provider, never response headers.
import {spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {collect} from './direct.mjs';

const read = f=>JSON.parse(readFileSync(new URL(f,import.meta.url),'utf8'));
const [mode,db]=process.argv.slice(2);
if (!['--live','--example'].includes(mode) || !db || db.startsWith('-')) {
  console.error('Usage: node run-direct.mjs --example|--live /path/to/ledger.sqlite');
  process.exit(2);
}
const nodes=read('direct.json').nodes.filter(x=>x.type==='n8n-nodes-base.httpRequest');
const allowed=new Map([
  ['GitHub main','https://api.github.com/repos/zurvanproject/zohraya/git/ref/heads/main'],
  ['GitHub branch','https://api.github.com/repos/zurvanproject/zohraya/branches/main'],
  ['Crossref','https://api.crossref.org/works?query.title=memory%20LLM%20agents&rows=10&select=DOI,title'],
  ['OpenAlex','https://api.openalex.org/works?filter=title.search:agent%20memory&per_page=10&select=doi,title']
]);
if (nodes.length!==allowed.size || nodes.some(n=>allowed.get(n.name)!==n.parameters.url)) {
  throw Error('Review endpoints before running');
}
const replies={};
if (mode==='--example') {
  const x=read('observations.json');
  const ok=body=>({statusCode:200,body});
  replies['GitHub main']=ok({ref:'refs/heads/main',object:{type:'commit',sha:x.main}});
  replies['GitHub branch']=ok({name:'main',commit:{sha:x.main}});
  replies.Crossref=ok({message:{items:x.Crossref.map(DOI=>({DOI,title:['Example agent memory']}))}});
  replies.OpenAlex=ok({results:x.OpenAlex.map(doi=>({doi,title:'Example agent memory'}))});
} else {
  for (const [name,url] of allowed) {
    try {
      const r=await fetch(url,{headers:{'User-Agent':'ZohrayaDiscovery/1.1'},redirect:'error',
        signal:AbortSignal.timeout(12000)});
      replies[name]={statusCode:r.status,body:r.ok ? await r.text() : null};
    } catch { replies[name]={statusCode:0}; }
  }
}
const report=collect(n=>replies[n]);
const ledger=fileURLToPath(new URL('ledger.py',import.meta.url));
const proc=spawnSync('python3',[ledger,db,'-'],{input:JSON.stringify(report),encoding:'utf8'});
if(proc.error) throw proc.error;
if(proc.status!==0) throw Error(proc.stderr || 'Ledger failed');
const saved=JSON.parse(proc.stdout);
const links=report.reading_list.filter(p=>saved.new.includes(p.doi))
  .map(({title,doi,via})=>({title,via,url:'https://doi.org/'+doi}));
console.log(JSON.stringify({mode,check:report.check,main:report.main,github_http:report.http,
  coverage:report.coverage,sources:report.sources,found:report.unique_dois,
  added:links.length,stored:saved.total,source_pairs:saved.provenance_pairs,new_links:links},null,2));
if(report.check!=='agree' || report.coverage!=='both') process.exitCode=1;
