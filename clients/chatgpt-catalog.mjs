// A single-user, one-time loopback listener for the personal Studio Mac.
// Never run inside the Studio web server, MCP profile or production worker.
import { createServer } from 'node:http'
import { createHash, randomBytes, randomUUID } from 'node:crypto'
import { lstatSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { z } from 'zod'
import { finish, finishReview, makeAttempt, policy, timeout } from './chatgpt-plan.mjs'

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
}).refine(r=>(r.catalog==='listed')===(r.models.length>0) &&
  new Set(r.models.map(m=>m.slug)).size===r.models.length)
const stopped=audit.extend({
  state:z.union([z.enum(['waiting_for_consent','expired','attempt_expired','invalid_callback','consent_declined',
    'client_mismatch','missing_code','plan_permission_missing','invalid_grant','identity_mismatch','account_changed',
    'invalid_catalog','invalid_model','check_failed']),z.string().regex(/^(token|jwks|catalog)_(\d{3}|too_large)$/)]),
})

// A browser observation records personal ChatGPT settings, never execution authority.
// The model service does not return these controls. Keep the original receipt intact.
const limits=z.strictObject({
  source:z.literal('chatgpt_settings_usage'),app:z.literal('Pictal Studio'),
  catalog_checked_at:z.iso.datetime(),observed_at:z.iso.datetime(),
  plan_enabled:z.boolean(),weekly_limit_pct:z.int().min(1).max(100),
  used_pct:z.number().min(0).max(100),allow_app_credits:z.boolean(),automatic_reload:z.boolean(),
})
const savedLimits=z.strictObject({binding:z.string().regex(/^[0-9a-f]{64}$/),observation:limits})
const fileName='app-limits.json'

function privateJSON(dir,name) {
  const file=join(dir,name)
  privatePath(file,false)
  return JSON.parse(readFileSync(file,'utf8'))
}

function bind(dir,catalog,observation) {
  if (catalog.state!=='checked' || observation.catalog_checked_at!==catalog.checked_at ||
      Date.parse(observation.observed_at)<Date.parse(catalog.checked_at) ||
      Date.parse(observation.observed_at)>Date.now()) throw Error('observation_mismatch')
  const registration=z.strictObject({
    client_id:z.string().regex(/^[\x21-\x7e]{1,256}$/).refine(id=>id!=='dynamic_agent_client'),
    subject_hash:z.string().regex(/^[a-f0-9]{64}$/),
  }).parse(privateJSON(dir,'registration.json'))
  const host=z.strictObject({id:z.string().startsWith('urn:uuid:').refine(id=>z.uuidv4().safeParse(id.slice(9)).success)}).parse(privateJSON(dir,'host.json'))
  return createHash('sha256').update(JSON.stringify([host,registration,catalog,observation])).digest('hex')
}

function describeLimits(dir,catalog) {
  try {
    const saved=savedLimits.parse(privateJSON(dir,fileName))
    const o=saved.observation
    if (saved.binding!==bind(dir,catalog,o)) return {}
    const app_cap_blocks_credits=o.weekly_limit_pct<100
    const credit_use=!o.plan_enabled ? 'plan_disabled' : app_cap_blocks_credits ? 'blocked_by_app_limit'
      : !o.allow_app_credits ? 'blocked_by_account' : 'possible'
    return {credit_limit:'observed_in_settings',app_limits:{...o,app_cap_blocks_credits,credit_use}}
  } catch {
    // Missing, corrupt or unrelated settings do not invalidate an independent model receipt.
    return {}
  }
}

function atomicWrite(dir,name,text) {
  const tmp=join(dir,'.'+randomUUID())
  writeFileSync(tmp,text,{flag:'wx',mode:0o600})
  try { renameSync(tmp,join(dir,name)) }
  catch (err) { rmSync(tmp,{force:true}); throw err }
}

export function recordLimits(home,input) {
  const root=join(home,'FilmAgencyData')
  const dir=join(root,'chatgpt-plan')
  privatePath(root,true)
  privatePath(dir,true)
  const catalog=checked.parse(privateJSON(dir,'catalog-check.json'))
  const observation=limits.parse(input)
  const binding=bind(dir,catalog,observation)
  const report={binding,observation}
  try {
    const old=savedLimits.parse(privateJSON(dir,fileName))
    if (old.observation.catalog_checked_at===catalog.checked_at &&
        Date.parse(old.observation.observed_at)>=Date.parse(observation.observed_at) &&
        old.binding===bind(dir,catalog,old.observation)) {
      if (JSON.stringify(old)===JSON.stringify(report)) return
      throw Error('superseded_observation')
    }
  } catch (e) {
    if (e.code!=='ENOENT') throw e
  }
  atomicWrite(dir,fileName,JSON.stringify(report,null,2)+'\n')
}

// Reading a historical result never starts the listener, renews permissions or authorizes inference.
export function status(home) {
  const root=join(home,'FilmAgencyData')
  const dir=join(root,'chatgpt-plan')
  try {
    privatePath(root,true)
    privatePath(dir,true)
    const r=z.union([checked,stopped]).parse(privateJSON(dir,'catalog-check.json'))
    if (r.state==='waiting_for_consent' && Date.now()-Date.parse(r.checked_at)>=timeout) r.state='expired'
    return {...r,historical:true,...(r.state==='checked'?describeLimits(dir,r):{})}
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
    saveReport:r=>atomicWrite(dir,'catalog-check.json',JSON.stringify({checked_at:new Date().toISOString(),...r,...policy},null,2)+'\n')}
}

const esc=value=>value.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const csp="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
const date=iso=>new Date(iso).toISOString().slice(0,19).replace('T',' ')+' UTC'

function controls(o) {
  if (!o) return '<strong>App credit limit unverified</strong><p>Check Pictal Studio under Connected App Limits. A weekly limit below 100% blocks credit use for this app.</p>'
  const text={
    blocked_by_account:'The account switch blocks credit use. The 100% app limit alone would allow it if the switch were turned on and credits were available.',
    blocked_by_app_limit:'The saved app limit blocks Pictal from spending credits even if app credit use is enabled later.',
    plan_disabled:'Plan access is off for Pictal Studio.',
    possible:'These settings allow the app to use available credits after the shared allowance runs out.',
  }[o.credit_use]
  const on=value=>value?'On':'Off'
  return `<strong>Connected app limits</strong>
    <p class="stamp">Observed in ChatGPT settings · ${date(o.observed_at)}</p>
    <dl>
      <dt>Plan access</dt><dd>${on(o.plan_enabled)}</dd>
      <dt>Weekly cap · share of plan</dt><dd>${o.weekly_limit_pct}%</dd>
      <dt>Used · share of Pictal’s cap</dt><dd>${o.used_pct}%</dd>
      <dt>Allow apps to use credits</dt><dd>${on(o.allow_app_credits)}</dd>
      <dt>Automatic credit reload</dt><dd>${on(o.automatic_reload)}</dd>
    </dl><p>${text}</p>`
}

function receiptHTML(r) {
  const checked=r.state==='checked'
  const heading=r.historical?'ChatGPT plan review':checked?'Plan permission verified':'Account check stopped'
  const detail=checked ? '<h2>Visible models · '+r.models.length+'</h2><ul>'+
    r.models.map(m=>'<li><b>'+esc(m.display_name)+'</b><code>'+esc(m.slug)+'</code></li>').join('')+'</ul>'
    : '<p><code>'+esc(r.state)+'</code></p>'
  return `<!doctype html><html lang="en"><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="${csp}">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Pictal Studio · Account check</title><style>
    body{margin:0 auto;padding:clamp(24px,5vw,56px) 24px;max-width:700px;background:#141618;color:#fbf8f7;font:16px/1.52 system-ui}
    header,a{color:#d5ad6a}header,h2{font-weight:600;font-size:17px}h1{font:400 clamp(34px,6vw,52px)/1.1 Georgia,serif;margin:28px 0 12px}
    p{color:#d4d2d1;margin:8px 0 12px}.stamp{font-size:13px;color:#babdbf}ul{padding:0}li{border-top:1px solid #404245;padding:10px 0;display:flex;gap:6px;justify-content:space-between;flex-wrap:wrap;overflow-wrap:anywhere}
    code{color:#d4d2d1;font-size:14px}aside{background:#1c1f21;border-left:2px solid #d5ad6a;padding:18px;margin:26px 0}
    dl{display:grid;grid-template-columns:1fr auto;gap:4px 14px}dd{margin:0;text-align:right;font-weight:600;font-variant-numeric:tabular-nums}
    a:focus-visible{outline:2px solid white;outline-offset:4px}</style>
    <header>Pictal Studio &nbsp; / &nbsp; ChatGPT</header><main><h1>${heading}</h1>
    ${r.historical?'<p class="stamp">Private snapshot · Catalog retrieved '+date(r.checked_at)+'</p>':''}
    <p>Native inference is off during this catalog check. This page shows account settings only.</p>
    <aside>${controls(r.app_limits)}
    <a href="https://chatgpt.com/settings/usage" rel="noreferrer">Open ChatGPT usage settings →</a></aside>
    ${detail}<p class="stamp">For the latest review outcome, open ChatGPT review in the synthetic pilot.</p>
    <a href="http://127.0.0.1:8777/#work=demo-D01-S04" rel="noreferrer">Return to Studio</a></main></html>`
}

function showResult(res,r) {
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
    'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Connection':'close',
    'Content-Security-Policy':csp+"; frame-ancestors 'none'"})
  res.end(receiptHTML(r))
}

export function exportReport(home) {
  const r=status(home)
  if (r.state!=='checked' || !r.app_limits) throw Error('missing_observation')
  const dir=join(home,'FilmAgencyData','chatgpt-plan')
  const file='pictal-plan-review.html'
  atomicWrite(dir,file,receiptHTML(r))
  return join(dir,file)
}

export function listen(local, fetcher=fetch) {
  return startListener(local,fetcher,null)
}

// Explicit single-use Mac worker only. Keep the earlier catalog and matching limits intact.
export function listenForReview(local, review, fetcher=fetch) {
  if (!local.registration || typeof review!=='function') throw Error('registration_required')
  return startListener(local,fetcher,review)
}

async function startListener(local, fetcher, review) {
  const entry='/connect/'+randomBytes(24).toString('hex')
  const receipt='/result/'+randomBytes(24).toString('hex')
  let attempt, origin, started=false, busy=false, result, timer, complete
  const finished=new Promise(resolve=>{complete=resolve})
  function stop() {
    clearTimeout(timer)
    complete(result?.state ?? 'expired')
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
      if (review) {
        reply(res,200,result.state==='review_pending'
          ? 'Pictal Studio · Suggestion saved for director review. Refresh the shot in Studio.'
          : 'Pictal Studio · Review stopped. Check Studio before taking further action.')
      } else showResult(res,result)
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
    if (review) {
      try { result=await finishReview(attempt,origin+req.url,{fetcher,review}) }
      catch { result={state:'review_blocked'} }
    } else {
      try {
        const verified=await finish(attempt,origin+req.url,{fetcher,saveRegistration:local.saveRegistration})
        result=record({...verified,state:'checked'})
      } catch (e) {
        result=record({...policy,state:e.message})
      }
    }
    complete(result.state)
    reply(res,303,'Return to Pictal Studio.',origin+receipt)
    timer=setTimeout(stop,30000)
  })
  await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve))
  try {
    const port=server.address().port
    origin='http://127.0.0.1:'+port
    attempt=makeAttempt(local.host,port,local.registration)
    if (!review) local.saveReport({state:'waiting_for_consent',...policy})
    timer=setTimeout(()=>{ if (!review) record({state:'expired',...policy}); stop() },timeout)
    return {url:origin+entry,stop,finished}
  } catch (e) { stop(); throw e }
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  if (process.argv.length===3 && process.argv[2]==='--report') {
    try { console.log(exportReport(homedir())) }
    catch {
      console.error('A matched local catalog and app limits observation are required.')
      process.exitCode=2
    }
  } else if (process.argv.length===3 && process.argv[2]==='--record-app-limits') {
    try {
      if (process.stdin.isTTY) throw Error()
      const chunks=[]
      let length=0
      for await (const chunk of process.stdin) {
        length+=chunk.length
        if (length>2048) throw Error()
        chunks.push(chunk)
      }
      recordLimits(homedir(),JSON.parse(Buffer.concat(chunks).toString('utf8')))
      const current=status(homedir())
      if (!current.app_limits) throw Error()
      console.log(JSON.stringify({app_limits:current.app_limits,native_inference:false,paid_fallback:false}))
    } catch {
      console.error('Pictal could not match the settings observation to this catalog.')
      process.exitCode=2
    }
  } else if (process.argv.length===3 && process.argv[2]==='--status') {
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
