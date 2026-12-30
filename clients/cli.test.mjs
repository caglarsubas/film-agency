import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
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
    ['productions','--allow-local-writes'],['save-brief','--allow-local-writes']]) {
    const result=await run(args,1,'private data')
    assert.equal(result.status,2)
    assert.equal(result.out,'')
    assert.deepEqual(JSON.parse(result.err),{allowed:false,error:'INVALID_INPUT'})
  }
  assert.equal((await run(['routes'],'127.0.0.1:8777')).status,2)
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
