// One prepared, synthetic review per invocation. No polling, provider jobs, or credentials in Studio.
import { execFileSync } from 'node:child_process'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { isDeepStrictEqual } from 'node:util'
import { z } from 'zod'
import { listenForReview, status, store } from './chatgpt-catalog.mjs'
import { offlineResponse, requestCorrection } from './chatgpt-response.mjs'
import { callStudio, readNativeReview } from './studio.mjs'
import { desktopRequest, proposalInput } from './desktop.mjs'

const id=z.uuidv4().refine(v=>v===v.toLowerCase())
const prepared=z.strictObject({
  request_id:id,context_id:z.string().regex(/^[0-9a-f]{64}$/),revision:z.enum(['v2','v3']),
  base_version:z.int().min(0).max(5), model:z.string().regex(/^[a-zA-Z0-9._:-]{1,128}$/),
  focus:z.enum(['framing','continuity','motion']),catalog_checked_at:z.iso.datetime(),status:z.literal('prepared'),
})
const running=prepared.extend({status:z.literal('running'),lease:id})
const simulated=running.extend({sample:proposalInput.shape.correction})
const observationWindow=15*60_000
const check=(value,reason='review_blocked')=>{ if (!value) throw Error(reason) }

// Standard input only, socket pinned to this Mac. No bearer, grant or raw model output crosses this boundary.
function bridge(data) {
  const socket=join(homedir(),'.docker/run/docker.sock')
  const compose=fileURLToPath(new URL('../compose.yaml',import.meta.url))
  const raw=execFileSync('docker',['--host','unix://'+socket,'compose','--project-name','film-agency-dev',
    '--file',compose,'exec','-T','app','python','-B','-m','backend.native_review'],{
    env:{HOME:homedir(),PATH:process.env.PATH,LANG:'en_US.UTF-8'},encoding:'utf8',
    timeout:15000,maxBuffer:65536,input:JSON.stringify(data),stdio:['pipe','pipe','ignore'],
  })
  return JSON.parse(raw)
}

function projection(home,live=false) {
  const r=status(home)
  const a=r.app_limits
  check(r.state==='checked' && r.plan_permission==='verified' && r.catalog==='listed' &&
    r.credit_limit==='observed_in_settings' && a?.weekly_limit_pct===10 && a.plan_enabled &&
    a.app_cap_blocks_credits && !a.allow_app_credits && !a.automatic_reload,'check_app_limits')
  if (live) {
    check(a.used_pct<100 && Date.now()-Date.parse(a.observed_at)<=observationWindow,'recheck_usage')
  }
  return {catalog_checked_at:r.checked_at,models:r.models,weekly_limit_pct:a.weekly_limit_pct}
}

export async function syncCatalog({home,command}) {
  const view=projection(home)
  const saved=await command({op:'sync',...view})
  check(isDeepStrictEqual(saved,{ok:true}))
  return {state:'synced',model_count:view.models.length,weekly_limit_pct:view.weekly_limit_pct,live:false}
}

async function readJob(request_id,{home,command,readContext},live) {
  const view=projection(home,live)
  const job=prepared.parse(await command({op:'inspect',request_id:id.parse(request_id)}))
  check(job.request_id===request_id && job.catalog_checked_at===view.catalog_checked_at &&
    view.models.some(m=>m.slug===job.model))
  const context=await desktopRequest(readContext,'desktop_context',{})
  check(!context.proposals_enabled && context.context_id===job.context_id &&
    context.revision===job.revision && context.proposal_version===job.base_version)
  return {view,job,context}
}

// Transaction-free readback. A matching blocked job is evidence of a stop, never a suggestion.
export async function verifySubscription(request_id,{home,command,readContext,readReview}) {
  const view=projection(home)
  const job=prepared.extend({status:z.enum(['pending','blocked'])}).parse(
    await command({op:'inspect',request_id:id.parse(request_id)}))
  const context=await desktopRequest(readContext,'desktop_context',{})
  check(job.request_id===request_id && job.context_id===context.context_id &&
    job.revision===context.revision && job.base_version===context.proposal_version &&
    job.catalog_checked_at===view.catalog_checked_at && view.models.some(m=>m.slug===job.model))
  const current=await readReview()
  const accepted=job.status==='pending'
  const correction=accepted ? proposalInput.shape.correction.parse(current?.latest?.correction) : null
  const latest={request_id,focus:job.focus,model:job.model,status:job.status,source:'subscription',correction}
  check(isDeepStrictEqual(current,{...view,context_id:context.context_id,revision:context.revision,
    proposal_version:context.proposal_version,mode:'offline',latest}))
  return {revision:job.revision,focus:job.focus,source:'subscription',status:job.status,
    suggestion_verified:accepted,correction,requires_director:true,retry:false,paid_fallback:false}
}

async function runOnce(snapshot,io,source,accessToken,transport,notify) {
  const {view,job,context}=snapshot
  const {request_id,model,focus}=job
  const live=source==='subscription'
  check(live ? typeof transport==='function' : source==='simulation' && transport===undefined)
  const {lease,sample,...claimed}=(live ? running : simulated).parse(await io.command({op:'claim',request_id,source}))
  let correction
  try {
    check(isDeepStrictEqual(claimed,{...job,status:'running'}))
    check(isDeepStrictEqual(view,projection(io.home,live)))
    const send=live ? transport : async()=>offlineResponse(sample)
    correction=await requestCorrection({accessToken,model,focus,context},send,notify)
    check(isDeepStrictEqual(view,projection(io.home,live)))
  } catch (error) {
    // Close only the existing lease. Never retry a failed or uncertain submission.
    await io.command({op:'finish',request_id,lease,correction:null})
    if (['quota_exceeded','usage_unavailable'].includes(error?.code)) throw Error(error.code)
    throw Error('review_blocked')
  }
  const finished=await io.command({op:'finish',request_id,lease,correction})
  check(isDeepStrictEqual(finished,{ok:true,status:'pending'}))
  return {request_id,source,status:'pending',correction,requires_director:true}
}

export async function simulate(request_id,io) {
  const snapshot=await readJob(request_id,io,false)
  return runOnce(snapshot,io,'simulation','offline-fixture')
}

// A second independent limit at the network boundary. Report only fixed stages to
// the operator, never request or response bodies, account identifiers, or URLs.
export function singleTurn(transport,notify) {
  let attempted=false
  const stages=new Map([
    ['https://auth.openai.com/api/accounts/oauth/token','grant'],
    ['https://auth.openai.com/.well-known/jwks.json','identity'],
    ['https://api.openai.com/v1/models','catalog'],
    ['https://api.openai.com/v1/responses','review'],
  ])
  return async (url,init)=>{
    const stage=stages.get(url)
    check(stage && !attempted && init.redirect==='error')
    check(init.method===(stage==='grant' || stage==='review' ? 'POST' : 'GET'))
    if (stage==='review') attempted=true
    notify({stage,state:'started'})
    const response=await transport(url,init)
    notify({stage,state:'returned',status:response.status})
    return response
  }
}

// Only the explicit terminal path supplies a network transport. The ordinary catalog flow
// cannot pass a grant to this worker. Check identity, the live model list and the same job again.
export async function subscription(request_id,io,{confirm,transport,notify=()=>{}}) {
  check(typeof transport==='function' && typeof confirm==='function')
  const send=singleTurn(transport,notify)
  const snapshot=await readJob(request_id,io,true)
  const local=store(io.home)
  check(await confirm(snapshot.job,snapshot.context.brief)===true,'not_confirmed')
  return listenForReview(local,async ({accessToken,models})=>{
    const current=await readJob(request_id,io,true)
    check(isDeepStrictEqual(current,snapshot))
    const listed=models.find(m=>m.slug===current.job.model)
    check(listed && isDeepStrictEqual(listed,current.view.models.find(m=>m.slug===current.job.model)))
    return runOnce(current,io,'subscription',accessToken,send,notify)
  },send)
}

async function director(job,brief) {
  const terminal=createInterface({input:process.stdin,output:process.stdout})
  try {
    console.log('One ChatGPT subscription review of the fictional shot. Uses included allowance.')
    console.log(job.revision,job.focus,job.model)
    console.log(brief)
    console.log('Only the brief, focus, relevant rule titles and prior finding codes may be sent.')
    const prompt='REVIEW '+job.request_id
    const answer=await terminal.question('Confirm this one call by typing '+prompt+'\n> ',
      {signal:AbortSignal.timeout(120000)})
    return answer===prompt
  } finally { terminal.close() }
}

async function main(args) {
  check((process.env.PICTAL_PORT??'8777')==='8777' && (process.env.PICTAL_DESKTOP_PAUSED??'0')==='0')
  const io={home:homedir(),command:bridge,readContext:()=>callStudio('desktop_context')}
  if (args.length===1 && args[0]==='--sync') return syncCatalog(io)
  if (args.length===2 && args[0]==='--verify-subscription') {
    const result=await verifySubscription(args[1],{...io,readReview:readNativeReview})
    if (!result.suggestion_verified) process.exitCode=2
    return result
  }
  if (args.length===2 && args[0]==='--simulate') return simulate(args[1],io)
  check(args.length===2 && args[0]==='--subscription' && process.stdin.isTTY && process.stdout.isTTY &&
    process.env.PICTAL_CHATGPT_SINGLE_REVIEW==='1','live_disabled')
  const session=await subscription(args[1],io,{confirm:director,transport:fetch,
    notify:event=>console.error(JSON.stringify(event))})
  console.log('Open the one-time sign-in address on this Mac. Do not share it.')
  console.log(session.url)
  const outcome=await session.finished
  check(outcome==='review_pending',outcome)
  return {source:'subscription',status:'pending',requires_director:true}
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  process.umask(0o077)
  try {
    console.log(JSON.stringify(await main(process.argv.slice(2))))
  } catch (e) {
    const messages=['live_disabled','not_confirmed','check_app_limits','recheck_usage','quota_exceeded','usage_unavailable']
    console.error(JSON.stringify({state:messages.includes(e?.message)?e.message:'review_blocked',
      retry:false,paid_fallback:false}))
    process.exitCode=2
  }
}
