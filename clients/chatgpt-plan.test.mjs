import assert from 'node:assert/strict'
import { createHash, randomUUID } from 'node:crypto'
import { after, test } from 'node:test'
import { exportJWK, generateKeyPair, SignJWT } from 'jose'

const auth = 'https://auth.openai.com'
const resource = 'https://api.openai.com/v1'
const token = auth + '/api/accounts/oauth/token'
const jwks = auth + '/.well-known/jwks.json'
const models = resource + '/models'
const host = 'urn:uuid:' + randomUUID()
const scope = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
const client = 'oaiapp_test'
const subject = randomUUID()
const hash = (value, encoding) => createHash('sha256').update(value).digest(encoding)
const registration = {client_id:client, subject_hash:hash(subject,'hex')}
const listed = [{slug:'test-z',display_name:'Test Z'}, {slug:'test-a',display_name:'Test A'}]
const {privateKey, publicKey} = await generateKeyPair('RS256')
const key = {...await exportJWK(publicKey), kid:'fixture', use:'sig', alg:'RS256'}

// Every endpoint, token and identity is simulated. Trap accidental unmocked requests too.
const outgoing = []
const originalFetch = globalThis.fetch
globalThis.fetch = async url => { outgoing.push(String(url)); throw Error('unexpected network request') }
after(() => {
  globalThis.fetch = originalFetch
  assert.equal(outgoing.length,0)
})
const { finish, makeAttempt } = await import('./chatgpt-plan.mjs')

function scenario({saved=null, claims={}, grant=scope, redirectAt, status=200, invalidSignature=false, catalog}={}) {
  const attempt = makeAttempt(host, 15151, saved)
  const code = randomUUID()
  const access = randomUUID()
  const callback = new URL(attempt.redirect)
  callback.search = new URLSearchParams({code, state:attempt.state, client_id:client, scope})
  const calls = []
  const writes = []
  const fetcher = async (url, init={}) => {
    const request = new Request(url, init)
    calls.push(request)
    if (request.url === redirectAt) return Response.redirect('https://elsewhere.invalid/',307)
    if (request.url === token) {
      const now = Math.floor(Date.now()/1000)
      let id = await new SignJWT({sub:subject, iss:auth, aud:client, nonce:attempt.nonce,
        iat:now, exp:now+300, ...claims}).setProtectedHeader({alg:'RS256',kid:key.kid}).sign(privateKey)
      if (invalidSignature) {
        const prefix = id.slice(0,id.lastIndexOf('.')+1)
        id = prefix + Buffer.alloc(256).toString('base64url')
      }
      return Response.json({access_token:access,id_token:id,token_type:'Bearer',
        refresh_token:randomUUID(),expires_in:300,scope:grant})
    }
    if (request.url === jwks) return Response.json({keys:[key]})
    if (request.url === models) {
      if (status !== 200) return Response.json({error:{message:access}}, {status})
      return Response.json({models:catalog ?? [
        {...listed[0],visibility:'list',private_metadata:access},
        {slug:'test-hidden',display_name:'Hidden',visibility:'hide'},
        {...listed[1],visibility:'list'},
      ]})
    }
    throw Error('unexpected endpoint')
  }
  const run = () => finish(attempt, callback.href, {fetcher, saveRegistration:r=>writes.push(r)})
  const paths = () => calls.map(c=>c.url)
  return {attempt, callback, code, access, calls, paths, writes, run}
}

test('Pictal requests consent on loopback with fresh PKCE and a stable host', () => {
  const {attempt:a} = scenario()
  const url = new URL(a.url)
  const fields = url.searchParams
  assert.equal(url.origin + url.pathname, auth + '/api/accounts/authorize')
  assert.equal(fields.get('client_id'),'dynamic_agent_client')
  assert.equal(fields.get('agent_name_hint'),'Pictal Studio')
  assert.equal(fields.get('ext_agent_host_id'),host)
  assert.equal(fields.get('redirect_uri'),a.redirect)
  assert.equal(new URL(a.redirect).origin, 'http://127.0.0.1:15151')
  assert.equal(fields.get('resource'),resource)
  assert.deepEqual(new Set(fields.get('scope').split(' ')),new Set(scope.split(' ')))
  assert.equal(fields.get('state'),a.state)
  assert.equal(fields.get('nonce'),a.nonce)
  assert.equal(fields.get('code_challenge_method'),'S256')
  assert.equal(fields.get('code_challenge'),hash(a.verifier,'base64url'))
  assert.ok(!a.url.includes(a.verifier))
  const b = makeAttempt(host,15152,registration)
  for (const field of ['state','nonce','verifier']) assert.notEqual(a[field],b[field])
  assert.throws(()=>makeAttempt(host,15152,{...registration,client_id:'dynamic_agent_client'}))
  const issued=makeAttempt(host,15152,{...registration,client_id:'opaque-123'})
  assert.equal(new URL(issued.url).searchParams.get('client_id'),'opaque-123')
  const returning = new URL(b.url).searchParams
  assert.equal(returning.get('client_id'),client)
  assert.equal(returning.get('ext_agent_host_id'),host)
  assert.equal(returning.has('agent_name_hint'),false)
})

test('verified catalog preserves visible order and discloses no tokens or hidden metadata', async () => {
  const s = scenario()
  const result = await s.run()
  assert.deepEqual(result.models,listed)
  assert.equal(result.native_inference,false)
  assert.equal(result.paid_fallback,false)
  assert.equal(result.inference_calls,0)
  assert.equal(result.max_live_spend_usd,'0')
  assert.equal(result.credit_limit,'unverified')
  assert.deepEqual(s.writes,[registration])
  for (const secret of [subject,s.code,s.access,s.attempt.verifier,s.attempt.state,s.attempt.nonce]) {
    assert.ok(!JSON.stringify(result).includes(secret))
  }
  assert.deepEqual(s.paths(),[token,jwks,models])
  assert.deepEqual(s.calls.map(c=>c.method),['POST','GET','GET'])
  assert.ok(s.calls.every(c=>c.redirect==='error'))
  const form = new URLSearchParams(await s.calls[0].text())
  assert.deepEqual(Object.fromEntries(form),{client_id:client,grant_type:'authorization_code',
    code:s.code,code_verifier:s.attempt.verifier,redirect_uri:s.attempt.redirect,resource})
  assert.deepEqual(s.calls.map(c=>c.headers.get('Authorization')),[null,null,'Bearer '+s.access])
  await assert.rejects(s.run())
  assert.deepEqual(s.paths(),[token,jwks,models])
})

test('stale, duplicated, denied and mismatched callbacks stop before token exchange', async () => {
  for (const change of [
    url=>url.searchParams.set('state',makeAttempt(host,15151).state),
    url=>url.searchParams.append('state',url.searchParams.get('state')),
    url=>url.searchParams.set('error','access_denied'),
    url=>url.searchParams.set('client_id','oaiapp_other'),
    url=>url.searchParams.set('client_id','dynamic_agent_client'),
    url=>url.searchParams.set('iss','https://elsewhere.invalid'),
    url=>{ url.hostname='localhost' },
    url=>{ url.port='15152' },
  ]) {
    const s = scenario({saved:registration})
    change(s.callback)
    await assert.rejects(s.run())
    assert.deepEqual(s.paths(),[])
    assert.deepEqual(s.writes,[])
  }
})

test('expired sign-in never contacts the token endpoint', async t => {
  const s = scenario()
  t.mock.method(Date,'now',()=>s.attempt.expires+1)
  await assert.rejects(s.run(),/attempt_expired/)
  assert.deepEqual(s.paths(),[])
})

test('hidden-only catalogs confer no model access and invalid visible entries fail closed', async () => {
  const entry = {...listed[0],visibility:'list'}
  const hidden = scenario({catalog:[{...entry,visibility:'hide'}]})
  const result = await hidden.run()
  assert.deepEqual(result.models,[])
  assert.equal(result.catalog,'empty')
  assert.equal(result.native_inference,false)
  for (const catalog of [[entry,entry],[{...entry,display_name:'Bad\nName'}],[{...entry,slug:'bad/path'}]]) {
    const s = scenario({catalog})
    await assert.rejects(s.run())
    assert.deepEqual(s.paths(),[token,jwks,models])
  }
})

test('registration requires an issued client ID and reauthorization preserves the saved identity',async () => {
  const first = scenario()
  first.callback.searchParams.delete('client_id')
  await assert.rejects(first.run())
  assert.deepEqual(first.paths(),[])
  const returning = scenario({saved:registration})
  returning.callback.searchParams.delete('client_id')
  assert.deepEqual((await returning.run()).models,listed)
  assert.deepEqual(returning.paths(),[token,jwks,models])
})

test('callback scope cannot grant plan use and mismatched signed claims cannot list models',async () => {
  for (const options of [
    {grant:'openid profile email offline_access resource.invoke'},
    {grant:'openid profile email offline_access chatgpt.tokens.use.direct'},
    {invalidSignature:true},
    {claims:{nonce:randomUUID()}}, {claims:{aud:'oaiapp_other'}},
    {claims:{azp:'oaiapp_other'}}, {claims:{aud:[client,'oaiapp_other']}},
    {claims:{iss:'https://elsewhere.invalid'}}, {claims:{exp:1}},
    {claims:{sub:randomUUID()},saved:registration},
  ]) {
    const s = scenario(options)
    await assert.rejects(s.run())
    assert.ok(s.paths().includes(token))
    assert.ok(s.paths().every(url=>url===token || url===jwks))
    assert.deepEqual(s.writes,options.grant ? [registration] : [])
  }
})

test('redirects, denial and quota errors never cause a retry, paid fallback or inference',async () => {
  for (const [i,redirectAt] of [token,jwks,models].entries()) {
    const s = scenario({redirectAt})
    await assert.rejects(s.run())
    assert.deepEqual(s.paths(),[token,jwks,models].slice(0,i+1))
    assert.ok(s.calls.every(c=>c.redirect==='error'))
  }
  for (const status of [401,403,429,503]) {
    const s = scenario({status})
    await assert.rejects(s.run(), e=>!String(e).includes(s.access))
    assert.deepEqual(s.paths(),[token,jwks,models])
  }
})

const {listen,store,status} = await import('./chatgpt-catalog.mjs')
const {mkdtempSync,rmSync,readdirSync,readFileSync,statSync,chmodSync,symlinkSync} = await import('node:fs')
const {join} = await import('node:path')
const {tmpdir} = await import('node:os')

function temp(t) {
  const home=mkdtempSync(join(tmpdir(),'pictal-identity-'))
  t.after(()=>rmSync(home,{recursive:true,force:true}))
  return {home,dir:join(home,'FilmAgencyData','chatgpt-plan')}
}

function local(url) {
  assert.equal(new URL(url).hostname,'127.0.0.1')
  return originalFetch(url,{redirect:'manual'})
}

test('loopback callback checks browser state, returns a clean redirect and saves no tokens',async t=>{
  const {home,dir}=temp(t)
  let nonce
  const secret=randomUUID()
  const calls=[]
  const run=await listen(store(home),async (url,init)=>{
    calls.push(url)
    if (url===token) {
      assert.equal(init.body.get('code'),secret)
      const now=Math.floor(Date.now()/1000)
      const id=await new SignJWT({sub:subject,iss:auth,aud:client,nonce,iat:now,exp:now+100})
        .setProtectedHeader({alg:'RS256',kid:key.kid}).sign(privateKey)
      return Response.json({id_token:id,scope,access_token:secret,token_type:'Bearer',refresh_token:secret})
    }
    if (url===jwks) return Response.json({keys:[key]})
    if (url===models) return Response.json({models:[{visibility:'list',...listed[0],display_name:'Test Z <script>',unused:secret}]})
    throw Error('unexpected request')
  })
  t.after(run.stop)
  const start=await local(run.url)
  assert.equal(start.status,303)
  const authURL=new URL(start.headers.get('location'))
  assert.equal(authURL.origin,auth)
  assert.equal((await local(run.url)).status,404)
  const q=authURL.searchParams
  nonce=q.get('nonce')
  const callback=q.get('redirect_uri')
  assert.equal((await local(callback+'?code=bad&state=wrong')).status,404)
  assert.equal(calls.length,0)
  const url=callback+'?'+new URLSearchParams({code:secret,client_id:client,state:q.get('state')})
  const response=await local(url)
  assert.equal(response.status,303)
  const result=response.headers.get('location')
  assert.equal(new URL(result).search,'')
  assert.equal((await local(url)).status,404)
  const receipt=await local(result)
  assert.equal(receipt.headers.get('cache-control'),'no-store')
  const text=await receipt.text()
  assert.match(text,/Test Z &lt;script&gt;/)
  assert.ok(!text.includes('<script>'))
  assert.ok(receipt.headers.get('content-security-policy').includes("default-src 'none'"))
  assert.match(text,/Native inference is off/)
  assert.match(text,/App credit limit unverified/)
  assert.ok(!text.includes(secret))
  assert.deepEqual(calls,[token,jwks,models])
  const report=JSON.parse(readFileSync(join(dir,'catalog-check.json')))
  assert.equal(report.state,'checked')
  assert.deepEqual(status(home),{...report,historical:true})
  assert.equal(report.native_inference,false)
  assert.equal(report.credit_limit,'unverified')
  assert.equal(store(home).host,q.get('ext_agent_host_id'))
  assert.deepEqual(store(home).registration,registration)
  for (const file of readdirSync(dir)) {
    const contents=readFileSync(join(dir,file),'utf8')
    assert.equal(statSync(join(dir,file)).mode & 0o777,0o600)
    for (const s of [secret,subject,nonce,q.get('state')]) assert.ok(!contents.includes(s))
  }
})

test('denying sign-in ends the attempt without registering or contacting any endpoint',async t=>{
  const {home,dir}=temp(t)
  const run=await listen(store(home))
  t.after(run.stop)
  const authURL=new URL((await local(run.url)).headers.get('location'))
  const q=authURL.searchParams
  const res=await local(q.get('redirect_uri')+'?error=access_denied&state='+q.get('state'))
  assert.equal(res.status,303)
  assert.equal(JSON.parse(readFileSync(join(dir,'catalog-check.json'))).state,'consent_declined')
  assert.equal(store(home).registration,null)
})

test('registration cannot be silently changed or read from an insecure location',t=>{
  const {home,dir}=temp(t)
  const localStore=store(home)
  localStore.saveRegistration(registration)
  assert.throws(()=>localStore.saveRegistration({...registration,client_id:'oaiapp_other'}))
  chmodSync(dir,0o755)
  assert.throws(()=>store(home))
  chmodSync(dir,0o700)
  const next=temp(t)
  symlinkSync(dir,join(next.home,'FilmAgencyData'))
  assert.throws(()=>store(next.home))
})

test('catalog status is offline, expires waiting sessions and suppresses corrupted data', t=>{
  const {home}=temp(t)
  assert.equal(status(home).state,'no_record')
  const record=store(home)
  record.saveReport({state:'waiting_for_consent'})
  assert.equal(status(home).state,'waiting_for_consent')
  record.saveReport({state:'waiting_for_consent',checked_at:'2020-01-01T00:00:00.000Z'})
  assert.equal(status(home).state,'expired')
  record.saveReport({state:'checked',catalog:'listed',models:listed,plan_permission:'verified',secret:'private'})
  const r=status(home)
  assert.equal(r.state,'unverified')
  assert.equal(r.native_inference,false)
  assert.ok(!JSON.stringify(r).includes('private'))
})
