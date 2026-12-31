// A trusted local client supplies the scope from backend.pilot_quotes --scope and
// already connected MCP readers. This module never opens a connection or submits a job.
import {isDeepStrictEqual} from 'node:util'
import {validDraft} from './studio.mjs'

function check(value) {
  if (!value) throw new Error('Unverified pilot estimate')
}

function current({checked_at}) {
  const stamp = Date.parse(checked_at)
  const age = Date.now() - stamp
  check(Number.isFinite(stamp) && new Date(stamp).toISOString().replace('.000Z', '+00:00') === checked_at &&
    age >= 0 && age < 900000)
}

function successful(reply) {
  check(reply && !Object.hasOwn(reply, 'error') && (reply.isError === undefined || reply.isError === false))
}

function free(reply, variant) {
  successful(reply)
  const data = reply.structuredContent
  const {quote_ref} = data
  check(typeof quote_ref === 'string' && quote_ref.trim() &&
    isDeepStrictEqual(data, {cost:{credits:0, credits_exact:0}, quote_ref}))
  return {model:variant.model_id, request_sha256:variant.request_sha256, cost:{credits:0, credits_exact:0},
    quote_ref_present:true, error:false, changes:[]}
}

function estimate(reply, variant) {
  successful(reply)
  check(reply.content.length === 1 && reply.content[0].type === 'text' &&
    typeof reply.content[0].text === 'string' && reply.content[0].text.length <= 65536)
  const data = JSON.parse(reply.content[0].text)
  const {model,billing,tier,seconds,count,unitUsd,estimatedUsd} = data
  check(!Object.hasOwn(data,'error') && model === variant.model_id && billing === 'per_second' &&
    tier === '480p' && seconds === 5 && count === 1 &&
    [unitUsd,estimatedUsd].every(v=>typeof v === 'number' && v > 0 && v < 100000))
  // The host checks both decimals against its independently verified account rate.
  return {model,request_sha256:variant.request_sha256,billing,tier,seconds,count,reference_count:0,
    unitUsd:String(unitUsd),estimatedUsd:String(estimatedUsd)}
}

export async function readPilotEstimates(scope, draft, higgsfield, brioiPublic) {
  try {
    const {pilot_id,checked_at,access_sha256} = scope
    check(isDeepStrictEqual(scope, {pilot_id,checked_at,access_sha256}) &&
      typeof access_sha256 === 'string' && /^[0-9a-f]{64}$/.test(access_sha256) &&
      validDraft(draft) && draft.pilot_id === pilot_id)
    const [h,b] = structuredClone(draft.variants)
    current({checked_at})
    const hf = free(await higgsfield({name:'estimate_video_cost', arguments:h.request.payload}), h)
    current({checked_at})
    const price = estimate(await brioiPublic({name:'estimate_cost',
      arguments:{model:b.model_id,resolution:'480p',duration:5,count:1,reference_count:0}}), b)
    current({checked_at})
    return {pilot_id,checked_at,access_sha256,higgsfield:hf,brioi:price}
  } catch {
    throw new Error('Unverified pilot estimate')
  }
}
