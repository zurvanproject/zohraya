import {readFileSync,writeFileSync} from 'node:fs';
import {collect,indexRows,compare,receipt} from './direct.mjs';
const read = f=>readFileSync(new URL(f,import.meta.url),'utf8');
const {nodes,settings}=JSON.parse(read('workflow.json'));
nodes.pop(); // take only the trigger and the fixed read-only HTTP nodes
nodes[2].name='GitHub branch';
nodes[2].parameters.url='https://api.github.com/repos/zurvanproject/zohraya/branches/main';
const table = {__rl:true, mode:'name',value:'Nasuraya_DOI_Memory'};
function dataTable(name,operation,extra={},params={}) {
  nodes.push({name,type:'n8n-nodes-base.dataTable',typeVersion:1.1,
    parameters:{resource:'row',operation,dataTableId:table,...params},...extra});
}
function code(name, jsCode) {
  nodes.push({name,type:'n8n-nodes-base.code',typeVersion:2,parameters:{jsCode}});
}
function lookup(name) {
  dataTable(name,'get',{alwaysOutputData:true,executeOnce:true},{returnAll:false,limit:2001});
}
function program(...lines) {return lines.join('\n\n')}
code('Public report',program(collect,'return [{json:collect(name=>$(name).first().json)}];'));
lookup('Previous records');
code('Plan',program(indexRows,compare,
  "return [{json:compare($('Public report').first().json,indexRows($input.all().map(x=>x.json)))}];"));
nodes.push({name:'Has changes',type:'n8n-nodes-base.if',typeVersion:2.2,parameters:{
  conditions:{options:{caseSensitive:true,leftValue:'',typeValidation:'strict',version:2},
  conditions:[{id:'4df82176-9874-482a-849f-df0352891294',leftValue:'={{ $json.writes.length }}',
    rightValue:0,operator:{type:'number',operation:'gt'}}],combinator:'and'},options:{}}});
code('Changed records','return $input.first().json.writes.map(json=>({json}));');
dataTable('Save by DOI','upsert',{},{
  matchType:'allConditions',filters:{conditions:[{keyName:'doi',condition:'eq',keyValue:'={{ $json.doi }}'}]},
  columns:{mappingMode:'autoMapInputData',value:{},matchingColumns:[],schema:[],attemptToConvertTypes:false,convertFieldsToString:false},
  options:{}});
lookup('Check memory');
code('Persian receipt',program(indexRows,receipt,
  "return [{json:receipt($('Plan').first().json,indexRows($input.all().map(x=>x.json)))}];"));
const connections={};
for(const [i,n] of nodes.entries()) {
  n.id='ca6edbf1-1184-401b-89a6-42cdd009b2'+String(i).padStart(2,'0');
  n.position=[i*230,[9,10].includes(i)?-170:0];
  const target=j=>[{node:nodes[j].name,type:'main',index:0}];
  if(i+1<nodes.length) connections[n.name]={main:[target(i+1)]};
  if(n.name==='Has changes') connections[n.name].main.push(target(nodes.findIndex(v=>v.name==='Check memory')));
}
const wf={name:'Nasuraya | حافظهٔ پژوهش و اتصال مستقیم گیت‌هاب',nodes,connections,
  settings,active:false,pinData:{}};
writeFileSync(new URL('direct.json',import.meta.url),JSON.stringify(wf,null,2)+'\n');
