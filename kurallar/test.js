'use strict';
// Bu dosya yalnızca bellekte oluşturulan sentetik test verisiyle çalışır.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawnSync}=require('node:child_process');
const C=require('./kabul.json'),K=require('./kurallar.js')(C);
let n=0;
const eq=(v,w,label)=>{assert.deepEqual(v,w,label);n++};
const open=(d,p)=>K.evaluate(d).missing.some(m=>m.key===p);
function fixture(all=true){
 const d=K.empty();
 for(const f of Object.keys(C.flags)){d.c.flags[f]=all;if(!all)d.c.reasons[f]='Kapsam kaydı '+f}
 for(const f of K.fields(d))d.c.v[f.id]='Denetim girdisi '+f.id;
 for(const k of K.entityList(d)){
  const row=Object.fromEntries(K.cols(d,k).map(([x])=>[x,'Denetim girdisi '+x]));row.id=k;d.c[k].push(row)
 }
 Object.assign(d.c.scenes[0],{place:'places',...(all?{people:'cast',things:'props'}:{})});
 eq(K.clientIssues(d),[]);eq(K.decide(d,'client').code,'IN_REVIEW');
 const p=Object.fromEntries(K.cols(d,'plans').map(([x])=>[x,'Denetim alanı '+x]));
 Object.assign(p,{id:'p1',scene:'scenes',previous:'başlangıç'});
 d.t.plans=[p,{...p,id:'p2',previous:'p1'}];
 d.t.reviewer='Denetim kaydı';d.t.reason='Kapsam doğrulama kaydı';
 for(const o of K.rules(d))d.t.checks[o.id]={answer:'Karar denetimi '+o.id,ref:'Kaynak '+o.id,ok:true};
 eq(K.evaluate(d).code,'AWAITING_RELEASE');
 eq(K.decide(d,'shoot').code,'READY_TO_SHOOT');
 d.out.ref='Dosya sürüm kaydı';d.out.who='Yetki kaydı';
 for(const o of K.rules(d))d.out.checks[o.id]={answer:'Sonuç kontrolü '+o.id,ref:'Kaynak '+o.id,ok:true};
 for(const o of K.items(d))d.out.items[o.id]={answer:'İnceleme '+o.id,ref:'Kayıt '+o.id,ok:true};
 eq(K.decide(d,'delivery').code,'DELIVERABLE');return d
}
function run(){
 const blank=K.empty(),r=K.evaluate(blank);
 eq(r.shoot,false);eq(r.code,'BLOCKED');eq(r.unresolved.length,31);eq(r.excluded.length,0);
 eq(C.rules.length,85);for(const r of C.rules)eq(r.verify.length>30,true);eq(C.chapters.length,16);eq(C.fields.length,34);eq(Object.keys(C.flags).length,17);
 eq(K.parse('İÇ.\\n'.replace('\\n','\n')+'DIŞ.\niç.\ndış.\nINT.\nEXT.\nSAHNE 5\nSCENE 9\nİlgisiz').length,8);
 for(const kind of ['client','shoot','delivery'])assert.throws(()=>K.decide(blank,kind));
 const full=fixture(),partial=fixture(false),q=K.evaluate(partial);
 eq(q.active.length,54);eq(q.excluded.length,31);eq(q.unresolved.length,0);
 eq(K.evaluate(full).active.length,85);
 for(const o of C.rules){
  const t=structuredClone(full);
  delete t.t.checks[o.id].ref;
  let w=K.evaluate(t);eq(w.canSign,false,o.id);eq(w.problems.some(m=>m.code===o.id),true,o.id);eq(w.shoot,false,o.id);
  const p=structuredClone(full);p.out.checks[o.id].ok=false;
  w=K.evaluate(p);eq(w.shoot,true,o.id);eq(w.canFinal,false,o.id);eq(w.done,false,o.id);eq(w.post.some(m=>m.code===o.id),true,o.id)
 }
 for(const f of C.fields){const d=structuredClone(full);delete d.c.v[f.id];eq(open(d,f.id),true,f.id)}
 for(const f of Object.keys(C.flags)){const d=structuredClone(partial);delete d.c.reasons[f];eq(open(d,'why-'+f),true,f)}
 const test=(change,condition)=>{const d=structuredClone(full);change(d);eq(condition(K.evaluate(d)),true)};
 test(d=>d.t.plans[0].previous='p2',r=>!r.canSign&&r.problems.some(p=>p.label.includes('dönüyor')));
 test(d=>d.t.plans[1].previous='p3',r=>!r.canSign&&r.problems.some(p=>p.label.includes('bulunamadı')));
 test(d=>d.c.scenes[0].place='bilinmiyor',r=>!r.okClient&&r.missing.some(m=>m.label.includes('Eşleşmeyen')));
 test(d=>d.c.scenes.push({...d.c.scenes[0]}),r=>!r.okClient&&r.missing.some(m=>m.label.includes('benzersiz')));
 test(d=>d.c.v.revision+='2',r=>!r.shoot&&!r.okClient&&!r.done);
 test(d=>d.t.plans=[],r=>!r.shoot&&!r.canSign&&r.problems.some(p=>p.label.includes('Plansız')));
 test(d=>d.t.plans[0].camera+='A',r=>!r.shoot&&!r.done);
 test(d=>d.t.blocks='Sorun',r=>!r.shoot&&!r.canSign);
 test(d=>delete d.t.blocks,r=>!r.shoot&&!r.canSign);
 test(d=>d.c.flags.audio=false,r=>!r.okClient&&r.missing.some(m=>m.label.includes('gerekli')));
 test(d=>d.c.queries.push({question:'Güncel karar nedir?',answer:''}),r=>!r.okClient&&r.missing.some(m=>m.key==='query0'));
 test(d=>d.out.issue='Sorun',r=>r.shoot&&!r.canFinal);
 test(d=>d.out.ref+='2',r=>r.shoot&&!r.done);
 test(d=>delete d.out.items['plans-0'],r=>r.shoot&&!r.canFinal);
 test(d=>delete d.out.items['outputs-0'],r=>r.shoot&&!r.canFinal);
 test(d=>d.confirm=null,r=>!r.shoot&&!r.done);
 const incoming=K.clientCopy(full);eq(incoming.t,blank.t);eq(incoming.out,blank.out);eq(K.evaluate(incoming).okClient,true);eq(K.evaluate(incoming).shoot,false);
 const merged=K.receive(full,incoming);eq(merged.t.plans,full.t.plans);eq(merged.t.checks['1.1'].ok,false);eq(merged.t.release,null);
 const diff=structuredClone(incoming);diff.c.v.revision+='a';eq(K.receive(full,diff),null);
 const invalid=structuredClone(full);invalid.rules='old';assert.throws(()=>K.evaluate(invalid));
 for(const [cmd,d,code] of [['cekim',blank,2],['teslim',blank,2],['cekim',full,2],['teslim',full,2],['cekim',invalid,1],['cekim',incoming,2],['sorular',full,0],['basvuru',full,0]]){
  const cp=spawnSync(process.execPath,[path.join(__dirname,'kontrol.js'),cmd,'-'],{input:JSON.stringify(d),encoding:'utf8'});
  eq(cp.status,code,cmd);const out=JSON.parse(cp.stdout);if(cmd==='cekim'||cmd==='teslim')eq(out.allowed,false);if(d===full&&['cekim','teslim'].includes(cmd))eq(out.code,'LIVE_PREFLIGHT_REQUIRED')
 }
 for(const file of ['index.html','Basvuru_Formu.html']){
  const src=fs.readFileSync(path.join(__dirname,file),'utf8');
  eq(JSON.parse(src.match(/id="data">(.+)<\/script>/)[1]),C);
  eq(src.includes(fs.readFileSync(path.join(__dirname,'kurallar.js'),'utf8')),true);
  for(const [m,s] of src.matchAll(/<script>([\s\S]*?)<\/script>/g))new Function(s)
 }
 console.log(n+' doğrulama geçti · '+C.rules.length+' kural · 2 arayüz · CLI')
}
if(require.main===module)run();
module.exports=fixture;

