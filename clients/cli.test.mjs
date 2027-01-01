import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {canonicalDraft} from './studio.mjs'
import {createServer} from 'node:http'
import {test} from 'node:test'
import {fileURLToPath} from 'node:url'

const command = fileURLToPath(new URL('pictal.mjs', import.meta.url))
async function run(args, port, input='') {
  const child=spawn(process.execPath,[command,...args],{env:{PICTAL_PORT:String(port)}})
  let out='', err=''
  child.stdout.on('data', b=>{out+=b})
  child.stderr.on('data', b=>{err+=b})
  const closed=new Promise((resolve,reject)=>child.once('error',reject).once('close',resolve))
  child.stdin.end(input)
  const status=await closed
  return {status,out,err}
}

test('invalid options and unrequested writes fail before any connection', async ()=>{
  for (const args of [['save-brief'],['add-finding'],['record-repair'],
    ['record-repair','--allow-local-writes','--project','demo'],['repair-plans','--allow-local-writes'],['shot-checks','--work','x'],
    ['shot-checks','--project','p','--project','p2'],['shot-checks','--clip','../x'],
    ['takes','--project','p','--work','w','--limit','101'],['rules','--id','secret'],
    ['routes','--view','live'],['routes','--view','pilot','--view','pilot'],['rules','--view','pilot'],
    ['routes','--view','draft','--view','pilot'],['routes','--view','draft','--provider','brioi'],
    ['routes','--view','access','--provider','brioi'],['routes','--view','access','--allow-local-writes'],
    ['routes','--view','access','--view','pilot'],['routes','--view','access','--refresh'],
    ['routes','--view','preparation','--allow-local-writes'],['routes','--view','preparation','--refresh'],
    ['collected','--allow-local-writes'],['collected','--refresh'],['collected','--provider','loopling'],
    ['pilot-videos','--provider','brioi'],['pilot-videos','--view','draft'],
    ['pilot-videos','--allow-local-writes'],['pilot-videos','--table'],
    ['productions','--allow-local-writes'],['save-brief','--allow-local-writes']]) {
    const result=await run(args,1,'private data')
    assert.equal(result.status,2)
    assert.equal(result.out,'')
    assert.deepEqual(JSON.parse(result.err),{allowed:false,error:'INVALID_INPUT'})
  }
  assert.equal((await run(['routes'],'127.0.0.1:8777')).status,2)
})

test('access reads only the local report and refuses unexpected fields or permissions', async t=>{
  const args=['routes','--view','access']
  const row={provider:'higgsfield',model:'Seedance 2.5',access:'verified',catalog:'listed',
    price_usd:null,price_scope:'unknown',reason:'unlimited_covered',allowed:false}
  const publicRate={...row,provider:'brioi',model:'HappyWan',price_usd:'0.0789',
    price_scope:'public',reason:'public_price'}
  const account={...publicRate,provider:'loopling',model:'Kling 4.5',access:'authenticated',reason:'account_only'}
  const pilot=canonicalDraft('Offline example.')
  const report={version:1,view:'access',pilot_id:pilot.pilot_id,state:'fresh',
    checked_at:new Date().toISOString().slice(0,19)+'+00:00',network:false,allowed:false,
    max_live_spend_usd:'0',items:[row,publicRate,account]}
  const altered=fields=>({...report,items:[row,{...publicRate,...fields},account]})
  const rate={price_scope:'account_rate',reason:'account_rate'}
  const withRates={...report,items:[row,{...publicRate,...rate},{...account,...rate}]}
  const blocked={...withRates,cap_blocked:['brioi','loopling']}
  const replies=[report,withRates,blocked,{...withRates,pilot_id:'b'.repeat(64)},
    {...report,cap_blocked:['brioi']},...[
      ['loopling','brioi'],['loopling','loopling'],['higgsfield'],[],null,'private',{}
    ].map(cap_blocked=>({...withRates,cap_blocked})),altered({price_scope:'account_rate'}),altered({reason:'account_rate'}),
    altered({...rate,price_usd:null}),altered({...rate,access:'unverified'}),altered({...rate,catalog:'unknown'}),
    altered({...rate,allowed:true}),altered({...rate,access:'authenticated'}),altered({...rate,quote:'private'}),
    {...report,items:[row,publicRate,{...account,...rate,access:'verified'}]},
    {...report,items:[row,publicRate,{...account,...rate,access:'denied'}]},
    {...report,items:[{...row,...rate,price_usd:'0.01'},publicRate,account]},
    {...report,allowed:true},{...report,network:true},{...report,max_live_spend_usd:'1'},
    {...report,pilot_id:'invalid'},{...report,checked_at:null},{...report,extra:'private note'},
    {...report,items:[account,publicRate,row]},altered({model:'HappyWan Prime'}),altered({allowed:true}),
    altered({reason:'private note'}),altered({price_usd:'-1'}),altered({price_scope:'account'}),
    altered({price_usd:null}),altered({reason:'unauthorized'}),altered({access:'authenticated'}),
    altered({prompt:'private note'})]
  const server=createServer((req,res)=>{
    assert.equal(req.method,'GET')
    if(req.url==='/api/routes?view=draft'){
      res.setHeader('Content-Type','application/json')
      return res.end(JSON.stringify(pilot))
    }
    assert.equal(req.url,'/api/routes?view=access')
    assert.ok(req.headers['x-session-id'])
    res.setHeader('Content-Type','application/json')
    res.end(JSON.stringify(replies.shift()))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const port=server.address().port
  for (const valid of [report, withRates, blocked]) {
    const result=await run(args,port)
    assert.equal(result.status,0)
    assert.deepEqual(JSON.parse(result.out),valid)
    assert.equal(result.err,'')
  }
  const count=replies.length
  for(let i=0;i<count;i++) {
    const response=await run(args,port)
    assert.equal(response.status,1,'invalid access report '+i)
    assert.equal(response.out,'')
    assert.deepEqual(JSON.parse(response.err),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.equal(replies.length,0)
})

test('preparation binds the exact draft, keeps fractional cents and rounds each key up independently', async t=>{
  const draft=canonicalDraft('Private synthetic pilot text.')
  const items=draft.variants.map(({provider,model,request_sha256},i)=>({
    provider,model,request_sha256,access:['unlimited','model_list','catalog_key'][i],
    quote:['zero_credit_quote','public_estimate','account_rate'][i],
    price_usd:[null,'90000.000000000001','0.00125'][i],
    required_headroom_usd:[null,'90000.01','0.01'][i],
    limit:['not_applicable','insufficient','unverified'][i],
  }))
  const report={version:1,view:'preparation',pilot_id:draft.pilot_id,state:'fresh',
    work:'demo-D01-S04',plan:'PILOT480',revision:'v2',allowed:false,network:false,submissions:0,
    checked_at:new Date().toISOString().slice(0,19)+'+00:00',max_live_spend_usd:'0',
    review:'awaiting_human_review',release:'unverified',items,total_usd:'90000.001250000001',headroom_usd:'90000.02'}
  let current, planned
  const calls=[]
  const server=createServer((req,res)=>{
    assert.equal(req.method,'GET')
    assert.ok(req.headers['x-session-id'])
    calls.push(req.url)
    res.setHeader('Content-Type','application/json')
    res.end(JSON.stringify(req.url==='/api/routes?view=draft' ? planned : current))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  async function check(data,valid=false,pilot=draft) {
    current=data
    planned=pilot
    const result=await run(['routes','--view','preparation'],server.address().port)
    assert.deepEqual(calls.splice(0),['/api/routes?view=preparation','/api/routes?view=draft'])
    if (valid) {
      assert.equal(result.status,0)
      assert.equal(result.err,'')
      assert.deepEqual(JSON.parse(result.out),data)
    } else {
      assert.equal(result.status,1)
      assert.equal(result.out,'')
      assert.deepEqual(JSON.parse(result.err),{allowed:false,error:'INVALID_RESPONSE'})
    }
  }
  const row=(i,fields)=>({...report,items:items.map((r,j)=>i===j ? {...r,...fields} : r)})
  await check(report,true)
  await check(row(1,{quote:'account_rate'}),true)
  const pending=row(0,{quote:'unverified'})
  await check({...pending,total_usd:null,headroom_usd:null},true)
  await check(report,false,canonicalDraft('Different pilot.'))
  await check(report,false,{...draft,auto_retry:true})
  for (const change of [{pilot_id:'f'.repeat(64)},{revision:'v3'},{work:'other'},{plan:'other'},
      {review:'approved'},{release:'verified'},{allowed:true},{network:true},{submissions:1},{max_live_spend_usd:'1'},
      {items:items.toReversed()},{prompt:draft.prompt},{total_usd:'90000.00125'},{headroom_usd:'90000.01'},
      {total_usd:null,headroom_usd:null},{headroom_usd:'90000.020'},{total_usd:90000.00125}])
    await check({...report,...change})
  for (const invalid of [pending,row(0,{access:'unverified'}),row(0,{price_usd:'0'}),row(0,{limit:'unverified'}),
      row(1,{limit:'sufficient'}),row(1,{access:'catalog_key'}),row(1,{required_headroom_usd:'90000.00'}),
      row(1,{request_sha256:items[2].request_sha256}),row(2,{access:'unverified'}),row(2,{quote:'public_estimate'}),
      row(2,{model:'other'}),row(2,{balance:'private'}),row(2,{required_headroom_usd:'0.010'})])
    await check(invalid)
  for (const price_usd of [0.00125,null,'0','-1','00.00125','1.25e-3','0.0012500000000','0.00125 '])
    await check(row(2,{price_usd}))
})

test('collected validates local provider results, review candidates and the empty report', async t=>{
  const empty={allowed:false,checked_at:0,providers:[],items:[]}
  const providers=['higgsfield','brioi','loopling'].map((provider,i)=>({
    provider,status:['complete','known_only','unavailable'][i],seen:0,archived:1,failed:0
  }))
  const shot={project:'demo',work:'s1',plan:'P01'}
  const linked={id:'result-'+'a'.repeat(24),provider:'higgsfield',model:'Seedance 2.5',created:1780000000,
    status:'linked',reason:'reference',...shot,clip:'test',take:'T01',candidates:[],playable:true}
  const pending={...linked,id:'result-'+'b'.repeat(24),provider:'brioi',model:'HappyWan',created:0,
    status:'review',reason:'missing_shot',plan:null,take:null,candidates:[shot],playable:false}
  const report={allowed:false,checked_at:1780001000,providers,items:[linked,pending]}
  const changed=fields=>({...report,items:[{...linked,...fields},pending]})
  const shared={reason:'shared',plans:['P01','P02'],plan:null,take:null}
  const historical={reason:'historical',plan:null,take:null,work:null,clip:null,window:{edit:'guide-v1',start:5,stop:35,fps:24}}
  const rehearsal={reason:'voice_test',plan:null,take:null,work:null,clip:null,archive_plans:['A02']}
  const archive={...rehearsal,reason:'archive_record',project:null,archive_scope:'scene-v3'}
  const failed={...rehearsal,reason:'rehearsal',match_note:'failed_rehearsal',archive_scope:'Scene-2'}
  const cue={scope:'source',check:'inventory',length:60,fps:12,frames:[0,59],
    inventory:{expected:6,opening:7,closing:6}}
  const reviewed=update=>changed({...failed,continuity:{...cue,...update}})
  const guide={...historical,match_note:'layer',continuity:{scope:'edit',check:'set_change',
    length:60,fps:12,frames:[1,8],guide_frames:[10,38]}}
  const decision={status:'accepted',number:5,recorded_at:123}
  const decided=update=>changed({...guide,continuity:{...guide.continuity,scope:'review',decision:{...decision,...update}}})
  const audited=[decided({}),reviewed({}),changed(guide),changed(failed),changed({...historical,match_note:'derived'}),changed(archive),changed({...rehearsal,archive_scope:'v3'}),changed(rehearsal),changed({...rehearsal,reason:'rehearsal'}),changed(historical),changed(shared), changed({...shared,reason:'alternate',plans:['P01'],plan:'P01'}),
    changed({...shared,reason:'edit_source'}),changed({status:'review',reason:'visual_candidate',plan:null,take:null,candidates:[shot]})]
  const invalid=[decided({status:'approved'}),decided({number:0}),decided({recorded_at:-1}),
    decided({history:'private'}),reviewed({decision}),reviewed({frames:[-1,4]}),reviewed({frames:[3,3]}),reviewed({frames:[0,60]}),
    reviewed({scope:'edit'}),reviewed({note:'hidden'}),reviewed({inventory:{...cue.inventory,path:'hidden'}}),
    reviewed({check:'unknown'}),reviewed({fps:0}),reviewed({inventory:null}),reviewed({guide_frames:[0,3]}),
    changed({continuity:cue}),changed({...guide,continuity:{...guide.continuity,guide_frames:[0,1]}}),
    changed({...failed,reason:'voice_test'}),changed({...failed,archive_scope:undefined}),
    changed({...archive,match_note:'discarded'}),changed({...historical,match_note:'private'}),
    changed({...archive,project:'demo'}),changed({...archive,archive_scope:null}),
    changed({...archive,archive_scope:'../file'}),changed({archive_scope:'wrong'}),
    changed({...rehearsal,archive_plans:[]}),changed({...rehearsal,work:'s1'}),
    changed({...rehearsal,archive_plans:['A02','A02']}),changed({...historical,window:{...historical.window,sha256:'extra'}}),
    changed({...historical,window:{...historical.window,stop:4}}),changed({...historical,plan:'P01'}),
    changed({...shared,plans:['P01']}),changed({...shared,plans:['P01','P01']}),
    changed({...shared,plan:'P01'}),changed({...shared,plans:['P01','bad path']}),
    changed({...shared,reason:'alternate',plans:['P02'],plan:'P01'}),changed({...shared,playable:false}),
    changed({...shared,status:'review',reason:'other_project'}),changed({plans:['P01']}),
    null,{...empty,items:[linked]},{...report,allowed:true},{...report,checked_at:-1},
    {...report,providers:providers.slice(1)},{...report,providers:[providers[0],providers[0],providers[2]]},
    {...report,providers:[{...providers[0],status:'other'},...providers.slice(1)]},
    {...report,providers:[{...providers[0],seen:'1'},...providers.slice(1)]},
    changed({id:pending.id}),changed({provider:'unknown'}),changed({playable:1}),changed({created:-1}),
    changed({id:'opaque-job'}),changed({plan:'../test'}),changed({plan:null}),changed({status:'review'}),
    changed({model:'private.invalid'}),changed({project:'https://example.invalid'}),changed({reason:'unknown'}),
    changed({candidates:[null]}),changed({candidates:[{...shot,plan:'not a code'}]}),changed({prompt:'private'})]
  const replies=[empty,report,...audited,...invalid]
  const server=createServer((req,res)=>{
    assert.equal(req.method,'GET')
    assert.equal(req.url,'/api/collected')
    assert.ok(req.headers['x-session-id'])
    res.setHeader('Content-Type','application/json')
    res.end(JSON.stringify(replies.shift()))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const read=()=>run(['collected'],server.address().port)
  for(const data of [empty,report,...audited]) {
    const result=await read()
    assert.equal(result.status,0)
    assert.deepEqual(JSON.parse(result.out),data)
    assert.equal(result.err,'')
  }
  for(const _ of invalid) {
    const result=await read()
    assert.equal(result.status,1)
    assert.equal(result.out,'')
    assert.deepEqual(JSON.parse(result.err),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.equal(replies.length,0)
})

test('pilot videos returns local slot metadata only for the exact three-provider pilot', async t=>{
  const media={key:'e'.repeat(64),width:854,height:480,fps:23.976,frames:120}
  const a={provider:'higgsfield',model:'Seedance 2.5',take:'T01',state:'ready',media}
  const b={provider:'brioi',model:'HappyWan',take:'T02',state:'empty',media:null}
  const c={provider:'loopling',model:'Kling 4.5',take:'T03',state:'invalid',media:null}
  const report={view:'videos',version:1,pilot_id:'a'.repeat(64),allowed:false,work:'demo-D01-S04',
    plan:'PILOT480',revision:'v2',seconds:5,height:480,aspect:'16:9',submission:'available',items:[a,b,c]}
  const ready={...report,items:report.items.map((r,i)=>({...r,state:'ready',media:{...media,key:String(i).repeat(64)}}))}
  const storageMissing={...report,items:report.items.map(r=>({...r,state:'unavailable',media:null}))}
  const valid=[report,ready,storageMissing,{...storageMissing,submission:'unavailable'}]
  const changed=fields=>({...report,items:[{...a,...fields},b,c]})
  const invalid=[null,{...report,items:[a,b]},{...report,items:[b,a,c]},{...report,allowed:true},
    {...report,submission:'unavailable'},{...report,pilot_id:'bad'},{...report,revision:'v1'},
    {...report,work:'other'},{...report,plan:'other'},{...report,path:'private'},
    {...report,items:[a,{...b,state:'ready',media},c]},changed({state:'empty'}),changed({media:null}),
    changed({state:'unavailable',media:null}),changed({allowed:true}),changed({model:'other'}),
    changed({take:'T02'}),changed({state:'unknown',media:null}),
    ...[{key:'private'},{width:720},{height:720},{fps:'24'},{fps:0},{frames:117},
        {frames:120.1},{url:'private'}].map(fields=>changed({media:{...media,...fields}}))]
  const replies=[...valid,...invalid]
  const server=createServer((req,res)=>{
    assert.equal(req.method,'GET')
    assert.equal(req.url,'/api/pilot/videos')
    assert.ok(req.headers['x-session-id'])
    res.setHeader('Content-Type','application/json')
    res.end(JSON.stringify(replies.shift()))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const read=()=>run(['pilot-videos'],server.address().port)
  for (const expected of valid) {
    const response=await read()
    assert.equal(response.status,0)
    assert.deepEqual(JSON.parse(response.out),expected)
    assert.equal(response.err,'')
  }
  for (let i=0;i<invalid.length;i++) {
    const response=await read()
    assert.equal(response.status,1,'invalid pilot video report '+i)
    assert.equal(response.out,'')
    assert.deepEqual(JSON.parse(response.err),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.equal(replies.length,0)
})

test('pilot videos checks linked results against the local draft and never prints its contents', async t=>{
  const prompt='Örnek çekim · test only'
  const draft=canonicalDraft(prompt)
  const prompt_sha256=createHash('sha256').update(prompt,'utf8').digest('hex')
  const report={view:'videos',version:1,pilot_id:draft.pilot_id,allowed:false,work:'demo-D01-S04',
    plan:'PILOT480',revision:'v2',seconds:5,height:480,aspect:'16:9',submission:'available',
    items:draft.variants.map(({provider,model,take,request_sha256})=>({
      provider,model,take:'T0'+take,state:'ready',
      media:{key:String(take).repeat(64),width:854,height:480,fps:24,frames:120,
             link:{source:'offline_result',prompt_sha256,request_sha256}}
    }))}
  let response, planned
  const calls=[]
  const server=createServer((req,res)=>{
    assert.equal(req.method,'GET')
    assert.ok(req.headers['x-session-id'])
    calls.push(req.url)
    res.setHeader('Content-Type','application/json')
    if(req.url==='/api/pilot/videos') return res.end(JSON.stringify(response))
    assert.equal(req.url,'/api/routes?view=draft')
    res.end(JSON.stringify(planned))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  async function read({edit=()=>{}, valid=false, expectDraft=true}={}) {
    response=structuredClone(report)
    planned=structuredClone(draft)
    edit(response.items[1].media, response, planned)
    calls.length=0
    const result=await run(['pilot-videos'],server.address().port)
    assert.deepEqual(calls,expectDraft ? ['/api/pilot/videos','/api/routes?view=draft'] : ['/api/pilot/videos'])
    if(valid) {
      assert.equal(result.status,0)
      assert.deepEqual(JSON.parse(result.out),response)
      assert.equal(result.err,'')
    } else {
      assert.equal(result.status,1)
      assert.equal(result.out,'')
      assert.deepEqual(JSON.parse(result.err),{allowed:false,error:'INVALID_RESPONSE'})
    }
    assert.ok(!(result.err+result.out).includes(prompt))
  }
  await read({valid:true})
  await read({valid:true,edit:m=>{delete m.link}})
  for(const edit of [
    m=>{m.link=null}, m=>{m.link.source='manual'}, m=>{m.link.account='private'},
    m=>{delete m.link.request_sha256}, m=>{m.link.prompt_sha256='invalid'}
  ]) await read({edit,expectDraft:false})
  for(const edit of [
    m=>{m.link.prompt_sha256='c'.repeat(64)},
    m=>{m.link.request_sha256=draft.variants[2].request_sha256},
    (_, videos)=>{videos.pilot_id='d'.repeat(64)},
    (_, __, d)=>{d.variants[1].request.payload.prompt='other'},
    (_, __, d)=>{d.variants.reverse()},
    (_, __, d)=>{d.allowed=true}
  ]) await read({edit})
})

test('pilot rejects outdated catalogs and permission-bearing responses', async t=>{
  const row={allowed:false,status:'offline_fixture',reference_source:'mock'}
  const report={version:1,view:'pilot',allowed:false,network:false,max_live_spend_usd:'0',
    aligned_references_verified:false,blockers:['pilot_panel_binding_required'],items:Array(5).fill(row)}
  const invalid=[[row],{...report,allowed:true},{...report,network:true},{...report,max_live_spend_usd:'1'},
    {...report,items:[{...row,allowed:true},...report.items.slice(1)]}]
  const server=createServer((req,res)=>{
    assert.equal(req.method,'GET')
    assert.equal(req.url,'/api/routes?view=pilot')
    res.setHeader('Content-Type','application/json')
    res.end(JSON.stringify(invalid.shift()))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const count=invalid.length
  for(let i=0;i<count;i++) {
    const response=await run(['routes','--view','pilot'],server.address().port)
    assert.equal(response.status,1)
    assert.equal(response.out,'')
    assert.deepEqual(JSON.parse(response.err),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.equal(invalid.length,0)
})

test('local JSON and table modes preserve gaps, never follow redirects or echo errors', async t=>{
  let calls=0
  const server=createServer((req,res)=>{
    calls++
    assert.ok(req.headers['x-session-id'])
    assert.equal(req.method,'GET')
    res.setHeader('Content-Type','application/json')
    if(req.url==='/api/routes') {
      res.writeHead(301,{Location:'/unexpected'})
      return res.end('Private error')
    }
    if(req.url==='/api/routes?view=draft') return res.end(JSON.stringify({allowed:false,view:'draft',variants:[]}))
    if(req.url==='/api/v1/productions') return res.end(JSON.stringify({allowed:true,projects:[]}))
    assert.equal(req.url,'/api/v1/shot-checks?project=sample')
    res.end(JSON.stringify({version:1,allowed:false,panel:'unchecked',projects:[{id:'sample',works:[{id:'part',edits:[
      {id:'edit',state:'unavailable',shots:3,unmarked_frames:20,checks:null}]}]}]}))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const port=server.address().port
  const args=['shot-checks','--project','sample']
  const report=await run(args,port)
  assert.equal(report.status,0)
  assert.equal(JSON.parse(report.out).projects[0].works[0].edits[0].checks,null)
  const table=await run([...args,'--table'],port)
  assert.equal(table.status,0)
  assert.match(table.out,/unavailable/)
  for(const args of [['routes'],['routes','--view','draft'],['productions']]){
    const response=await run(args,port)
    assert.equal(response.status,1)
    assert.equal(response.out,'')
    assert.deepEqual(JSON.parse(response.err),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.equal(calls,5)
})

test('repair CLI reads a single local work and records offline feedback or rechecks from stdin only',async t=>{
  const scope={project:'demo',work:'s2'}
  const works=[{...scope,title:'Dialogue',clip:'cut',review_key:'a'.repeat(64),fps:24,frames:48,revision:'v4'}]
  const index={version:1,allowed:false,network:false,submissions:0,works}
  const detail={...index,lessons:[],plans:[],takes:[]}
  const base={...scope,plan:'p2',key:'b'.repeat(64),frame:3,note:'Check line order.'}
  const feedback={...base,kind:'feedback',request_id:'16d04c65-efda-4301-abb6-35efe3c0106d',
    base_version:0,route:'regenerate'}
  const recheck={...base,kind:'recheck',request_id:'8c13bb30-5bb9-473b-9e7e-1544ad4fbc12',base_version:1,
    outcome:'regressed',take_id:'alternate',take_key:'c'.repeat(64),take_frame:5,adjacent:true,preserved:false}
  const calls=[]
  const path='/api/v1/repair-plans'
  const server=createServer(async(req,res)=>{
    let payload=''
    for await(const chunk of req) payload+=chunk
    const body=payload && JSON.parse(payload)
    calls.push([req.method,req.url,body])
    assert.ok(req.headers['x-session-id'])
    res.setHeader('content-type','application/json')
    if(body && body.base_version===2) {
      res.statusCode=409
      return res.end(JSON.stringify({detail:'Private feedback'}))
    }
    return res.end(JSON.stringify(body ? {version:body.base_version+1,request_id:body.request_id,allowed:false}
      : req.url===path ? index : detail))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const port=server.address().port
  const read=['repair-plans']
  const write=['record-repair','--allow-local-writes']
  const post=input=>run(write,port,JSON.stringify(input))
  for (const args of [['--project','demo'],['--work','s2'],['--project','..','--work','s2']]) {
    assert.equal((await run([...read,...args],port)).status,2)
  }
  assert.equal((await run(['record-repair'],port,JSON.stringify(feedback))).status,2)
  for (const bad of [{...feedback,key:'unknown'},{...feedback,brief_key:'invalid'},{...feedback,route:'send'},{...feedback,extra:true},
    {...feedback,base_version:-1},{...recheck,route:'regenerate'},{...recheck,outcome:'improved'},
    {...recheck,take_key:null},{...recheck,adjacent:'true'}]) {
    assert.equal((await post(bad)).status,2)
  }
  assert.equal(calls.length,0)
  assert.deepEqual(JSON.parse((await run(read,port)).out),index)
  assert.deepEqual(JSON.parse((await run([...read,'--project','demo','--work','s2'],port)).out),detail)
  for (const event of [feedback,recheck]) {
    const result=await post(event)
    assert.equal(result.status,0)
    assert.equal(result.err,'')
    assert.deepEqual(JSON.parse(result.out),{version:event.base_version+1,request_id:event.request_id,allowed:false})
  }
  assert.deepEqual(calls,[['GET',path,''],['GET',path+'?project=demo&work=s2',''],
    ['POST',path,feedback],['POST',path,recheck]])
  const conflict=await post({...feedback,base_version:2})
  assert.deepEqual(conflict,{status:1,out:'',err:'{"allowed":false,"error":"CONFLICT"}\n'})
  const brief={key:'d'.repeat(64),revision:'v4',attempt:2,fps:25,frames:60,
    shots:[{code:'X_1',start:51,end_exclusive:60,action:'Wait for the line.'}],
    assessment:{result:'aligned',expected:'Listen',observed:'Listens',next_step:'Preserve timing',points:[3,10]}}
  detail.plans.push({id:base.plan,key:base.key,title:'Reply',start:2,end_exclusive:8,marker:2,reference:null,
    focus:'Timing',route:'inspect',review_only:true,reason:'New brief',preserve:'Pause',change:'None',check:'Cue',
    lesson_ids:[],candidate_ids:[],state:'planned',version:0,events:[],prompt_delta:null,brief})
  const scoped=[...read,'--project','demo','--work','s2']
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  const mapped={...feedback,brief_key:brief.key,route:'inspect',request_id:'6a3f62e5-f6cf-463f-abe0-c886b2ac360c'}
  assert.equal((await post(mapped)).status,0)
  assert.deepEqual(calls.at(-1),['POST',path,mapped])
  const source={id:'prior',source:'cut',source_key:'e'.repeat(64),title:'Earlier edit',shot:'X_1',
    guide_frame:3,frames:118,fps:50,start:100,end_exclusive:118,cue:117,use:'timing',
    finding:'Pause matches.',next_step:'Check the reverse angle.',fit:'exact'}
  const invalid={status:1,out:'',err:'{"allowed":false,"error":"INVALID_RESPONSE"}\n'}
  detail.plans[0].coverage=[source]
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  for (const patch of [{guide_frame:10},{cue:118},{fit:'long'},{source_key:'invalid'},{url:'private'}]) {
    detail.plans[0].coverage=[{...source,...patch}]
    assert.deepEqual(await run(scoped,port),invalid)
  }
  detail.plans[0].coverage=[source]
  detail.lessons.push({id:'timing',title:'Timing',source:'Previous scene',feedback:'Too fast.',
    fix:'Wait a beat.',outcome:'Visible pause.',rule:'Check the cut.',number:null})
  detail.plans[0].lesson_ids=['timing']
  brief.assessment.result='partial'
  const probe='Wait one beat.'
  const correction={key:'f'.repeat(64),shot:'X_1',mode:'study',prompt:'Hold the pause after the line.',
    probe,rationale:'Preserve the turn.',references:[
      {card:base.plan,clip:'cut',frame:10,purpose:'keep',note:'Listener holds.'},
      {card:base.plan,clip:'prior',frame:117,purpose:'context',note:'Timing only.'},
    ],checks:Object.entries({action:'direction',continuity:'continuity',timing:'editing',joins:'qc'})
      .map(([kind,owner])=>({kind,owner,observation:'Guide pause.',test:'Check '+kind,status:'unchecked'})),
    variants:canonicalDraft(probe).variants.map(({provider,model,request_sha256})=>({provider,model,request_sha256}))}
  detail.plans[0].correction=correction
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  for (const patch of [{probe:'Different timing.'},{mode:'preserve'},{checks:[]},{variants:correction.variants.slice(1)},
    ...[{owner:'qc'},{observation:undefined}].map(change=>({
      checks:[{...correction.checks[0],...change},...correction.checks.slice(1)]}))]) {
    detail.plans[0].correction={...correction,...patch}
    assert.deepEqual(await run(scoped,port),invalid)
  }
  detail.plans[0].correction=correction
  const round=(kind,samples)=>({kind,clip:'cut',start:2,end_exclusive:8,samples,
    critics:[
      {role:'direction',model:'qwen3-vl:8b-instruct',verdict:'uncertain',frame:samples[0],
        observation:'Cue unclear.',fix:correction.checks.find(c=>c.owner==='direction').test},
      {role:'continuity',model:'gemma3:4b',verdict:'consistent',frame:samples[1],
        observation:'Gaze steady.',fix:correction.checks.find(c=>c.owner==='continuity').test},
    ],sound:'Check dialogue.',light:'Check exposure.',red_cue:null,editing:'Pause visible.',qc:'Check joins.'})
  const review={key:'1'.repeat(64),correction_key:correction.key,route:'inspect',reason:'Confirm timing.',
    rounds:[round('guide',[2,5]),round('challenge',[3,6])],revision:null,variants:[],
    requires_director:true,allowed:false}
  detail.plans[0].agent_review=review
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  assert.deepEqual(calls.at(-1),['GET',path+'?project=demo&work=s2',''])
  const lift={kind:'lift',state:'flag',frames:[2,3,4,5,6,7],note:'Head stays low.'}
  const measured=signals=>review.rounds.map(r=>({...r,signals}))
  detail.plans[0].agent_review={...review,rounds:measured([lift,{...lift,kind:'boarding'},{...lift,kind:'entry'}])}
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  for (const patch of [{requires_director:false},{allowed:true},{route:'revise'},{private:'Discard this.'},
    {rounds:measured([{...lift,frames:[8]}])},{rounds:measured([{...lift,frames:[]}])},
    {rounds:[review.rounds[0],{...review.rounds[1],signals:[lift]}]},
    {correction_key:brief.key},{rounds:[review.rounds[0],round('challenge',[2,5])]}]) {
    detail.plans[0].agent_review={...review,...patch}
    assert.deepEqual(await run(scoped,port),invalid)
  }
  detail.plans[0].agent_review=review
  detail.agents_unavailable=true
  assert.deepEqual(await run(scoped,port),invalid)
  delete detail.plans[0].agent_review
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  delete detail.agents_unavailable
  detail.corrections_unavailable=true
  assert.deepEqual(await run(scoped,port),invalid)
  delete detail.plans[0].correction
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  detail.coverage_unavailable=true
  assert.deepEqual(await run(scoped,port),invalid)
  delete detail.plans[0].coverage
  assert.deepEqual(JSON.parse((await run(scoped,port)).out),detail)
  brief.revision='v3'
  assert.deepEqual(await run(scoped,port),invalid)
})
