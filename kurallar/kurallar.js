'use strict';
function KuralMotoru(C){
 const trim=x=>typeof x==='string'?x.trim():'', id=x=>trim(x).toLocaleLowerCase('tr-TR');
 const valid=(x,n=3)=>trim(x).length>=n && /[\p{L}\p{N}]/u.test(x) && !/^(?:tbd|test|yok|hayır|evet|sonra|[.?-]+|bilinmiyor|belirsiz|tamam|n\/a|daha sonra|beklemede|henüz yok|yoktur|belli değil|gerek yok|yapılacak|eksik)$/iu.test(trim(x)) && !/^(.)\1{3,}$/u.test(trim(x));
 const norm=x=>Array.isArray(x)?x.map(norm):(x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,norm(x[k])])):x);
 const same=(a,b)=>JSON.stringify(norm(a))===JSON.stringify(norm(b));
 const dict=o=>typeof o==='object'&&o!==null&&!Array.isArray(o);
 function empty(){return {format:'cekim-1',rules:C.version,c:{v:{},flags:{},reasons:{},note:'',scenes:[],places:[],props:[],cast:[],outputs:[],queries:[],sourceFile:''},confirm:null,t:{plans:[],checks:{},reviewer:'',reason:'',blocks:'',release:null},out:{checks:{},items:{},who:'',ref:'',issue:'',release:null}}}
 const enabled=(d,w)=>w==='*'||d.c.flags[w]===true;
 const fields=d=>C.fields.filter(f=>enabled(d,f.when));
 const rules=d=>C.rules.filter(r=>enabled(d,r.when));
 const entityList=d=>Object.keys(C.entities).filter(k=>k!=='plans'&&enabled(d,C.entities[k].when));
 const cols=(d,k)=>C.entities[k].cols.filter(([p])=>p==='people'?enabled(d,'cast'):p==='things'?enabled(d,'props'):true);
 function validateFormat(d){
  if(!dict(d)||d.format!=='cekim-1'||d.rules!==C.version||!dict(d.c)||!dict(d.c.v)||!dict(d.c.flags)||!dict(d.c.reasons)||!Array.isArray(d.c.queries))throw Error('Beklenen kayıt biçimi veya kural sürümü uyuşmuyor.');
  function safe(o,depth=0){if(depth>12)throw Error('Fazla iç içe veri.');if(o&&typeof o==='object')for(const k of Object.keys(o)){if(['__proto__','prototype','constructor'].includes(k))throw Error('Geçersiz alan.');safe(o[k],depth+1)}}
  safe(d);
  for(const key of Object.keys(C.entities).filter(k=>k!=='plans')) if(!Array.isArray(d.c[key])||!d.c[key].every(dict))throw Error('Kayıt listesi eksik veya hatalı.');
  if(!d.c.queries.every(q=>dict(q)&&typeof q.question==='string'))throw Error('Geçersiz soru kaydı.');
  if(!dict(d.t)||!Array.isArray(d.t.plans)||!d.t.plans.every(dict)||!dict(d.t.checks)||!dict(d.out)||!dict(d.out.checks)||!dict(d.out.items))throw Error('Yapım bilgileri geçersiz.');
  for(const a of [d.t.checks,d.out.checks,d.out.items])if(!Object.values(a).every(dict))throw Error('Kanıt kayıtları geçersiz.');
  return d
 }
 function clientCopy(d){
  const a=empty();a.c=JSON.parse(JSON.stringify(d.c));if(signed(d.confirm,d.c))a.confirm={at:d.confirm.at,snapshot:JSON.parse(JSON.stringify(a.c))};
  return a
 }
 const deps=[['voice','audio'],['music','audio'],['wear','cast'],['ai','digital']];
 function clientIssues(d){
  const z=[],add=(p,key,label)=>z.push({p,key,label}),c=d.c;
  for(const f of fields(d))if(!valid(c.v[f.id],['title','revision'].includes(f.id)?1:f.n===1?2:8))add(f.p,f.id,f.label);
  for(const [k,label] of Object.entries(C.flags))if(typeof c.flags[k]!=='boolean')add(1,'f-'+k,'Kapsam kararı · '+label);
  for(const [k,label] of Object.entries(C.flags))if(c.flags[k]===false&&!valid(c.reasons[k],5))add(1,'why-'+k,'Kapsam dışı bırakma gerekçesi · '+label);
  for(const key of ['cast','props'])if(c.flags[key]===false&&c[key].length)add(1,'f-'+key,'Kapsam kararı ile kayıtlar çelişiyor · '+C.flags[key]);
  for(const [a,b] of deps)if(c.flags[a]===true&&c.flags[b]===false)add(1,'f-'+b,C.flags[a]+' seçildiği için “'+C.flags[b]+'” de gerekli.');
  if(c.flags.variants===false&&c.outputs.length>1)add(1,'f-variants','Birden fazla teslim var. Sürüm kapsamını düzeltin.');
  if(c.flags.voice===true&&/^(sessiz|ses yok)(?:[.,! ]|$)/i.test(trim(c.v.sound)))add(2,'sound','Konuşma ve sessiz anlatım kararları çelişiyor.');
  for(const k of entityList(d)){
   const en=C.entities[k],ids=new Set();
   if(!c[k].length)add(5,k,en.label+' kaydı eksik');
   c[k].forEach((row,i)=>{
    const base=k+'-'+i+'-',label=en.label+' '+(trim(row.id)||i+1)+' · ';
    for(const [key,title] of cols(d,k)){
     const value=trim(row[key]);
     if(!value||(!['id','people','things','place','time','name','duration'].includes(key)&&!valid(value,3)))add(5,base+key,label+title);
    }
    const code=id(row.id);
    if(code&&(!/^[\p{L}\p{N}._-]+$/u.test(code)||code==='yok'||ids.has(code)))add(5,base+'id',label+'Kod benzersiz olmalı. Boşluk ve virgül kullanmayın.');
    ids.add(code)
   })
  }
  for(const [key,type] of [['place','places'],['people','cast'],['things','props']]){
   if(!entityList(d).includes(type))continue;
   const known=new Set(c[type].map(r=>id(r.id))),used=new Set();
   c.scenes.forEach((r,i)=>{
    const value=id(r[key]);if(!value||(key!=='place'&&value==='yok'))return;
    for(const v of value.split(',').map(id)){used.add(v);if(!known.has(v)||!v)add(5,'scenes-'+i+'-'+key,'Sahne '+(r.id||i+1)+' · Eşleşmeyen '+C.entities[type].label.toLowerCase()+' kodu '+v)}
   });
   c[type].forEach((r,i)=>{if(id(r.id)&&!used.has(id(r.id)))add(5,type+'-'+i+'-id',C.entities[type].label+' '+r.id+' hiçbir sahneye bağlı değil.')})
  }
  c.queries.forEach((q,i)=>{if(!valid(q.answer,5)||!valid(q.question))add(6,'query'+i,'Açık soru · '+q.question)});
  return z
 }
 function planIssues(d){
  const z=[],add=(k,label)=>z.push({p:7,key:k,label}),sc=new Set(d.c.scenes.map(r=>id(r.id))),used=new Set(),ids=new Set();
  for(const [i,row] of d.t.plans.entries()){
   const base='plans-'+i+'-',key=id(row.id);
   for(const [p,title] of cols(d,'plans'))if(!trim(row[p])||(!['id','scene','previous'].includes(p)&&!valid(row[p],3)))add(base+p,'Plan '+(row.id||i+1)+' · '+title);
   if(key&&(!/^[\p{L}\p{N}._-]+$/u.test(key)||['başlangıç','baslangic'].includes(key)||ids.has(key)))add(base+'id','Plan kodu geçersiz veya tekrarlı · '+key);
   ids.add(key);used.add(id(row.scene));
   if(!sc.has(id(row.scene)))add(base+'scene','Planın sahnesi bulunamadı · '+(row.id||i+1));
  }
  const start=k=>k==='başlangıç'||k==='baslangic';
  const prev=new Map(d.t.plans.map(p=>[id(p.id),id(p.previous)])),visited=new Set();
  d.t.plans.forEach((p,i)=>{
   const first=id(p.previous),at='plans-'+i+'-previous';
   if(first&&!start(first)&&!ids.has(first))add(at,'Önceki plan bulunamadı · '+p.id);
   let curr=id(p.id);const trail=new Set();
   while(curr&&prev.has(curr)&&!visited.has(curr)){
    if(trail.has(curr)){add(at,'Plan bağlantısı kendi üzerine dönüyor · '+curr);break}
    trail.add(curr);curr=prev.get(curr)
   }
   for(const v of trail)visited.add(v)
  });
  for(const s of sc)if(!used.has(s))add('plans','Plansız sahne · '+s);
  return z
 }
 function check(r,part){const a=part.checks[r.id];return !!(a&&a.ok===true&&valid(a.ref,5)&&valid(a.answer,8))}
 const timeOK=s=>typeof s==='string' && !isNaN(Date.parse(s));
 const signed=(sig,data)=>dict(sig)&&timeOK(sig.at)&&same(sig.snapshot,data);
 const copy=o=>JSON.parse(JSON.stringify(o));
 const shotData=d=>({rules:C.version,c:d.c,confirmed:d.confirm?.at,plans:d.t.plans,checks:d.t.checks,reviewer:d.t.reviewer,reason:d.t.reason,blocks:d.t.blocks});
 const items=d=>['plans','outputs'].flatMap(k=>(k==='plans'?d.t.plans:d.c.outputs).map((p,i)=>({id:k+'-'+i,label:C.entities[k].label+' '+(p.id||i+1)+' · '+(k==='plans'?p.scene:p.name)})));
 const outData=d=>({items:d.out.items,approved:d.t.release?.at,ref:d.out.ref,who:d.out.who,issue:d.out.issue,checks:d.out.checks});
 function evaluate(d){
  validateFormat(d);
  const missing=clientIssues(d), ri=rules(d), problems=planIssues(d), okClient=!missing.length&&signed(d.confirm,d.c);
  if(!okClient)problems.unshift({p:6,key:'confirm',label:'Güncel proje sahibi beyanı gerekli.'});
  if(!valid(d.t.reviewer,3))problems.push({p:9,key:'reviewer',label:'Çekim kararı sorumlusu'});
  if(!valid(d.t.reason,8))problems.push({p:9,key:'reason',label:'Senaryo, kapsam, kanıt ve yetki incelemesi'});
  if(typeof d.t.blocks!=='string'||trim(d.t.blocks))problems.push({p:9,key:'blocks',label:'Açık çelişki veya risk · '+d.t.blocks});
  const post=[];
  for (const r of ri){
   if(!check(r,d.t))problems.push({p:8,key:'r'+r.id,code:r.id,label:r.id+' · '+r.question});
   if(!check(r,d.out))post.push({p:10,key:'r'+r.id,code:r.id,label:r.id+' · '+r.accept})
  }
  const canSign=okClient&&!problems.length, shoot=canSign&&signed(d.t.release,shotData(d));
  if(!valid(d.out.ref,5))post.push({p:10,key:'outref',label:'Teslim dosyaları ve sürüm referansı'});
  if(!valid(d.out.who,3))post.push({p:10,key:'whofinal',label:'Nihai kabul sorumlusu'});
  if(typeof d.out.issue!=='string'||trim(d.out.issue))post.push({p:10,key:'issue',label:'Açık sonuç bulgusu'});
  for(const row of items(d))if(!check(row,{checks:d.out.items}))post.push({p:10,key:'take-'+row.id,label:row.label+' · Sonuç kaydı gerekli.'});
  const canFinal=shoot&&!post.length, done=canFinal&&signed(d.out.release,outData(d));
  return {rules:C.version,code:done?'DELIVERABLE':shoot?'READY_TO_SHOOT':canSign?'AWAITING_RELEASE':okClient?'IN_REVIEW':'BLOCKED',okClient,canSign,shoot,canFinal,done,missing,problems,post,active:ri.map(r=>r.id),excluded:C.rules.filter(r=>d.c.flags[r.when]===false).map(r=>r.id),unresolved:C.rules.filter(r=>r.when!=='*'&&typeof d.c.flags[r.when]!=='boolean').map(r=>r.id)}
 }
 function decide(d,kind){
  const z=evaluate(d),sig=data=>({snapshot:copy(data),at:new Date().toISOString()});
  if(kind==='client'&&!z.missing.length){d.confirm=sig(d.c);d.t.release=null;d.out.release=null}
  else if(kind==='shoot'&&z.canSign){d.t.release=sig(shotData(d));d.out.release=null}
  else if(kind==='delivery'&&z.canFinal)d.out.release=sig(outData(d));
  else throw Error('Zorunlu bilgiler veya kontroller tamamlanmadı.');
  return evaluate(d)
 }
 function parse(text){
  const rows=[];
  const rx=/^(?:#{1,5}\s*)?(?:(?:\d+(?:[A-Za-z])?|S\d+)\s*[-.–:)]?\s*)?(?:(?:İÇ|IÇ|IC|DIŞ|DIS|İÇ\/DIŞ|DIŞ\/İÇ|INT\.?\/EXT|EXT\.?\/INT|INT|EXT|I\/E)(?:[.\s:–-])|(?:SAHNE|SCENE)\s*[\d.:#-]|\.[^\s.])/iu;
  for(const raw of text.split(/\r?\n/)){
   let s=raw.trim().normalize('NFC');if((!rx.test(s)&&!rx.test(s.toLocaleUpperCase('tr-TR')))||s.length>210)continue;
   rows.push({id:'S'+String(rows.length+1).padStart(3,'0'),name:s});
  }
  return rows
 }
 function receive(current,incoming){
  validateFormat(current);validateFormat(incoming);
  const a=copy(incoming);
  const match=valid(a.c.v.title,1)&&['title','revision','source'].every(k=>trim(a.c.v[k])&&a.c.v[k]===current.c.v[k]);
  const holdsWork=current.t.plans.length||Object.keys(current.t.checks).length||current.t.blocks||current.t.reviewer||current.t.reason;
  const sameRequest=JSON.stringify(current.c.queries.map(q=>q.question))===JSON.stringify(a.c.queries.map(q=>q.question));
  if(!match||!sameRequest||!holdsWork||!same(a.t,empty().t)||!same(a.out,empty().out))return null;
  a.t=copy(current.t);a.out=copy(current.out);
  a.t.release=null;a.out.release=null;
  a.out.items={};for(const part of [a.t,a.out])for(const rec of Object.values(part.checks))rec.ok=false;
  return a
 }
 return {items,receive,empty,enabled,fields,rules,entityList,cols,check,evaluate,clientIssues,planIssues,clientCopy,validateFormat,decide,parse,valid}
}
if(typeof module!=='undefined')module.exports=KuralMotoru;

