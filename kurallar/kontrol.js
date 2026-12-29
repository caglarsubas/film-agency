'use strict';
const fs=require('node:fs'),path=require('node:path'),C=require('./kabul.json'),K=require('./kurallar.js')(C);
const [task,file]=process.argv.slice(2);
const read=p=>fs.readFileSync(p==='-'?0:p,'utf8').replace(/^\uFEFF/,'');
const print=v=>process.stdout.write(JSON.stringify(v,null,2)+'\n');
try{
 if(task==='sablon')print(K.empty());
 else if(task==='senaryo'){
  const a=K.empty(),s=read(file);
  a.c.scenes=K.parse(s);a.c.sourceFile=file==='-'?'':path.basename(file);
  if(a.c.sourceFile)a.c.v.source=a.c.sourceFile;
  print(a)
 }
 else if(['cekim','teslim','sorular','rapor','basvuru'].includes(task)){
  if(!file&&task!=='sorular')throw Error('Kayıt dosyası gerekli.');
  const d=file?K.validateFormat(JSON.parse(read(file))):K.empty(),r=K.evaluate(d);
  if(task==='sorular'){
   const reg=K.entityList(d).map(k=>({key:k,label:C.entities[k].label,hint:C.entities[k].hint,cols:K.cols(d,k)}));
   const open=k=>r.missing.some(z=>z.key===k);
   const scope=Object.entries(C.flags).map(([key,label])=>({key,label,answer:d.c.flags[key]??null,reason:d.c.reasons[key]||'',needsDecision:open('f-'+key)||open('why-'+key)}));
   const questions=K.fields(d).map(f=>({...f,missing:open(f.id),criteria:K.rules(d).filter(o=>o.field===f.id).map(o=>({id:o.id,question:o.question,expected:o.proof}))}));
   print({version:C.version,scope,questions,records:reg,queries:d.c.queries,clientMissing:r.missing,unresolvedRules:r.unresolved,excludedRules:r.excluded,clientConfirmed:r.okClient})
  }else if(task==='basvuru')print(K.clientCopy(d));
  else{
   const locallyReady=task==='cekim'?r.shoot:task==='teslim'?r.done:null;
   const allowed=locallyReady===null?null:false;
   print({action:task,allowed,project:d.c.v.title??'',revision:d.c.v.revision??'',locallyReady,localCheck:r,code:locallyReady===null?'REPORT':locallyReady?'LIVE_PREFLIGHT_REQUIRED':'BLOCKED'});
   if(allowed===false)process.exitCode=2;
  }
 }else throw Error('Komutlar sablon, senaryo, sorular, basvuru, cekim, teslim ve rapor.');
}catch(e){print({allowed:false,code:'INVALID',error:e.message});process.exitCode=1}

