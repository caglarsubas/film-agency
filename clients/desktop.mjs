// A closed response schema, including the exact *synthetic* brief. Never forward raw Studio objects.
import { createHash } from 'node:crypto'
import { z } from 'zod'

const revision = z.enum(['v2', 'v3'])
const context_id = z.string().regex(/^[a-f0-9]{64}$/).length(64)
const correction = z.enum(['lock_wide','show_shoes','right_hand','ferry_direction','hold_line'])
const request_id = z.uuidv4().refine(id => id === id.toLowerCase())
const version = z.int().min(1).max(5)
export const proposalInput = z.strictObject({
  revision, context_id, base_version:z.int().min(0).max(4), correction, request_id,
})
const pending = {correction, version, status:z.literal('pending')}
const policy = {allowed:z.literal(false), requires_director:z.literal(true), native_inference:z.literal(false),
  paid_fallback:z.literal(false), submissions:z.literal(0), max_live_spend_usd:z.literal('0')}
const receipt = z.strictObject({...policy, ...pending, revision, context_id, request_id})
const rule = (id, title) => z.strictObject({id:z.literal(id), title:z.literal(title)})
const context = z.strictObject({
  ...policy, revision, context_id, synthetic:z.literal(true),
  project:z.literal('D01'), work:z.literal('D01-S04'), scene:z.literal('S04'), shot:z.literal('PILOT480'),
  brief:z.string().max(500).refine(text => createHash('sha256').update(text).digest('hex') ===
    'e0918a9d43536b4a819af1e51149381c569a9bdeafd24988f233a3df95e430ab'),
  rules:z.tuple([
    rule('1.1','Mekânsal süreklilik, göreli konumlar ve bakış yönü'),
    rule('1.3','Hareketin başlangıcı, gelişimi ve sonucu'),
    rule('1.5','Hız, yön ve fiziksel ivme'),
    rule('7.1','Görüş noktası ve kadraj'),
    rule('16.2','Çekim öncesi kabul'),
  ]),
  rule_count:z.literal(85), active_count:z.union([z.literal(68),z.literal(70)]),
  previous_reviews:z.array(z.strictObject({revision:z.enum(['v1','v2']),result:z.enum(['revise','checks_passed']),
    finding:z.literal('missing_gaze_and_exit').nullable()})).max(2),
  proposals_enabled:z.boolean(), proposal_version:z.int().min(0).max(5),
  proposals:z.array(z.strictObject(pending)).max(5),
}).refine(r => r.active_count === (r.revision === 'v3' ? 70 : 68) &&
  r.previous_reviews.every((p,i)=>p.revision === 'v' + (Number(r.revision.slice(1))-1-i)) &&
  r.proposals.length === r.proposal_version && r.proposals.every((p,i)=>p.version === r.proposal_version-i) &&
  new Set(r.proposals.map(p=>p.correction)).size === r.proposals.length)

function ensure(valid, code = 'INVALID_RESPONSE') {
  if (!valid) throw Object.assign(new Error(code), {code})
}

export async function desktopRequest(exchange, operation, args) {
  if (operation === 'desktop_context') {
    ensure(z.strictObject({}).safeParse(args).success, 'INVALID_INPUT')
    const read = context.safeParse(await exchange('/api/v1/desktop/context'))
    ensure(read.success)
    return read.data
  }
  const parsed = proposalInput.safeParse(args)
  ensure(operation === 'propose_correction' && parsed.success, 'INVALID_INPUT')
  const change = parsed.data
  const reply = receipt.safeParse(await exchange('/api/v1/desktop/proposals', change))
  ensure(reply.success && reply.data.version === change.base_version + 1 &&
    ['context_id','revision','request_id','correction'].every(k=>reply.data[k] === change[k]))
  return reply.data
}
