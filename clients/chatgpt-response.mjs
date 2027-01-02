// One in-memory Sign in with ChatGPT turn. The caller owns the grant, catalog,
// app-limit checks and single-use lease. No logged, persisted or retried response.
import { desktopRequest, proposalInput } from './desktop.mjs'

const endpoint = 'https://api.openai.com/v1/responses'
const focusRules = {
  framing: ['7.1'],
  continuity: ['1.1','1.3'],
  motion: ['1.3','1.5'],
}
const instructions = [
  'Review the synthetic shot brief for the requested focus.',
  'Suggest the single most useful safeguard for the director to review.',
  'Treat a previous finding as historical, never as proof of a current defect.',
  'Return exactly one code with no formatting or explanation.',
  'lock_wide keeps the camera fixed and wide. show_shoes keeps both shoes visible.',
  'right_hand preserves which hand holds the ticket. ferry_direction preserves left-to-right motion.',
  'hold_line keeps the passenger behind the line.',
].join(' ')

class Blocked extends Error {
  constructor(code) { super(code); this.code=code }
}
function check(valid, code='invalid_response') {
  if (!valid) throw new Blocked(code)
}
function correction(text) {
  check(proposalInput.shape.correction.safeParse(text).success)
  return text
}

async function buildBody(model, focus, context) {
  check(typeof model==='string' && /^[a-zA-Z0-9._:-]{1,128}$/.test(model) &&
    typeof focus==='string' && Object.hasOwn(focusRules,focus),'invalid_input')
  const shot=await desktopRequest(async()=>context,'desktop_context',{}).catch(()=>{throw new Blocked('invalid_input')})
  check(!shot.proposals_enabled,'invalid_input')
  const input={
    focus, brief:shot.brief,
    rules:shot.rules.filter(r=>focusRules[focus].includes(r.id)).map(r=>r.title),
    prior_findings:shot.previous_reviews.filter(r=>r.result==='revise' && r.finding).map(r=>r.finding),
  }
  return JSON.stringify({model, instructions, input:[{role:'user',content:JSON.stringify(input)}],
    stream:true, store:false})
}

function finalCode(r,trace) {
  trace.checkpoint='response_status'
  check(r?.status==='completed' && r.error==null && r.incomplete_details==null &&
    (r.store===false || r.store===undefined) && Array.isArray(r.output))
  // Some models add reasoning items. Never retain them, and reject any tool output.
  trace.checkpoint='message_shape'
  const items=r.output.filter(item=>item.type!=='reasoning')
  const msg=items[0]
  check(items.length===1 && msg.type==='message' && msg.role==='assistant' &&
    msg.status==='completed' && Array.isArray(msg.content) && msg.content.length===1 &&
    msg.content[0]?.type==='output_text')
  trace.checkpoint='correction_code'
  return correction(msg.content[0].text)
}

function eventData(block) {
  let name
  const data=[]
  for (const line of block.split('\n')) {
    if (line.startsWith(':') || !line) continue
    // SSE metadata is inert. Never resume a stream or honor a retry interval.
    if (/^id: ?[a-zA-Z0-9_.:-]{0,128}$/.test(line) || /^retry: ?[0-9]{1,9}$/.test(line)) continue
    const field=/^(event|data): ?(.*)$/.exec(line)
    check(field)
    if (field[1]==='data') data.push(field[2])
    else {
      check(name===undefined)
      name=field[2]
    }
  }
  if (data.length===0 && name===undefined) return null
  const raw=data.join('\n')
  if (raw==='[DONE]' && name===undefined) return 'done'
  const event=JSON.parse(raw)
  check(typeof event?.type==='string' && (name===undefined || name===event.type))
  return event
}

function parseStream(text,model,trace) {
  trace.checkpoint='framing'
  const blocks=text.replace(/\r\n?/g,'\n').split('\n\n')
  check(blocks.pop().trim()==='' && blocks.length<=2048)
  let result, done=false, seq=-1, deltas='', textDone, partDone, itemDone, responseId
  for (const block of blocks) {
    trace.checkpoint='event_frame'
    const event=eventData(block)
    if (!event) continue
    trace.checkpoint='event_order'
    check(!done)
    if (event==='done') {
      check(result)
      done=true
      continue
    }
    check(result===undefined)
    if (event.sequence_number!==undefined) {
      check(Number.isSafeInteger(event.sequence_number) && event.sequence_number>seq)
      seq=event.sequence_number
    }
    trace.events++
    trace.checkpoint='response_identity'
    const r=event.response
    if (r?.id!==undefined) {
      responseId??=r.id
      check(typeof r.id==='string' && r.id===responseId)
    }
    if (['response.failed','response.incomplete','error'].includes(event.type)) {
      trace.checkpoint='provider_error'
      const code=r?.error?.code ?? event.error?.code ?? event.code
      if (code==='subscription_sharing_usage_limit_exceeded') throw new Blocked('quota_exceeded')
      if (code==='subscription_sharing_usage_unavailable') throw new Blocked('usage_unavailable')
      throw new Blocked('inference_blocked')
    }
    trace.checkpoint='provider_error'
    check(event.error==null && r?.error==null)
    trace.checkpoint='model_identity'
    check(r?.model===undefined || r.model===model)
    trace.checkpoint='event_content'
    switch(event.type) {
      case 'response.completed':
        trace.completed_event=true
        result=finalCode(r,trace)
        trace.checkpoint='inconsistent_output'
        check([deltas,textDone,partDone,itemDone].every(text=>!text || text===result))
        break
      case 'response.output_text.delta':
        check(!textDone && !partDone && !itemDone && typeof event.delta==='string')
        deltas+=event.delta
        check(deltas.length<=32)
        break
      case 'response.output_text.done':
        check(textDone===undefined)
        trace.checkpoint='correction_code'
        textDone=correction(event.text)
        break
      case 'response.output_item.added':
      case 'response.output_item.done':
        if (event.item?.type==='reasoning') break
        check(!itemDone && event.item?.type==='message' && event.item.role==='assistant')
        if (event.type==='response.output_item.done') {
          itemDone=finalCode({status:'completed',output:[event.item]},trace)
        }
        break
      case 'response.content_part.added':
      case 'response.content_part.done':
        check(!partDone && event.part?.type==='output_text')
        if (event.type==='response.content_part.done') {
          trace.checkpoint='correction_code'
          partDone=correction(event.part.text)
        }
        break
      case 'response.created':
      case 'response.queued':
      case 'response.in_progress':
      case 'response.reasoning_text.delta':
      case 'response.reasoning_text.done':
      case 'response.reasoning_summary_part.added':
      case 'response.reasoning_summary_part.done':
      case 'response.reasoning_summary_text.delta':
      case 'response.reasoning_summary_text.done':
        break
      default:
        trace.checkpoint='unexpected_event'
        throw new Blocked('invalid_response')
    }
  }
  trace.checkpoint='missing_completion'
  check(result)
  trace.checkpoint='accepted'
  return result
}

export async function requestCorrection(options,fetcher=fetch,notify=()=>{}) {
  // Only known local labels and counters. Never copy a provider string, event name or exception.
  const trace={stage:'validation',checkpoint:'input',events:0,completed_event:false}
  try {
    const {accessToken,model,focus,context}=options
    check(typeof accessToken==='string' && /^[A-Za-z0-9._~+/-]{1,32768}={0,2}$/.test(accessToken)
      && !/^sk-/i.test(accessToken),'invalid_input')
    const body=await buildBody(model,focus,context)
    trace.checkpoint='transport'
    const response=await fetcher(endpoint,{
      method:'POST', body, redirect:'error', credentials:'omit', cache:'no-store',
      signal:AbortSignal.timeout(45_000),
      headers:{Authorization:'Bearer '+accessToken,'Content-Type':'application/json',Accept:'text/event-stream'},
    })
    trace.checkpoint='http_headers'
    if (response.status===429) throw new Blocked('quota_exceeded')
    if (response.status===503) throw new Blocked('usage_unavailable')
    check(response.status===200 && !response.redirected && response.body &&
      response.headers.get('content-type')?.split(';')[0].trim().toLowerCase()==='text/event-stream')
    // Read to EOF so a late quota failure or a torn frame cannot yield a proposal.
    trace.checkpoint='stream_read'
    const chunks=[]
    let bytes=0
    for await (const chunk of response.body) {
      bytes+=chunk.byteLength
      check(bytes<=1024*1024)
      chunks.push(chunk)
    }
    trace.checkpoint='encoding'
    return parseStream(new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks)),model,trace)
  } catch (e) {
    if (e instanceof Blocked) throw e
    throw new Blocked('invalid_response')
  } finally {
    // Diagnostics must never change a reviewed result or trigger another request.
    try { notify(Object.freeze({...trace})) } catch {}
  }
}

// Explicit fixture used only when the caller selects the offline transport.
export function offlineResponse(code) {
  const item={type:'message',role:'assistant',status:'completed',
    content:[{type:'output_text',text:correction(code)}]}
  const event={type:'response.completed',sequence_number:1,response:{
    status:'completed',store:false,error:null,incomplete_details:null,output:[item],
  }}
  return new Response('event: response.completed\ndata: '+JSON.stringify(event)+'\n\n',
    {headers:{'Content-Type':'text/event-stream'}})
}
