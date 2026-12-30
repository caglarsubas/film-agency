import assert from 'node:assert/strict'
import {test} from 'node:test'
import {createPilotReader} from './pilot-reads.mjs'

const work = 'demo-D01-S04'
const status = {tool:'film_agency_status', arguments:{work}}
const inbox = {tool:'film_agency_inbox', arguments:{view:'works',work}}
const model = {tool:'models_get', arguments:{model_id:'seedance_2_5'}}
const balance = {tool:'balance',arguments:{}}
const failure = {isError:true}
const privateFields = {notes:'private',extra:{secret:true}}
const plan = {scene:'S04',plan:'PILOT480'}
const card = {id:'seedance_2_5', supports_unlim:true, output_type:'video', aspect_ratios:['16:9'],
  parameters:[{name:'mode',default:'t2v',options:['t2v']},{name:'duration',min:4,max:30},
    {name:'resolution',options:['480p']}]}
const line = 'Unlimited generations: available for seedance_2_5 (480p, up to 30s)'
const result = structuredContent => ({structuredContent,content:[{type:'text',text:'private'}]})

test('panel projects the scoped pair and a fresh status without private nested fields', async ()=>{
  const fields = {work,attempt:2,edition:'edition',revision:'v2'}
  const counts = {total:85,active:68,excluded:17}
  const row = {...fields,active_release:'release',plans:1,scenes:['S04']}
  const state = {...fields,...counts,project:'film-agency',status:'AVAILABLE_FOR_CHECK',epoch:'epoch'}
  const calls = []
  const read = createPilotReader('panel',async request=>{
    calls.push(request)
    return request.name === inbox.tool
      ? result({works:[{...row,...privateFields,counts:{...counts,...privateFields}}],next_works:null,...privateFields})
      : result({...state,plans:[{...plan,...privateFields}],...privateFields})
  })
  assert.deepEqual(await read(status),{...state,plans:[plan]})
  assert.deepEqual(await read(inbox),{works:[{...row,counts}],next_works:null})
  assert.deepEqual(await read(status),{...state,plans:[plan]})
  assert.deepEqual(await read(status),failure)
  assert.deepEqual(calls,[status,inbox,status].map(({tool,arguments:args})=>({name:tool,arguments:args})))
})

test('Higgsfield forwards only pilot settings and the unique account coverage line', async ()=>{
  const trial = {unlim_available:true,unlim_remaining:null,unlim_expires_at:null}
  const read = createPilotReader('higgsfield',async ({name})=>name === 'models_get'
    ? result({...card,...privateFields,parameters:[...card.parameters.map(p=>({...p,...privateFields})),{name:'prompt'}]})
    : {...result({free_trial:{...trial,...privateFields},credits:42}),content:[{type:'text',text:'private\r\n'+line+'\r\nprivate'}]})
  assert.deepEqual(await read(model),card)
  assert.deepEqual(await read(balance),{...trial,unlimited_line:line})
  assert.deepEqual(await read(balance),failure)
})

test('unknown client, operation, scope, options or ordering cannot initiate a read', async ()=>{
  let calls = 0
  const call = async ()=>{calls++}
  assert.throws(()=>createPilotReader('other',call))
  for (const message of [null, [], {}, inbox, model, {...status,more:true},
    {...status,arguments:{work:'other'}}, {...status,arguments:{work,view:'all'}},
    {tool:'film_agency_preflight',arguments:{work}}]) {
    const read = createPilotReader('panel',call)
    assert.deepEqual(await read(message),failure)
    assert.deepEqual(await read(status),failure)
  }
  for (const message of [balance,{...model,arguments:{model_id:'other'}},{tool:'generate_video',arguments:{}}]) {
    assert.deepEqual(await createPilotReader('higgsfield',call)(message),failure)
  }
  assert.equal(calls,0)
})

test('failed calls, unrelated records and ambiguous coverage never echo raw values', async ()=>{
  for (const reply of [result({work:'other'}), result({work,reason:privateFields}),
    result({work,error:'private'}),{...result({work}),isError:true},undefined]) {
    const read = createPilotReader('panel',async ()=>{
      if (!reply) throw new Error('private')
      return reply
    })
    assert.deepEqual(await read(status),failure)
  }
  for (const text of ['private',line+'\n'+line]) {
    const read = createPilotReader('higgsfield',async ({name})=>name === 'models_get' ? result(card)
      : {...result({free_trial:{unlim_available:true}}),content:[{type:'text',text}]})
    await read(model)
    assert.deepEqual(await read(balance),failure)
  }
})

test('parallel requests never issue overlapping reads', async ()=>{
  let calls = 0
  const read = createPilotReader('panel',async ()=>{calls++;return result({work,reason:'NO_RELEASE'})})
  const [first,second] = await Promise.all([read(status),read(inbox)])
  assert.deepEqual(first,{work,reason:'NO_RELEASE'})
  assert.deepEqual(second,failure)
  assert.equal(calls,1)
})
