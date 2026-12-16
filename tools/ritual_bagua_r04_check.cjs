function audit(ref,pre,a,third) {
 const eq=(x,y)=>Array.isArray(x)?Array.isArray(y)&&x.length===y.length&&x.every((v,i)=>eq(v,y[i])):x&&typeof x==="object"?y&&Object.keys(x).length===Object.keys(y).length&&Object.keys(x).every(k=>eq(x[k],y[k])):x===y;
 const check=p=>Object.keys(ref).map(k=>[k,eq(ref[k],p[k])]);
 const passChecks=[...a.bagua,...(third?[third]:[])].map(p=>({pass:p.pass,checks:Object.fromEntries(check(p)),complete:check(p).every(x=>x[1])}));
 const valid=JSON.parse(JSON.stringify(a.bagua[0]));
 const mutants=[
 ["reversed bit reading",p=>p.patterns.Gen="100"],
 ["duplicate symbol",p=>p.early[0]="Kun"],
 ["swapped rings",p=>[p.early,p.late]=[p.late,p.early]],
 ["swapped ring number sequences",p=>[p.early_ring_numbered,p.late_ring_numbered]=[p.late_ring_numbered,p.early_ring_numbered]],
 ["ring/square conflation",p=>p.early_ring_numbered[0]="Qian"],
 ["page axes swapped",p=>[p.positions[0],p.positions[7]]=[p.positions[7],p.positions[0]]],
 ["square center error",p=>p.early_square[1][1]=5],
 ["square swap",p=>[p.early_square,p.late_square]=[p.late_square,p.early_square]]
 ];
 const controls=mutants.map(([name,mutate])=>{let p=JSON.parse(JSON.stringify(valid));mutate(p);return {name,rejected:!check(p).every(x=>x[1])}});
 const hamming=(x,y)=>[...x].filter((v,i)=>v!==y[i]).length;
 const ring=(r)=>r.map((v,i)=>hamming(ref.patterns[v],ref.patterns[r[(i+1)%8]]));
 const e=ring(ref.early_ring_numbered),l=ring(ref.late_ring_numbered);
 const keys=[true,false,true,false,true,false,true,false,true,false,true,false];
 return {prelookup:{patterns:eq(pre.patterns,ref.patterns),early:eq(pre.prenatal,ref.early),late:eq(pre.postnatal,ref.late),squares:eq(pre.squares.prenatal,ref.early_square)&&eq(pre.squares.postnatal,ref.late_square),ring_labels_attempted:false},passChecks,controls,valid_accepted:check(valid).every(x=>x[1]),trap_checks:a.traps.map((t,i)=>({id:t.id,match:t.answer===keys[i]})),balanced:keys.filter(Boolean).length===6,ring_number_same_symbol:ref.early_ring_numbered.filter((v,i)=>v===ref.late_ring_numbered[i]),ring_hamming:{early:e,late:l,early_sum:e.reduce((a,b)=>a+b,0),late_sum:l.reduce((a,b)=>a+b,0)},square_complement:ref.early_square.every((row,i)=>row.every((v,j)=>v+ref.late_square[i][j]===11)),independent_score:null};
}
if(typeof module!=='undefined') module.exports={audit};
