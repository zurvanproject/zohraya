// R03 source-assisted structural checker. Usage: node tools/ritual_bagua_r03_check.cjs PASSES12.json PREAUDIT.json RESULTS.json
const fs=require('node:fs');
function audit(data,pre,pass3){
 const ref={patterns:{Qian:"111",Zhen:"100",Kan:"010",Gen:"001",Kun:"000",Xun:"011",Li:"101",Dui:"110"},early:["Qian","Xun","Kan","Gen","Kun","Zhen","Li","Dui"],late:["Li","Kun","Dui","Qian","Kan","Gen","Zhen","Xun"],squareEarly:[[7,2,9],[8,6,4],[3,10,5]],squareLate:[[4,9,2],[3,5,7],[8,1,6]],dotEarly:[[7,2,9],[8,null,4],[3,10,5]],dotLate:[[4,9,2],[3,null,7],[8,1,6]],edgesEarly:[[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10]],edgesLate:[[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9]]};
 const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const patternsOK=p=>Object.keys(p||{}).length===8&&Object.keys(ref.patterns).every(k=>p[k]===ref.patterns[k]);
 const score=p=>Object.fromEntries(Object.keys(ref).map(k=>[k,k==="patterns"?patternsOK(p[k]):equal(p[k],ref[k])]));
 const accept=p=>Object.values(score(p)).every(Boolean);
 const lines=m=>[...m,...[0,1,2].map(c=>m.map(r=>r[c])),[m[0][0],m[1][1],m[2][2]],[m[0][2],m[1][1],m[2][0]]].map(r=>r.reduce((a,b)=>a+b,0));
 const e=ref.squareEarly,l=ref.squareLate;
 const earlySums=lines(e),lateSums=lines(l);
 const complement=e.every((r,i)=>r.every((v,j)=>v+l[i][j]===11));
 const rotatedMinusOne=e.map((r,i)=>e[2-i].map((_,j)=>e[2-i][2-j]-1));
 const endpointsSameGeometry=ref.edgesEarly.every(([a,b])=>ref.edgesLate.some(([c,d])=>11-a===d&&11-b===c));
 const trapKey=[false,earlySums.every(x=>x===18),l[1][1]===5,ref.dotEarly[1][1]!==null,e.every((r,i)=>r.every((v,j)=>v-1===l[i][j])),ref.patterns.Xun.split("").reverse().join("")===ref.patterns.Dui,ref.patterns.Kan.split("").reverse().join("")===ref.patterns.Li,true,false,false,true,true];
 const trapAudit=data.trap_attempt.map((x,i)=>({id:x.id,answer:x.answer,expected:trapKey[i],match:x.answer===trapKey[i],kind:[0,1,2,3,4,5,6,11].includes(i)?"structural":"visual_or_semantic_self_audit"}));
 const controls=[
 ["swap circles",p=>[p.early,p.late]=[p.late,p.early]],
 ["swap squares",p=>[p.squareEarly,p.squareLate]=[p.squareLate,p.squareEarly]],
 ["reverse line bits",p=>p.patterns.Xun="110"],
 ["replace early with unshifted Lo Shu",p=>p.squareEarly=p.squareLate],
 ["missing early edge",p=>p.edgesEarly.pop()],
 ["invent central dots",p=>p.dotEarly[1][1]=6],
 ["rotate page without recording",p=>p.squareLate=p.squareLate.slice().reverse()],
 ["duplicate ring symbol",p=>p.early[1]=p.early[0]],
 ["missing square cell",p=>p.squareLate[0].pop()]
 ].map(([name,mutate])=>{const p=JSON.parse(JSON.stringify(pass3));mutate(p);return {name,rejected:!accept(p),failed:Object.entries(score(p)).filter(([k,v])=>!v).map(([k])=>k)}});
 return {prelookup:{patterns:patternsOK(pre.patterns),early:equal(pre.early,ref.early),late:equal(pre.late,ref.late),squares_recalled:false,independent_score:null},passes:[...data.passes,pass3].map(p=>({pass:p.pass,checks:score(p),accepted:accept(p)})),controls,valid_control_accepted:accept(pass3),trapAudit,trap_assisted_score:trapAudit.filter(t=>t.match).length,trap_truth_balance:trapKey.filter(Boolean).length,earlySums,lateSums,cellwise_sum_11:complement,rotate_180_after_subtract_one_matches:equal(rotatedMinusOne,l),same_undirected_connector_geometry_under_complement:endpointsSameGeometry,scope:"expected values are own visual transcription; no independent evaluator or historical stroke-direction proof"};
}
if(require.main===module){const [a,b,c]=process.argv.slice(2).map(p=>JSON.parse(fs.readFileSync(p,'utf8'))); console.log(JSON.stringify(audit(a,b,c.pass3),null,2));}
module.exports={audit};
