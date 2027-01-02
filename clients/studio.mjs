// No arbitrary URLs, redirects, browser state or credentials. Both adapters share this transport.
import { createHash, randomUUID } from 'node:crypto'
import { request } from 'node:http'
import { isDeepStrictEqual } from 'node:util'

const session = randomUUID()
const slug = /^[a-z0-9][a-z0-9_-]{0,63}$/
const key = /^[0-9a-f]{64}$/
const scope = ['project', 'work', 'clip']
const problem = code => Object.assign(new Error(code), {code})
const requireInput = valid => { if (!valid) throw problem('INVALID_INPUT') }

// Match draft_pilot.request_bytes for the text fixture, preserving array order.
function digest(data) {
  const json = JSON.stringify(data, (_, value) =>
    value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.keys(value).sort().map(k => [k, value[k]]))
      : value)
  return createHash('sha256').update(json).digest('hex')
}

const draftTargets = [
  ['higgsfield', 'Seedance 2.5', 'unlimited', 'seedance_2_5', 'generate_video'],
  ['brioi', 'HappyWan', 'standard', 'happywan', 'POST /v1/videos'],
  ['loopling', 'Kling 4.5', 'text_or_frames', 'kling-4.5', 'POST /v1/video/generations'],
]

// Only the common synthetic text may vary in v1. Exact comparisons reject extra
// fields at every depth, including credentials, media URLs and paid fallbacks.
export function validDraft(data) {
  const prompt = data?.prompt
  if (typeof prompt !== 'string' || prompt.length > 40000 || !prompt.trim() || [...prompt].length > 20000 ||
      /[\u0000\ud800-\udfff]|:\/\/|\b(?:file|data|https?):/iu.test(prompt)) return false
  return isDeepStrictEqual(data, canonicalDraft(prompt))
}

export function canonicalDraft(prompt) {
  const variants = draftTargets.map(([provider, model, mode, model_id, operation], index) => {
    const unlimited = provider === 'higgsfield'
    const route = {provider, model, mode, height:480}
    const body = {model:model_id, prompt, duration:5, resolution:'480p', aspect_ratio:'16:9'}
    const payload = unlimited ? {params:{...body, count:1, use_unlim:true, use_credits:false,
      continue_usage_limit:false}} : body
    const request = {...route, transport:unlimited ? 'mcp' : 'rest', operation, payload}
    return {...route, take:index+1, model_id, model_id_source:unlimited ? 'historical' : 'local',
      request, request_sha256:digest(request), payload_sha256:digest(payload), allowed:false,
      estimate:unlimited ? '0' : '0.05', unit:unlimited ? 'included' : 'second',
      quote_version:'fixture-text-v1', live_estimate_usd:null, max_parallel:1, reference_kind:'text',
      blockers:['catalog_unverified', 'account_entitlement_unverified',
        unlimited ? 'unlimited_unverified' : 'pricing_unverified', 'spend_not_authorized']}
  })
  const expected = {view:'draft', version:1, synthetic:true, allowed:false, network:false,
    max_live_spend_usd:'0', auto_fallback:false, auto_retry:false, reference_kind:'text',
    prompt, seconds:5, aspect:'16:9', height:480, variants, live_estimate_usd:null, submissions:0,
    blockers:['pilot_panel_binding_required', 'live_status_and_preflight_required',
      'live_transport_disabled', 'generation_not_authorized']}
  return {...expected, pilot_id:digest(expected)}
}

const accessReasons = new Set(['unavailable', 'not_configured', 'unauthorized', 'invalid_response',
  'model_missing', 'model_unavailable', 'pilot_unsupported', 'public_price', 'account_only', 'account_rate',
  'price_unverified', 'unlimited_covered', 'unlimited_unverified', 'unlimited_unavailable'])

function validCheckTime(state, stamp) {
  if (state === 'unavailable') return stamp === null
  if (typeof stamp !== 'string' || stamp.length !== 25 || stamp.startsWith('0000')) return false
  const time = Date.parse(stamp)
  if (!Number.isFinite(time) || new Date(time).toISOString().slice(0,19) + '+00:00' !== stamp)
    return false
  const age = Date.now() - time
  return age >= 0 && state === (age >= 900000 ? 'stale' : 'fresh')
}

// A local read must not echo account details, arbitrary text or expired claims.
function validAccess(data) {
  if (typeof data?.pilot_id !== 'string' || !key.test(data.pilot_id) ||
      !Array.isArray(data.items) || data.items.length !== draftTargets.length) return false
  const {pilot_id, checked_at, state, items, cap_blocked} = data
  const limits = {}
  if (Object.hasOwn(data, 'cap_blocked')) {
    if (state !== 'fresh' || !Array.isArray(cap_blocked) || !cap_blocked.length ||
        !isDeepStrictEqual(cap_blocked, items.filter(row=>row?.price_scope === 'account_rate' &&
          cap_blocked.includes(row.provider)).map(row=>row.provider))) return false
    limits.cap_blocked = cap_blocked
  }
  if (!isDeepStrictEqual(data, {view:'access', version:1, pilot_id, checked_at, state, ...limits,
      allowed:false, network:false, max_live_spend_usd:'0', items})) return false
  if (!validCheckTime(state, checked_at)) return false
  return items.every((row, i) => {
    const [provider, model] = draftTargets[i]
    if (state !== 'fresh') return isDeepStrictEqual(row, {provider, model, allowed:false,
      access:'unverified', catalog:'unknown', price_usd:null, price_scope:'unknown', reason:'unavailable'})
    const {access, catalog, price_usd, reason} = row ?? {}
    if (!['verified','authenticated','unverified','denied'].includes(access) ||
        !['listed','unknown','missing'].includes(catalog) || !accessReasons.has(reason)) return false
    if (price_usd !== null && (typeof price_usd !== 'string' || catalog !== 'listed' ||
        !/^(?:0|[1-9]\d{0,4})(?:\.\d{1,12})?$/.test(price_usd) || Number(price_usd) <= 0)) return false
    if (reason === 'account_rate') {
      const matches = (provider === 'brioi' && access === 'verified') ||
        (provider === 'loopling' && access === 'authenticated')
      return matches && price_usd !== null && isDeepStrictEqual(row, {
        provider, model, access, catalog, price_usd, reason, price_scope:'account_rate', allowed:false})
    }
    if (provider === 'higgsfield') {
      if (!['verified','unverified'].includes(access) || price_usd !== null || (access === 'verified') !== (reason === 'unlimited_covered') ||
          (access === 'verified' && catalog !== 'listed')) return false
    } else if (reason.startsWith('unlimited_') || (provider === 'loopling' && access === 'verified')) return false
    if (provider === 'brioi') {
      const expected = price_usd ? 'public_price' : 'price_unverified'
      if (access === 'authenticated' || (access === 'verified') !== (reason === expected)) return false
    }
    if (provider === 'loopling' && ((reason === 'account_only' && (access !== 'authenticated' || !price_usd)) ||
        (access === 'authenticated' && ['not_configured','unauthorized'].includes(reason)))) return false
    return isDeepStrictEqual(row, {provider, model, access, catalog, price_usd, reason,
      price_scope:price_usd === null ? 'unknown' : 'public', allowed:false})
  })
}

// Preserve all 12 decimal places. Round each key's minimum up separately before summing cents.
const unitsPerCent = 10n ** 10n
function usdUnits(value) {
  if (typeof value !== 'string' || !/^(?:0|[1-9]\d{0,5})(?:\.\d{1,12})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole + fraction.padEnd(12, '0'))
}
function centsText(cents) {
  return String(cents / 100n) + '.' + String(cents % 100n).padStart(2, '0')
}

function validPreparation(data, draft) {
  const {state, checked_at, review, items, total_usd, headroom_usd} = data ?? {}
  if (!validDraft(draft) || !validCheckTime(state, checked_at) ||
      !['awaiting_human_review','unverified'].includes(review) ||
      !Array.isArray(items) || items.length !== draft.variants.length ||
      !isDeepStrictEqual(data, {view:'preparation', version:1, pilot_id:draft.pilot_id,
        work:'demo-D01-S04', plan:'PILOT480', revision:'v2', allowed:false, network:false,
        submissions:0, max_live_spend_usd:'0', state, checked_at, review, release:'unverified',
        items, total_usd, headroom_usd})) return false

  let total = 0n, headroom = 0n
  for (const [index, {provider, model, request_sha256}] of draft.variants.entries()) {
    const row = items[index]
    const {access, quote, price_usd, limit} = row ?? {}
    const expected = {provider, model, request_sha256, access:'unverified', quote:'unverified',
      price_usd:null, required_headroom_usd:null, limit:provider === 'higgsfield' ? 'not_applicable' : 'unverified'}
    if (state === 'fresh' && provider === 'higgsfield' && access === 'unlimited') {
      expected.access = access
      if (quote === 'zero_credit_quote') expected.quote = quote
    } else if (state === 'fresh' && provider !== 'higgsfield' &&
        access === (provider === 'brioi' ? 'model_list' : 'catalog_key')) {
      expected.access = access
      if (quote === 'account_rate' || (provider === 'brioi' && quote === 'public_estimate')) {
        const amount = usdUnits(price_usd)
        if (!amount || amount >= 100000n * 100n * unitsPerCent) return false
        const cents = (amount + unitsPerCent - 1n) / unitsPerCent
        total += amount
        headroom += cents
        expected.quote = quote
        expected.price_usd = price_usd
        expected.required_headroom_usd = centsText(cents)
        if (limit === 'insufficient') expected.limit = limit
      }
    }
    if (!isDeepStrictEqual(row, expected)) return false
  }
  if (items.some(row => row.quote === 'unverified')) return total_usd === null && headroom_usd === null
  return usdUnits(total_usd) === total && headroom_usd === centsText(headroom)
}

// A playback entry is bound to a single local copy. Never forward file paths,
// media URLs, receipt contents or an unrecognized provider slot to a client.
function validPilotVideos(data, rehearsal = false) {
  const {pilot_id, submission, items} = data ?? {}
  if (typeof pilot_id !== 'string' || !key.test(pilot_id) ||
      !['available','unavailable'].includes(submission) ||
      !Array.isArray(items) || items.length !== draftTargets.length ||
      !isDeepStrictEqual(data, {view:rehearsal ? 'rehearsal' : 'videos',
        ...(rehearsal ? {synthetic:true, network:false, submissions:0} : {}),
        version:1, pilot_id, allowed:false,
        work:'demo-D01-S04', plan:'PILOT480', revision:'v2', seconds:5, height:480,
        aspect:'16:9', submission, items})) return false
  const unavailable = submission === 'unavailable' || items.some(row => row?.state === 'unavailable')
  const seen = new Set()
  return items.every((row, i) => {
    const [provider, model] = draftTargets[i]
    const {state, media} = row ?? {}
    if (!isDeepStrictEqual(row, {provider, model, take:'T0'+(i+1), state, media})) return false
    if (rehearsal && (unavailable || state !== 'ready' || !media?.link ||
        media.width !== 854 || media.height !== 480 || media.frames !== 120 || media.fps !== 24)) return false
    if (unavailable) return state === 'unavailable' && media === null
    if (state !== 'ready') return ['empty','pending','invalid'].includes(state) && media === null
    const {key:pin, width, height, frames, fps} = media ?? {}
    if (typeof pin !== 'string' || !key.test(pin) || seen.has(pin)) return false
    seen.add(pin)
    const expected = {key:pin, width, height, frames, fps}
    if (Object.hasOwn(media, 'link')) {
      const {prompt_sha256, request_sha256} = media.link ?? {}
      if (typeof prompt_sha256 !== 'string' || !key.test(prompt_sha256) ||
          typeof request_sha256 !== 'string' || !key.test(request_sha256)) return false
      expected.link = {source:'offline_result', prompt_sha256, request_sha256}
    }
    return isDeepStrictEqual(media, expected) &&
      Number.isInteger(width) && width >= 848 && width <= 860 && height === 480 &&
      Number.isFinite(fps) && fps >= 1 && fps <= 240 &&
      Number.isInteger(frames) && frames >= 1 && frames <= 1201 &&
      Math.abs(frames - 5 * fps) <= Math.min(1, 0.05 * fps)
  })
}

// Local report only. Provider jobs, paths, prompt text and original download
// references stay outside both clients, including inside a suggested match.
function validContinuity(data, window) {
  const {scope,check,frames,length,fps,guide_frames,inventory,target_frames,decision} = data ?? {}
  const integer = n => Number.isSafeInteger(n) && n >= 0
  const marks = (list,limit) => Array.isArray(list) && list.length >= 2 && list.length <= 6 &&
    list.every((n,i) => integer(n) && n < limit && (!i || n > list[i-1]))
  const checks = ['set_change','coverage','action','inventory','blocking','set_marking','handoff','occlusion',
    'timing','wardrobe','cut_pose','expression','eyeline','duration','framing','gesture','release',
    'reflection','reaction','contact']
  if (!['source','proposed','edit','limited','review'].includes(scope) || !checks.includes(check) ||
      !integer(length) || !marks(frames,length) || !Number.isFinite(fps) || fps <= 0 || fps > 1000 ||
      (scope === 'edit' && !guide_frames) ||
      (guide_frames !== undefined && (!window || !marks(guide_frames,Number.MAX_SAFE_INTEGER) ||
        !guide_frames.some(n => n >= window.start && n < window.stop))) ||
      (inventory !== undefined) !== (check === 'inventory') ||
      (target_frames !== undefined) !== (check === 'duration')) return false
  if (check === 'inventory') {
    const {expected,opening,closing} = inventory ?? {}
    if (scope !== 'source' || ![expected,opening,closing].every(n => integer(n) && n <= 512) ||
        !expected || !opening || closing > opening || (opening === expected && closing === expected-1) ||
        !isDeepStrictEqual(inventory,{expected,opening,closing})) return false
  }
  if (check === 'duration' && (scope !== 'source' || !integer(target_frames) ||
      target_frames <= length || target_frames > 10000000)) return false
  if (decision !== undefined) {
    const {number,status,recorded_at} = decision ?? {}
    if (scope !== 'review' || status !== 'accepted' || !integer(number) || !number || number>999999 ||
        !integer(recorded_at) || !recorded_at || recorded_at>=253402300800 ||
        !isDeepStrictEqual(decision,{number,status,recorded_at})) return false
  }
  return isDeepStrictEqual(data,{scope,check,frames,length,fps,...(decision ? {decision} : {}),...(guide_frames ? {guide_frames} : {}),
    ...(inventory ? {inventory} : {}),...(target_frames ? {target_frames} : {})})
}

function validCollection(data) {
  const {checked_at, providers, items} = data ?? {}
  const count = n => Number.isSafeInteger(n) && n >= 0
  if (!count(checked_at) || !Array.isArray(providers) || !Array.isArray(items) ||
      !isDeepStrictEqual(data, {allowed:false, checked_at, providers, items})) return false
  if (!checked_at) return !providers.length && !items.length
  const sources = new Set(draftTargets.map(([provider]) => provider))
  const states = ['complete','partial','known_only','not_configured','unauthorized','unavailable','unsupported']
  const seenProviders = new Set()
  for (const row of providers) {
    const {provider, status, seen, archived, failed} = row ?? {}
    if (!sources.has(provider) || seenProviders.has(provider) || !states.includes(status) ||
        ![seen,archived,failed].every(count) ||
        !isDeepStrictEqual(row, {provider, status, seen, archived, failed})) return false
    seenProviders.add(provider)
  }
  if (sources.size !== seenProviders.size) return false
  const code = value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,32}$/.test(value)
  const local = value => typeof value === 'string' && slug.test(value)
  const ids = new Set()
  const notes = new Map([
    ['layer',['alternate','historical']], ['photo_insert',['alternate','historical']],
    ['derived',['historical']], ['discarded',['rehearsal','historical']],
    ['failed_rehearsal',['rehearsal']],
    ['changes_requested',['rehearsal']], ['count_mismatch',['rehearsal']], ['action_mismatch',['project_only']]
  ])
  const audited = ['shared','edit_source','alternate']
  const reasons = {linked:['exact_job','catalog','reference','historical','rehearsal','voice_test','archive_record',...audited],
    review:['prompt_only','conflict','no_match','missing_shot','visual_candidate','project_only','other_project']}
  return items.every(item => {
    const {id, provider, model, created, status, reason, project, work, clip, plan, take, candidates, playable, plans, window, archive_plans, archive_scope, match_note, continuity} = item ?? {}
    if (match_note !== undefined && !notes.get(match_note)?.includes(reason)) return false
    if (continuity !== undefined && (!match_note || status !== 'linked' || !playable ||
        !validContinuity(continuity,window))) return false
    const reviewed = audited.includes(reason)
    const historical = reason === 'historical'
    const outside = reason === 'archive_record'
    const rehearsal = outside || ['rehearsal','voice_test'].includes(reason)
    if ((outside || match_note === 'failed_rehearsal' || archive_scope !== undefined) && (!rehearsal || !code(archive_scope))) return false
    if (rehearsal && (!Array.isArray(archive_plans) || !archive_plans.length || archive_plans.length > 32 ||
        !archive_plans.every(code) || new Set(archive_plans).size !== archive_plans.length)) return false
    if ((historical || rehearsal) && ((outside ? project !== null : !project) || work !== null || clip !== null || plan !== null ||
        take !== null || !playable || candidates?.length !== 0)) return false
    if (historical) {
      const {edit,start,stop,fps} = window ?? {}
      if (!local(edit) || !count(start) || !count(stop) || start >= stop ||
          !Number.isFinite(fps) || fps <= 0 || fps > 1000 ||
          !isDeepStrictEqual(window,{edit,start,stop,fps})) return false
    }
    if (reviewed && (!Array.isArray(plans) || !plans.length || plans.length > 32 ||
        !plans.every(code) || new Set(plans).size !== plans.length ||
        (reason === 'shared' && plans.length < 2) || plan !== (plans.length === 1 ? plans[0] : null) ||
        take !== null || !clip || !playable || candidates?.length !== 0)) return false
    if (typeof id !== 'string' || !/^result-[a-f0-9]{24}$/.test(id) || ids.has(id) ||
        !sources.has(provider) || !count(created) || typeof playable !== 'boolean' ||
        typeof model !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,79}$/.test(model) ||
        /[0-9a-f]{12}|www\.|\.[a-z]{2,}\b/i.test(model) ||
        !['linked','review'].includes(status) || !reasons[status].includes(reason) ||
        ![project,work,clip].every(v => v === null || local(v)) ||
        ![plan,take].every(v => v === null || code(v)) ||
        (status === 'linked' && !historical && !rehearsal && !(project && work && (plan || reviewed))) ||
        (status === 'review' && (plan !== null || take !== null)) ||
        (reason === 'visual_candidate' && !(project && work && candidates?.length)) ||
        (reason === 'project_only' && (!project || candidates?.length)) ||
        (reason === 'other_project' && (project || work || clip || candidates?.length)) ||
        !Array.isArray(candidates) ||
        !isDeepStrictEqual(item, {id, provider, model, created, status, reason, project, work, clip, plan, take,
          candidates, playable, ...(reviewed ? {plans} : {}), ...(historical ? {window} : {}),
          ...(rehearsal ? {archive_plans} : {}), ...(archive_scope ? {archive_scope} : {}),
          ...(match_note ? {match_note} : {}), ...(continuity ? {continuity} : {})})) return false
    ids.add(id)
    return candidates.every(row => {
      const {project, work, plan} = row ?? {}
      return local(project) && local(work) && code(plan) && isDeepStrictEqual(row, {project, work, plan})
    })
  })
}

function exchange(path, body) {
  const port = process.env.PICTAL_PORT ?? '8777'
  requireInput(/^[1-9]\d{0,4}$/.test(port) && Number(port) <= 65535)
  const payload = body ? Buffer.from(JSON.stringify(body)) : null
  if (payload) requireInput(payload.length <= 65536)
  return new Promise((resolve, reject) => {
    const headers = {'X-Session-Id':session, Accept:'application/json'}
    if (payload) Object.assign(headers, {'Content-Type':'application/json', 'Content-Length':payload.length})
    const req = request({hostname:'127.0.0.1', port:Number(port), path, agent:false,
      method:payload ? 'POST' : 'GET', headers, signal:AbortSignal.timeout(120000)}, res => {
      const status = res.statusCode
      const error = {403:'WRITE_DISABLED', 404:'NOT_FOUND', 409:'CONFLICT', 422:'INVALID_INPUT', 503:'OFFLINE'}[status]
      if (status !== 200 || !/^application\/json(?:;|$)/i.test(res.headers['content-type'] ?? '')) {
        reject(problem(error ?? 'INVALID_RESPONSE'))
        res.destroy()
        return
      }
      const chunks = []
      let bytes = 0
      res.on('data', chunk => {
        bytes += chunk.length
        if (bytes > 8 * 1024 * 1024) {
          reject(problem('INVALID_RESPONSE'))
          res.destroy()
        } else chunks.push(chunk)
      })
      res.on('error', () => reject(problem('OFFLINE')))
      res.on('end', () => {
        try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))) }
        catch { reject(problem('INVALID_RESPONSE')) }
      })
    })
    req.on('error', err => reject(problem(err.name === 'AbortError' ? 'TIMEOUT' : 'OFFLINE')))
    req.end(payload)
  })
}

// Local review worker only. No selector, write body or MCP registration.
export function readNativeReview() {
  return exchange('/api/v1/desktop/review')
}

export async function callStudio(operation, args = {}) {
  requireInput(args && typeof args === 'object' && !Array.isArray(args))
  const {project, work, clip, review_key, ...fields} = args
  const check = (allowed, required = allowed) => {
    requireInput(Object.keys(args).every(k => allowed.includes(k)) && required.every(k => Object.hasOwn(args,k)))
    for (const field of scope) {
      if (Object.hasOwn(args, field)) requireInput(typeof args[field] === 'string' && slug.test(args[field]))
    }
    if (Object.hasOwn(args, 'review_key')) requireInput(typeof review_key === 'string' && key.test(review_key))
  }
  const query = () => Object.keys(args).length ? '?' + new URLSearchParams(args) : ''
  const base = '/api/library/' + project + '/' + work + '/clips/' + clip
  let data
  switch (operation) {
    case 'desktop_context':
    case 'propose_correction': {
      const { desktopRequest } = await import('./desktop.mjs')
      return desktopRequest(exchange, operation, args)
    }
    case 'productions':
      check([])
      data = await exchange('/api/v1/productions')
      break
    case 'shot_checks':
      check(scope, [])
      requireInput((!work || project) && (!clip || work))
      data = await exchange('/api/v1/shot-checks' + query())
      break
    case 'shot_detail':
      check([...scope, 'review_key'])
      data = await exchange(base + '/storyboard/preflight?review_key=' + review_key)
      if (data?.review_key !== review_key || data.panel !== 'unchecked' || !Array.isArray(data.shots))
        throw problem('INVALID_RESPONSE')
      break
    case 'repair_plans': {
      const {repairQuery,validRepairs} = await import('./repairs.mjs')
      requireInput(repairQuery.safeParse(args).success)
      data = await exchange('/api/v1/repair-plans' + query())
      if (!validRepairs(data,args)) throw problem('INVALID_RESPONSE')
      return data
    }
    case 'record_repair': {
      const {repairInput,validRepairReceipt} = await import('./repairs.mjs')
      const request = repairInput.safeParse(args)
      requireInput(request.success)
      data = await exchange('/api/v1/repair-plans', request.data)
      if (!validRepairReceipt(data,request.data)) throw problem('INVALID_RESPONSE')
      return data
    }
    case 'comparisons':
      check(['project','work'])
      data = await exchange('/api/v1/comparisons' + query())
      break
    case 'takes':
      check(['project','work','provider','offset','limit'], ['project','work'])
      if ('provider' in args) requireInput(['higgsfield','brioi','loopling'].includes(args.provider))
      if ('offset' in args) requireInput(Number.isSafeInteger(args.offset) && args.offset >= 0)
      if ('limit' in args) requireInput(Number.isInteger(args.limit) && args.limit >= 1 && args.limit <= 100)
      data = await exchange('/api/v1/takes' + query())
      break
    case 'collected':
      check([])
      data = await exchange('/api/collected')
      if (!validCollection(data)) throw problem('INVALID_RESPONSE')
      return data
    case 'pilot_rehearsal':
    case 'pilot_videos': {
      const rehearsal = operation === 'pilot_rehearsal'
      check([])
      data = await exchange(rehearsal ? '/api/pilot/rehearsal' : '/api/pilot/videos')
      if (!validPilotVideos(data, rehearsal)) throw problem('INVALID_RESPONSE')
      if (data.items.some(row => row.media?.link)) {
        const draft = await exchange('/api/routes?view=draft')
        if (!validDraft(draft) || draft.pilot_id !== data.pilot_id) throw problem('INVALID_RESPONSE')
        const promptHash = createHash('sha256').update(draft.prompt, 'utf8').digest('hex')
        for (const [index, row] of data.items.entries()) {
          // Both lists have already been checked against the same ordered provider/model/take set.
          const link = row.media?.link
          if (link && (link.prompt_sha256 !== promptHash || link.request_sha256 !== draft.variants[index].request_sha256))
            throw problem('INVALID_RESPONSE')
        }
      }
      return data
    }
    case 'routes': {
      check(['view'], [])
      if ('view' in args) requireInput(['pilot','draft','access','preparation'].includes(args.view))
      const result = await exchange('/api/routes' + query())
      if (args.view === 'preparation') {
        const draft = await exchange('/api/routes?view=draft')
        if (!validPreparation(result, draft)) throw problem('INVALID_RESPONSE')
        return result
      }
      if (args.view === 'access') {
        if (!validAccess(result)) throw problem('INVALID_RESPONSE')
        // Verify any current account claims against the exact local draft, including its prompt.
        if (result.state === 'fresh') {
          const pilot = await exchange('/api/routes?view=draft')
          if (!validDraft(pilot) || result.pilot_id !== pilot.pilot_id || !validAccess(result))
            throw problem('INVALID_RESPONSE')
        }
        return result
      }
      if (args.view === 'draft') {
        if (!validDraft(result)) throw problem('INVALID_RESPONSE')
        return result
      }
      const items = args.view ? result?.items : result
      if (!Array.isArray(items) || items.some(r => r?.allowed !== false)) throw problem('INVALID_RESPONSE')
      if (!args.view) return {allowed:false, items}
      if (result.version !== 1 || result.view !== 'pilot' || result.allowed !== false || result.network !== false ||
          result.max_live_spend_usd !== '0' || result.aligned_references_verified !== false ||
          !Array.isArray(result.blockers) || !result.blockers.length || items.length !== 5 ||
          items.some(r => !['offline_fixture', 'unavailable'].includes(r.status) ||
            (r.status === 'offline_fixture' && r.reference_source !== 'mock')))
        throw problem('INVALID_RESPONSE')
      return result
    }
    case 'rules': {
      check(['id'], [])
      if ('id' in args) requireInput(typeof args.id === 'string' && /^[1-9]\d*\.[1-9]\d*$/.test(args.id))
      const items = await exchange('/api/rules')
      if (!Array.isArray(items)) throw problem('INVALID_RESPONSE')
      const selected = args.id ? items.filter(r => r.id === args.id) : items
      if (args.id && !selected.length) throw problem('NOT_FOUND')
      return {allowed:false, items:selected}
    }
    case 'save_brief':
    case 'add_finding': {
      const brief = operation === 'save_brief'
      const required = [...scope, 'review_key', 'request_id', ...(brief
        ? ['frame','base_version','intent','entry','exit','camera','lighting','continuity']
        : ['cut_frame','severity','owner','observation'])]
      check(brief ? [...required,'take_id','take_key'] : required, required)
      data = await exchange(base + (brief ? '/storyboard' : '/continuity'), {review_key, ...fields})
      if (data?.allowed !== false || data.request_id !== fields.request_id ||
          (brief ? data.review_key !== review_key || data.frame !== fields.frame || data.version !== fields.base_version + 1
                 : data.cut_frame !== fields.cut_frame || data.status !== 'open')) throw problem('INVALID_RESPONSE')
      return {allowed:false, request_id:data.request_id, ...(brief
        ? {frame:data.frame, version:data.version} : {cut_frame:data.cut_frame, status:data.status})}
    }
    default: throw problem('INVALID_INPUT')
  }
  if (data?.allowed !== false) throw problem('INVALID_RESPONSE')
  if (operation !== 'shot_detail') {
    const collection = ['productions','shot_checks'].includes(operation) ? 'projects' : 'items'
    if (data.version !== 1 || !Array.isArray(data[collection])) throw problem('INVALID_RESPONSE')
  }
  return data
}
