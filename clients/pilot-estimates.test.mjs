import assert from 'node:assert/strict'
import {test} from 'node:test'
import {canonicalDraft} from './studio.mjs'
import {readPilotEstimates} from './pilot-estimates.mjs'

const draft = canonicalDraft('Synthetic shot')
const [h,b] = draft.variants
const stamp = ms => new Date(ms).toISOString().replace(/\.\d{3}Z$/, '+00:00')
const scope = {pilot_id:draft.pilot_id, checked_at:stamp(Date.now()), access_sha256:'a'.repeat(64)}
const hf = {quote_ref:'private',cost:{credits:0,credits_exact:0}}
const reply = {structuredContent:hf}
const price = {model:'happywan', billing:'per_second', tier:'480p', seconds:5, count:1, unitUsd:0.02,estimatedUsd:0.1}
const body = data => ({content:[{type:'text',text:JSON.stringify(data)}]})

test('only free estimates, no prompt to public pricing and no quote handle in the result', async ()=>{
  const calls = []
  const read = data => async req=>{calls.push(req);return data}
  const output = await readPilotEstimates(scope,draft,read(reply),read(body({...price,note:'private'})))
  assert.deepEqual(calls,[{name:'estimate_video_cost',arguments:h.request.payload},
    {name:'estimate_cost',arguments:{model:'happywan',resolution:'480p',duration:5,count:1,reference_count:0}}])
  assert.deepEqual(output,{...scope,higgsfield:{model:h.model_id,request_sha256:h.request_sha256,
    quote_ref_present:true,error:false,changes:[],cost:hf.cost},brioi:{...price,unitUsd:'0.02',
    estimatedUsd:'0.1',reference_count:0,request_sha256:b.request_sha256}})
})

test('different draft, media, stale scope and untrusted extra input cannot initiate a call', async ()=>{
  let calls=0
  const read = ()=>{calls++}
  const edited=structuredClone(draft)
  edited.variants[0].request.payload.params.medias=['private']
  for (const [s,d] of [[scope,canonicalDraft('Other')],[scope,edited],[{...scope,extra:true},draft],
    [{...scope,checked_at:stamp(Date.now()-900000)},draft],[{...scope,checked_at:stamp(Date.now()+100000)},draft]]) {
    await assert.rejects(readPilotEstimates(s,d,read,read),/Unverified pilot estimate/)
  }
  assert.equal(calls,0)
})

test('charged, adjusted or ambiguous quotes never qualify and private exceptions do not escape', async ()=>{
  for (const q of [{...hf,quote_ref:''},{...hf,cost:{credits:0,credits_exact:0.01}},{...hf,adjustments:['x']},
    {...hf,results:[]},{...hf,error:'private'}]) {
    await assert.rejects(readPilotEstimates(scope,draft,()=>({structuredContent:q}),()=>body(price)),/Unverified/)
  }
  for (const p of [{...price,seconds:6},{...price,tier:'720p'},{...price,unitUsd:'private'},{...price,count:2}]) {
    await assert.rejects(readPilotEstimates(scope,draft,()=>reply,()=>body(p)),/Unverified/)
  }
  await assert.rejects(readPilotEstimates(scope,draft,()=>reply,()=>{throw new Error('private')}),/Unverified/)
})
