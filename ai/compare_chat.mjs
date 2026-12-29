// Compares the rules of the chat with rules + language model. Start first: python src/assistant.py, python src/serve.py
// Usage: node ai/compare_chat.mjs [address]. messages_final.mjs was used once after building; do not tune the chat on it.
import fs from "node:fs"; import { pathToFileURL, fileURLToPath } from "node:url";
const root=fileURLToPath(new URL("..",import.meta.url)); const site=process.argv[2]||"http://localhost:8000"; const imp=p=>import(pathToFileURL(p));
const {createReader}=await imp(root+"/app/js/understand.js"); const A=await imp(root+"/app/js/assistant.js");
const j=f=>JSON.parse(fs.readFileSync(root+"/data/processed/app/"+f+".json","utf8")); const K=j("candidates").kreise; const read=createReader([...new Set(j("places").rows.map(r=>r[0]))],K);
const ok=(a,e)=>{if(e==="other")return a.action==="other";if(a.action!=="search")return false;if(e.k?!(a.kreise?.length===1&&K[a.kreise[0]].name===e.k):!([a.place].flat().includes(e.place)))return false;return ["radius_km","charger","budget_eur","budget_ac_eur","budget_dc_eur","count"].every(f=>(a[f]??null)===(e[f]??null))};
let on=false;for(let i=0;i<10&&!on;i++){const r=await fetch(site+"/api/assistant").then(r=>r.json()).catch(()=>({}));on=r.on;if(!on)await new Promise(r=>setTimeout(r,500))}
if(!on){console.error("The model is not running: python src/assistant.py");process.exit(1)}
for(const [name,f] of [["seen while building","messages_seen"],["final test","messages_final"]]){const {CASES}=await imp(`${root}/ai/${f}.mjs`);let R=0,C=0,M=0,asked=0,worse=[],bad=[],T=[];
 for(const [q,e] of CASES){const r=read(q);let c=r;const t=Date.now();const need=A.unclear(q,[r.place||[],(r.kreise||[]).map(i=>K[i].name)].flat(2));let raw=null;
  if(need){asked++;const x=await fetch(site+"/api/assistant",{method:"POST",body:JSON.stringify({text:q})});raw=x.ok?await x.json():null;if(raw)c=A.combine(r,A.checked(raw,q,read));T.push(Date.now()-t)}
  const a=ok(r,e),b=ok(c,e);R+=a;C+=b;if(raw?ok(A.checked(raw,q,read),e):a)M++;if(a&&!b)worse.push(q);if(!b)bad.push(q+"\n      got "+JSON.stringify(c)+"\n      model "+JSON.stringify(raw))}
 T.sort((a,b)=>a-b);const n=CASES.length;console.log(`${name}: rules ${R}/${n} = ${(R/n*100).toFixed(0)}% | model ${M}/${n} | rules + model ${C}/${n} = ${(C/n*100).toFixed(0)}% | model asked ${asked}x, median ${T[T.length>>1]/1000}s, slowest ${T.at(-1)/1000}s`);
 console.log("  worse than rules:",worse);console.log("  wrong:\n    "+bad.join("\n    "))}
