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
  for (const args of [['save-brief'],['add-finding'],['shot-checks','--work','x'],
    ['shot-checks','--project','p','--project','p2'],['shot-checks','--clip','../x'],
    ['takes','--project','p','--work','w','--limit','101'],['rules','--id','secret'],
    ['routes','--view','live'],['routes','--view','pilot','--view','pilot'],['rules','--view','pilot'],
    ['routes','--view','draft','--view','pilot'],['routes','--view','draft','--provider','brioi'],
    ['routes','--view','access','--provider','brioi'],['routes','--view','access','--allow-local-writes'],
    ['routes','--view','access','--view','pilot'],['routes','--view','access','--refresh'],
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
  const report={version:1,view:'access',pilot_id:'b'.repeat(64),state:'fresh',
    checked_at:new Date().toISOString().slice(0,19)+'+00:00',network:false,allowed:false,
    max_live_spend_usd:'0',items:[row,publicRate,account]}
  const altered=fields=>({...report,items:[row,{...publicRate,...fields},account]})
  const rate={price_scope:'account_rate',reason:'account_rate'}
  const withRates={...report,items:[row,{...publicRate,...rate},{...account,...rate}]}
  const replies=[report,withRates,altered({price_scope:'account_rate'}),altered({reason:'account_rate'}),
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
    assert.equal(req.url,'/api/routes?view=access')
    assert.ok(req.headers['x-session-id'])
    res.setHeader('Content-Type','application/json')
    res.end(JSON.stringify(replies.shift()))
  })
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
  t.after(()=>server.close())
  const port=server.address().port
  for (const valid of [report, withRates]) {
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
