// Single-use Pictal grant. The catalog path never starts a model turn.
import { createHash, randomBytes } from 'node:crypto'
import { createLocalJWKSet, jwtVerify } from 'jose'

const issuer = 'https://auth.openai.com'
const resource = 'https://api.openai.com/v1'
const requested = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
const random = () => randomBytes(32).toString('base64url')
const digest = (v,encoding) => createHash('sha256').update(v).digest(encoding)
const pending = new WeakSet()
export const timeout = 15 * 60_000
export const policy = Object.freeze({native_inference:false, paid_fallback:false,
  inference_calls:0, credit_limit:'unverified', max_live_spend_usd:'0'})
const clientID = id => typeof id === 'string' && id!=='dynamic_agent_client' && /^[\x21-\x7e]{1,256}$/.test(id)

class Stop extends Error {}
function requireCheck(ok, code) {
  if (!ok) throw new Stop(code)
}

export function makeAttempt(hostId, port, registration = null) {
  requireCheck(/^urn:uuid:[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i.test(hostId)
    && Number.isInteger(port) && port >= 1024 && port <= 65535, 'invalid_host')
  if (registration !== null) {
    requireCheck(clientID(registration.client_id) && /^[a-f0-9]{64}$/.test(registration.subject_hash), 'invalid_registration')
    registration = Object.freeze({...registration})
  }
  const state=random(), nonce=random(), verifier=random()
  const redirect = 'http://127.0.0.1:'+port+'/auth/callback'
  const query = new URLSearchParams({
    client_id:registration?.client_id ?? 'dynamic_agent_client',
    ...(registration ? {} : {agent_name_hint:'Pictal Studio'}),
    ext_agent_host_id:hostId, response_type:'code', redirect_uri:redirect, scope:requested,
    resource, state, nonce, code_challenge_method:'S256', code_challenge:digest(verifier,'base64url'),
  })
  const attempt = Object.freeze({state,nonce,verifier,redirect,registration,
    url:issuer+'/api/accounts/authorize?'+query, expires:Date.now()+timeout})
  pending.add(attempt)
  return attempt
}

async function readJSON(fetcher, stage, url, options={}) {
  const res = await fetcher(url,{method:'GET',...options,redirect:'error',
    credentials:'omit',signal:AbortSignal.timeout(15_000),cache:'no-store'})
  requireCheck(res.status===200 && !res.redirected, stage+'_'+res.status)
  const chunks=[]
  let size=0
  for await (const chunk of res.body) {
    size+=chunk.length
    requireCheck(size<=4*1024*1024,stage+'_too_large')
    chunks.push(chunk)
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'))
}

async function authorize(a, callbackURL, fetcher, saveRegistration, review) {
  requireCheck(pending.delete(a) && Date.now()<a.expires, 'attempt_expired')
  const cb=new URL(callbackURL)
  const q=cb.searchParams
  requireCheck(callbackURL.startsWith(a.redirect+'?') && cb.origin+cb.pathname===a.redirect &&
    !cb.hash && !cb.username && !cb.password && new Set(q.keys()).size===q.size &&
    q.get('state')===a.state && (!q.has('iss') || q.get('iss')===issuer), 'invalid_callback')
  requireCheck(!q.has('error'), 'consent_declined')
  const client=q.get('client_id') ?? a.registration?.client_id
  requireCheck(clientID(client) && (!a.registration || client===a.registration.client_id), 'client_mismatch')
  const code=q.get('code')
  requireCheck(code && code.length<=4096, 'missing_code')
  const token=await readJSON(fetcher,'token',issuer+'/api/accounts/oauth/token',{method:'POST',
    body:new URLSearchParams({grant_type:'authorization_code', client_id:client, code,
      code_verifier:a.verifier, redirect_uri:a.redirect, resource})})
  const scopes = new Set(typeof token.scope==='string' ? token.scope.split(' ') : [])
  requireCheck(token.token_type?.toLowerCase()==='bearer' && typeof token.access_token==='string'
    && token.access_token.length>0 && typeof token.id_token==='string', 'invalid_grant')
  const keys=await readJSON(fetcher,'jwks',issuer+'/.well-known/jwks.json')
  const {payload,protectedHeader}=await jwtVerify(token.id_token,createLocalJWKSet(keys),{
    issuer, audience:client, algorithms:['RS256'], requiredClaims:['sub','exp','iat','nonce'], maxTokenAge:'10m',
  })
  requireCheck(protectedHeader.kid && payload.nonce===a.nonce && typeof payload.sub==='string' && payload.sub &&
    (payload.azp===client || (payload.azp===undefined && (!Array.isArray(payload.aud) || payload.aud.length===1))),
    'identity_mismatch')
  const subject_hash=digest(payload.sub,'hex')
  requireCheck(!a.registration || subject_hash===a.registration.subject_hash,'account_changed')
  // Persist only the issued registration and an account binding. Discard all bearer material on exit.
  await saveRegistration({client_id:client,subject_hash})
  requireCheck(scopes.has('chatgpt.tokens.use.direct') && scopes.has('resource.invoke'), 'plan_permission_missing')
  const catalog=await readJSON(fetcher,'catalog',resource+'/models',{
    headers:{Authorization:'Bearer '+token.access_token}})
  requireCheck(Array.isArray(catalog.models),'invalid_catalog')
  const models=catalog.models.filter(m=>m.visibility==='list').map(({slug,display_name})=>{
    requireCheck(typeof slug==='string' && /^[a-zA-Z0-9._:-]{1,128}$/.test(slug) &&
      typeof display_name==='string' && display_name.length<=160 && display_name.trim() &&
      !/[\p{Cc}\p{Cf}]/u.test(display_name),'invalid_model')
    return {slug,display_name}
  })
  requireCheck(new Set(models.map(m=>m.slug)).size===models.length,'invalid_catalog')
  if (review) {
    // The browser and Studio never receive the bearer or the provider payload.
    const outcome = await review({accessToken:token.access_token,models})
    requireCheck(outcome?.status==='pending', 'review_blocked')
    return {state:'review_pending'}
  }
  return {...policy,plan_permission:'verified',catalog:models.length?'listed':'empty',models}
}

export async function finish(a, callbackURL, {fetcher=fetch,saveRegistration}) {
  try {
    return await authorize(a,callbackURL,fetcher,saveRegistration)
  } catch (err) {
    // Network exceptions and OAuth payloads may carry private details.
    throw new Error(err instanceof Stop ? err.message : 'check_failed')
  }
}

// Separate from the read-only catalog entry point. No first-time registration here.
export async function finishReview(a, callbackURL, {fetcher=fetch,review}) {
  try {
    requireCheck(a.registration && typeof review==='function','registration_required')
    return await authorize(a,callbackURL,fetcher,()=>{},review)
  } catch (err) {
    // Only fixed, non-sensitive outcomes may reach the terminal. No upstream payloads.
    const safe=['quota_exceeded','usage_unavailable','recheck_usage','check_app_limits']
    return {state:safe.includes(err?.message) ? err.message : 'review_blocked'}
  }
}
