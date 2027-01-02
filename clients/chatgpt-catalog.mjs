// A single-user, one-time loopback listener for the personal Studio Mac.
// Never run inside the Studio web server, MCP profile or production worker.
import { createServer } from 'node:http'
import { randomBytes, randomUUID } from 'node:crypto'
import { lstatSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { z } from 'zod'
import { finish, makeAttempt, policy, timeout } from './chatgpt-plan.mjs'

function privatePath(file, directory) {
  const st=lstatSync(file)
  if (st.uid!==process.getuid() || (st.mode & 0o077) ||
      !(directory ? st.isDirectory() : st.isFile() && st.nlink===1 && st.size<65536)) throw Error('private_path_required')
}

const audit=z.strictObject({
  checked_at:z.iso.datetime(), native_inference:z.literal(false), paid_fallback:z.literal(false),
  inference_calls:z.literal(0),credit_limit:z.literal('unverified'),max_live_spend_usd:z.literal('0'),
})
const checked=audit.extend({
  state:z.literal('checked'),plan_permission:z.literal('verified'),catalog:z.enum(['listed','empty']),
  models:z.array(z.strictObject({
    slug:z.string().regex(/^[a-zA-Z0-9._:-]{1,128}$/),
    display_name:z.string().min(1).max(160).regex(/^[^\p{Cc}\p{Cf}]+$/u),
  })),
}).refine(r=>(r.catalog==='listed')===(r.models.length>0))
const stopped=audit.extend({
  state:z.union([z.enum(['waiting_for_consent','expired','attempt_expired','invalid_callback','consent_declined',
    'client_mismatch','missing_code','plan_permission_missing','invalid_grant','identity_mismatch','account_changed',
    'invalid_catalog','invalid_model','check_failed']),z.string().regex(/^(token|jwks|catalog)_(\d{3}|too_large)$/)]),
})

// Reading a historical result never starts the listener, renews permissions or authorizes inference.
export function status(home) {
  const root=join(home,'FilmAgencyData')
  const dir=join(root,'chatgpt-plan')
  const file=join(dir,'catalog-check.json')
  try {
    privatePath(root,true)
    privatePath(dir,true)
    privatePath(file,false)
    const r=z.union([checked,stopped]).parse(JSON.parse(readFileSync(file,'utf8')))
    if (r.state==='waiting_for_consent' && Date.now()-Date.parse(r.checked_at)>=timeout) r.state='expired'
    return {...r,historical:true}
  } catch (e) {
    return {...policy,state:e.code==='ENOENT'?'no_record':'unverified'}
  }
}

export function store(home) {
  const data=join(home,'FilmAgencyData')
  const dir=join(data,'chatgpt-plan')
  for (const folder of [data,dir]) {
    try { mkdirSync(folder,{mode:0o700}) }
    catch (e) { if (e.code!=='EEXIST') throw e }
    privatePath(folder,true)
  }
  function read(name) {
    const file=join(dir,name)
    try { privatePath(file,false) }
    catch (e) { if (e.code==='ENOENT') return null; throw e }
    return JSON.parse(readFileSync(file,'utf8'))
  }
  function save(name,value) {
    const file=join(dir,name)
    const tmp=join(dir,'.'+randomUUID())
    writeFileSync(tmp,JSON.stringify(value,null,2)+'\n',{flag:'wx',mode:0o600})
    renameSync(tmp,file)
  }
  let installation=read('host.json')
  if (!installation) {
    installation={id:'urn:uuid:'+randomUUID()}
    writeFileSync(join(dir,'host.json'),JSON.stringify(installation),{flag:'wx',mode:0o600})
  }
  return {host:installation.id,registration:read('registration.json'),
    saveRegistration(r) {
      const old=read('registration.json')
      if (old && (old.client_id!==r.client_id || old.subject_hash!==r.subject_hash)) throw Error('registration_changed')
      if (!old) writeFileSync(join(dir,'registration.json'),JSON.stringify(r),{flag:'wx',mode:0o600})
    },
    saveReport:r=>save('catalog-check.json',{checked_at:new Date().toISOString(),...r,...policy})}
}

const esc=value=>value.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
function showResult(res,r) {
  const checked=r.state==='checked'
  const heading=checked?'Plan permission verified':'Account check stopped'
  const detail=checked ? '<p>Visible models · '+r.models.length+'</p><ul>'+
    r.models.map(m=>'<li><b>'+esc(m.display_name)+'</b><code>'+esc(m.slug)+'</code></li>').join('')+'</ul>'
    : '<p><code>'+esc(r.state)+'</code></p>'
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
    'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Connection':'close',
    'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"})
  res.end(`<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Pictal Studio · Account check</title><style>
    body{margin:0 auto;padding:clamp(24px,7vw,84px) 24px;max-width:620px;background:#141618;color:#fbf8f7;font:16px/1.6 system-ui}
    header,a{color:#d5ad6a}header{font-weight:600}h1{font:400 clamp(34px,6vw,52px)/1.1 Georgia,serif;margin:40px 0 16px}
    p{color:#d4d2d1}ul{padding:0}li{border-top:1px solid #404245;padding:12px 0;display:flex;gap:6px;justify-content:space-between;flex-wrap:wrap;overflow-wrap:anywhere}
    code{color:#d4d2d1;font-size:14px}aside{border-left:2px solid #d5ad6a;padding-left:18px;margin:32px 0}
    a:focus-visible{outline:2px solid white;outline-offset:4px}</style>
    <header>Pictal Studio &nbsp; / &nbsp; ChatGPT</header><main><h1>${heading}</h1>
    <p>Native inference is off. No generation or purchases.</p>${detail}
    <aside><strong>App credit limit unverified</strong>
    <p>Check Pictal Studio under App limits. A weekly limit below 100% blocks credit use for this app. Your settings are unchanged.</p>
    <a href="https://chatgpt.com/settings/usage" rel="noreferrer">Open ChatGPT usage settings →</a></aside>
    <a href="http://127.0.0.1:8777/" rel="noreferrer">Return to Studio</a></main></html>`)
}

export async function listen(local, fetcher=fetch) {
  const entry='/connect/'+randomBytes(24).toString('hex')
  const receipt='/result/'+randomBytes(24).toString('hex')
  let attempt, origin, started=false, busy=false, result, timer
  function stop() {
    clearTimeout(timer)
    server.close()
    server.closeAllConnections()
  }
  function record(r) {
    try { local.saveReport(r); return r }
    catch { return {...policy,state:'storage_failed'} }
  }
  function reply(res,code,message,location) {
    res.writeHead(code,{
      'Content-Type':'text/plain; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer',
      'X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'",
      'Connection':'close',...(location?{Location:location}:{}),
    })
    res.end(message)
  }
  const server=createServer({maxHeaderSize:16384,requestTimeout:10000,headersTimeout:8000}, async (req,res)=>{
    if (req.method!=='GET' || !origin || req.headers.host!==origin.slice(7) ||
        req.headers['transfer-encoding'] || req.headers['content-length']) return reply(res,400,'Invalid request.')
    if (!started && req.url===entry) {
      started=true
      return reply(res,303,'Continue with ChatGPT',attempt.url)
    }
    if (result && req.url===receipt) {
      showResult(res,result)
      clearTimeout(timer)
      timer=setTimeout(stop,1500)
      return
    }
    if (!started || busy || !req.url.startsWith('/auth/callback?') ||
        new URLSearchParams(req.url.slice(req.url.indexOf('?')+1)).get('state')!==attempt.state) {
      return reply(res,404,'Invalid or expired callback.')
    }
    busy=true
    clearTimeout(timer)
    try {
      const verified=await finish(attempt,origin+req.url,{fetcher,saveRegistration:local.saveRegistration})
      result=record({...verified,state:'checked'})
    } catch (e) {
      result=record({...policy,state:e.message})
    }
    reply(res,303,'Return to Pictal Studio.',origin+receipt)
    timer=setTimeout(stop,30000)
  })
  await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve))
  try {
    const port=server.address().port
    origin='http://127.0.0.1:'+port
    attempt=makeAttempt(local.host,port,local.registration)
    local.saveReport({state:'waiting_for_consent',...policy})
    timer=setTimeout(()=>{ record({state:'expired',...policy}); stop() },timeout)
    return {url:origin+entry,stop}
  } catch (e) { stop(); throw e }
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  if (process.argv.length===3 && process.argv[2]==='--status') {
    const result=status(homedir())
    console.log(JSON.stringify(result))
    if (result.state!=='checked') process.exitCode=2
  } else if (process.argv.length!==3 || process.argv[2]!=='--check-catalog') {
    console.error('Start a one-time, owner-authorized check with --check-catalog.')
    process.exitCode=2
  } else {
    process.umask(0o077)
    try {
      const session=await listen(store(homedir()))
      // No OAuth query, session details, codes, ID tokens or bearer material on stdout.
      console.log(session.url)
    } catch {
      console.error('Pictal could not start the local catalog check.')
      process.exitCode=1
    }
  }
}
