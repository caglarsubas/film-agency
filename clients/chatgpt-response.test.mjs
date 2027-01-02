import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { randomUUID } from 'node:crypto'
import { context } from './chatgpt-fixture.mjs'

let liveCalls=0
const original=globalThis.fetch
globalThis.fetch=async()=>{ liveCalls++; throw Error('Unexpected request') }
after(()=>{ globalThis.fetch=original; assert.equal(liveCalls,0) })
const {requestCorrection,offlineResponse}=await import('./chatgpt-response.mjs')

const options={accessToken:randomUUID(),model:'test-model',focus:'framing',context}
const headers={'Content-Type':'text/event-stream; charset=utf-8'}
const frame=(type,fields={})=>'event: '+type+'\ndata: '+JSON.stringify({type,...fields})+'\n\n'
const message={type:'message',role:'assistant',status:'completed',content:[{type:'output_text',text:'right_hand'}]}
const complete=(changes={})=>frame('response.completed',{response:{
  id:'resp_fixture',status:'completed',store:false,output:[message],...changes,
}})
const stream=text=>new Response(text,{headers})
async function blocked(factory,code) {
  let calls=0
  await assert.rejects(requestCorrection(options,async()=>{calls++;return await factory()}),err=>{
    assert.equal(err.code,code)
    assert.equal(err.message,code)
    assert.ok(!err.stack.includes(options.accessToken))
    return true
  })
  assert.equal(calls,1)
}

test('subscription transport sends one minimal stateless request for each synthetic review focus', async()=>{
  for (const [focus,indices] of [['framing',[3]],['continuity',[0,1]],['motion',[1,2]]]) {
    const requests=[]
    const code=await requestCorrection({...options,focus},async(url,init)=>{
      requests.push(new Request(url,init))
      return offlineResponse('show_shoes')
    })
    assert.equal(code,'show_shoes')
    assert.equal(requests.length,1)
    const [req]=requests
    assert.equal(req.method,'POST')
    assert.equal(req.url,'https://api.openai.com/v1/responses')
    assert.equal(req.redirect,'error')
    assert.equal(req.credentials,'omit')
    assert.equal(req.cache,'no-store')
    assert.equal(req.headers.get('Authorization'),'Bearer '+options.accessToken)
    const body=await req.json()
    assert.deepEqual(Object.keys(body).sort(),['input','instructions','model','store','stream'])
    assert.equal(body.model,options.model)
    assert.equal(body.store,false)
    assert.equal(body.stream,true)
    assert.equal(body.input.length,1)
    assert.equal(body.input[0].role,'user')
    assert.deepEqual(JSON.parse(body.input[0].content),{focus,brief:context.brief,
      rules:indices.map(i=>context.rules[i].title),prior_findings:['missing_gaze_and_exit']})
    for (const value of [options.accessToken,context.context_id,context.work,context.shot,'request_id','approval']) {
      assert.ok(!JSON.stringify(body).includes(value))
    }
  }
})

test('all correction codes survive the simulated subscription transport for earlier v2',async()=>{
  const earlier={...context,revision:'v2',active_count:68,previous_reviews:[context.previous_reviews[1]]}
  for (const code of ['lock_wide','show_shoes','right_hand','ferry_direction','hold_line']) {
    assert.equal(await requestCorrection({...options,context:earlier},async()=>offlineResponse(code)),code)
  }
  assert.throws(()=>offlineResponse('approve'))
})

test('unsafe contexts, keys and options are blocked before transport',async()=>{
  const mutations=[{project:'other'},{shot:'other'},{work:'other'},{revision:'v4'},{brief:context.brief+' '},
    {synthetic:false},{private:'text'},{rules:[{id:'1.1',title:'private'}]},{previous_reviews:[{finding:'other'}]},
    {paid_fallback:true},{allowed:true},{proposals_enabled:true}]
  for (const changes of [
    ...mutations.map(m=>({context:{...context,...m}})),
    {model:'gpt/invalid'},{focus:'__proto__'},{focus:'other'},{accessToken:''},
    {accessToken:'sk-'+randomUUID()},{accessToken:randomUUID()+'\r\nX-Key: value'},
  ]) {
    await assert.rejects(requestCorrection({...options,...changes}),{code:'invalid_input'})
  }
})

test('fragmented UTF-8 and CRLF stream is checked through the complete terminal event',async()=>{
  const data=': pulse 🔹\n\n'+frame('response.created',{response:{id:'resp_fixture'}})+
    frame('response.output_text.delta',{delta:'right_',sequence_number:1})+
    frame('response.output_text.delta',{delta:'hand',sequence_number:2})+
    frame('response.output_text.done',{text:'right_hand',sequence_number:3})+
    frame('response.content_part.done',{part:message.content[0]})+
    frame('response.output_item.done',{item:message})+
    complete({model:options.model,output:[{type:'reasoning',summary:[]},message]})+'data: [DONE]\n\n'
  const bytes=new TextEncoder().encode(data.replaceAll('\n','\r\n'))
  const body=new ReadableStream({start(c){
    for (const byte of bytes) c.enqueue(Uint8Array.of(byte))
    c.close()
  }})
  assert.equal(await requestCorrection(options,async()=>stream(body)),'right_hand')
})

test('bounded event IDs and retry hints do not cause reconnects or replace a terminal event',async()=>{
  const metadata='id: event-1\nretry: 1000\n'
  assert.equal(await requestCorrection(options,async()=>stream(metadata+complete())),'right_hand')
  for (const invalid of [metadata+'\n','retry: -1\n'+complete(),'id: '+'a'.repeat(129)+'\n'+complete()]) {
    await blocked(()=>stream(invalid),'invalid_response')
  }
})

test('no partial, malformed, mismatched or interrupted stream can produce a pending review',async()=>{
  const prefix=frame('response.output_text.delta',{delta:'show_shoes'})
  for (const raw of [
    '',prefix,prefix+complete(),complete().trimEnd(),complete()+complete(),complete()+'data: trailing',
    complete()+frame('error'),complete()+'data: [DONE]\n\ndata: [DONE]\n\n',
    complete({model:'other'}),complete({status:'incomplete'}),complete({store:true}),complete({error:{message:options.accessToken}}),
    complete({incomplete_details:{reason:'other'}}),complete({output:[]}),complete({output:[message,message]}),
    complete({output:[{...message,role:'user'}]}),complete({output:[{...message,status:'in_progress'}]}),
    complete({output:[message,{type:'function_call'}]}),complete({output:[{...message,content:[...message.content,...message.content]}]}),
    complete({output:[{...message,content:[{type:'refusal',refusal:'right_hand'}]}]}),
    complete().replace('right_hand','right_hand '),complete().replace('right_hand','approve'),
    complete().replace('event: response.completed','event: response.failed'),
    'data: {invalid\n\n'+complete(),new Uint8Array([255]),'x'.repeat(1024*1024+1),
    frame('response.created',{response:{id:'another'}})+complete(),
    frame('response.output_item.added',{item:{type:'function_call'}})+complete(),
    frame('response.output_text.done',{text:'show_shoes'})+complete(),
    frame('response.content_part.done',{part:{type:'output_text',text:'show_shoes'}})+complete(),
    frame('response.output_item.done',{item:{...message,role:'user'}})+complete(),
    frame('response.output_item.done',{item:message})+frame('response.output_item.done',{item:message})+complete(),
    frame('response.in_progress',{sequence_number:2})+frame('response.in_progress',{sequence_number:1})+complete(),
    new ReadableStream({start(c){ c.enqueue(new TextEncoder().encode(complete()));c.error(Error(options.accessToken)) }}),
  ]) {
    await blocked(()=>stream(raw),'invalid_response')
  }
})

test('late plan errors, transport refusal and quota failures are terminal and redacted',async()=>{
  const prefix=frame('response.output_text.delta',{delta:'lock_wide'})
  for (const [code,expected] of [['subscription_sharing_usage_limit_exceeded','quota_exceeded'],
    ['subscription_sharing_usage_unavailable','usage_unavailable'],['other','inference_blocked']]) {
    await blocked(()=>stream(prefix+frame('response.failed',{response:{error:{code,message:options.accessToken}}})),expected)
  }
  for (const type of ['response.incomplete','error']) {
    await blocked(()=>stream(prefix+frame(type)),'inference_blocked')
  }
  for (const [status,expected] of [[401,'invalid_response'],[403,'invalid_response'],[429,'quota_exceeded'],[503,'usage_unavailable']]) {
    await blocked(()=>new Response(options.accessToken,{status}),expected)
  }
  await blocked(()=>new Response(complete()),'invalid_response')
  await blocked(()=>Response.redirect('https://elsewhere.invalid/',307),'invalid_response')
  await blocked(()=>{throw Error(options.accessToken)},'invalid_response')
})

test('local diagnostics isolate HTTP 200 failures without storing model text or raw events',async()=>{
  const privateText=randomUUID()
  const starts=frame('response.created',{response:{id:'resp_fixture'}})
  const cases=[
    [()=>new Response(privateText),'http_headers',0,false],
    [()=>stream(starts),'missing_completion',1,false],
    [()=>stream(frame(privateText)),'unexpected_event',1,false],
    [()=>stream(complete({model:privateText})),'model_identity',1,false],
    [()=>stream(complete({output:[]})),'message_shape',1,true],
    [()=>stream(complete().replace('right_hand',privateText)),'correction_code',1,true],
    [()=>stream(frame('response.failed',{response:{error:{message:privateText}}})),'provider_error',1,false],
    [()=>stream(starts+frame('response.output_text.delta',{delta:'lock_wide'})+complete()),'inconsistent_output',3,true],
    [()=>stream(complete()+frame('error',{message:privateText})),'event_order',1,true],
  ]
  for (const [response,checkpoint,events,completed_event] of cases) {
    const log=[]
    await assert.rejects(requestCorrection(options,async()=>response(),entry=>log.push(entry)))
    assert.deepEqual(log,[{stage:'validation',checkpoint,events,completed_event}])
  }
  const log=[]
  const code=await requestCorrection(options,async()=>stream(complete()),entry=>log.push(entry))
  assert.equal(code,'right_hand')
  assert.deepEqual(log,[{stage:'validation',checkpoint:'accepted',events:1,completed_event:true}])
})
