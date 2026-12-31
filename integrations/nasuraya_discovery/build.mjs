import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
process.chdir(fileURLToPath(new URL('.', import.meta.url)));
const endpoint = process.argv[2] || 'https://your-worker.example.invalid/';
const url = new URL(endpoint);
if (url.protocol !== 'https:' || url.origin+'/' !== endpoint) throw Error('Expected an HTTPS origin with a trailing slash');
const nodes = [], connections = {};
function append(name, type, typeVersion, parameters) {
  const i = nodes.length;
  const previous = nodes.at(-1);
  if (previous) connections[previous.name] = { main: [[{node:name,type:'main',index:0}]] };
  nodes.push({id:'c71f5208-c948-4887-b48e-56c9945578d'+i, name, type:'n8n-nodes-base.'+type,
    typeVersion, position:[240*i, 0], parameters});
}
function get(name,url) {
  append(name,'httpRequest',4.2,{url,options:{timeout:12000,
    redirect:{redirect:{followRedirects:false}},
    response:{response:{fullResponse:true,neverError:true,responseFormat:'text'}}}});
  nodes.at(-1).onError = 'continueRegularOutput';
}
append('Start','manualTrigger',1,{});
get('GitHub main','https://api.github.com/repos/zurvanproject/zohraya/git/ref/heads/main');
get('Cloudflare Worker',endpoint);
get('Crossref','https://api.crossref.org/works?query.title=memory%20LLM%20agents&rows=10&select=DOI,title');
get('OpenAlex','https://api.openalex.org/works?filter=title.search:agent%20memory&per_page=10&select=doi,title');
append('Persian report','code',2,{jsCode:readFileSync('report.js','utf8')});
const workflow={name:'Nasuraya | پل زهرایا و پژوهش حافظهٔ عامل‌ها',nodes,connections,
  settings:{executionOrder:'v1'},active:false,pinData:{}};
writeFileSync(process.argv[3] || 'workflow.json',JSON.stringify(workflow,null,2)+'\n');
