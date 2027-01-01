import { useEffect, useRef, useState } from 'react'
import { CaretDownIcon } from '@phosphor-icons/react'
import { api } from './api'
import type { Version } from './Comparison'
import { names, providers, type Provider } from './comparisonLabels'
import { useLanguage } from './language'

// Only the three editable settings are copied into the tab draft.
export const pilotRoutes = {
  higgsfield: {model:'Seedance 2.5', height:480, mode:'unlimited'},
  brioi: {model:'HappyWan', height:480, mode:'standard'},
  loopling: {model:'Kling 4.5', height:480, mode:'text_or_frames'},
}
const wire = {
  higgsfield: {model_id:'seedance_2_5', transport:'mcp', operation:'generate_video'},
  brioi: {model_id:'happywan', transport:'rest', operation:'POST /v1/videos'},
  loopling: {model_id:'kling-4.5', transport:'rest', operation:'POST /v1/video/generations'},
}

function canonical(value:unknown) {
  return JSON.stringify(value, (_, item) => item && typeof item === 'object' && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key,item[key]])) : item)
}

// Reconstruct a text-only envelope locally. Archive frames and review notes stay separate.
export async function expectedTextVariant(provider:Provider, prompt:string) {
  const {model_id, transport, operation} = wire[provider]
  const route = pilotRoutes[provider]
  const body = {model:model_id, prompt, duration:5, resolution:'480p', aspect_ratio:'16:9'}
  const payload = provider === 'higgsfield'
    ? {params:{...body, count:1, use_unlim:true, use_credits:false, continue_usage_limit:false}}
    : body
  const request = canonical({provider, ...route, transport, operation, payload})
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(request))
  const request_sha256 = Array.from(new Uint8Array(hash), b=>b.toString(16).padStart(2,'0')).join('')
  return {provider, model:route.model, model_id, request_sha256, transport, operation, payload}
}

async function expectedDraft(view:Version) {
  const variants = await Promise.all(providers.map(async provider => {
    const saved = view.variants.find(v => v.provider === provider)!
    const override = !!saved.override.trim()
    const prompt = override ? saved.override : view.prompt
    return {...await expectedTextVariant(provider,prompt), override}
  }))
  return {
    version:1, comparison_version:view.version, request_id:view.request_id, plan:view.plan, take:view.take,
    allowed:false, network:false, submissions:0, variants,
  }
}

type Preview = Awaited<ReturnType<typeof expectedDraft>>

export function ComparisonDraft({view, endpoint}:{view:Version; endpoint:string}) {
  const {t} = useLanguage()
  const [result, setResult] = useState<Preview|'checking'|'failed'>()
  const pending = useRef<AbortController | undefined>(undefined)
  useEffect(()=>()=>pending.current?.abort(), [])

  async function check() {
    if (pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setResult('checking')
    try {
      const [reply, expected] = await Promise.all([
        api<unknown>(`${endpoint}/${view.request_id}/draft`, {signal:controller.signal}),
        expectedDraft(view),
      ])
      if (!controller.signal.aborted) setResult(canonical(reply) === canonical(expected) ? expected : 'failed')
    } catch {
      if (!controller.signal.aborted) setResult('failed')
    } finally {
      pending.current = undefined
    }
  }

  const verified = typeof result === 'object'
  return <section className="mt-4 text-sm" aria-label={t('Request previews','İstek önizlemeleri')}>
    <div className="row flex-wrap gap-x-4">
      <button type="button" className="secondary" data-compare-preview disabled={result === 'checking'}
        aria-expanded={verified} onClick={()=>verified ? setResult(undefined) : void check()}>
        {verified ? t('Hide request previews','İstek önizlemelerini gizle') : result === 'checking'
          ? t('Checking…','Kontrol ediliyor…') : t('Check request previews','İstek önizlemelerini kontrol et')}
      </button>
      <p className="note max-w-[66ch]">{t(
        'Text only. No requests go to providers. Cost simulations use sample references and may differ.',
        'Yalnızca metin. Sağlayıcılara istek gönderilmez. Maliyet provası örnek referanslar kullandığı için farklılık gösterebilir.')}</p>
    </div>
    {result === 'failed' && <p className="cmp-message" role="alert">{t(
      'Could not verify all three requests against this version. Check the saved settings and try again.',
      'Üç isteğin tamamı bu sürümle doğrulanamadı. Kayıtlı ayarları kontrol edip yeniden deneyin.')}</p>}
    {verified && <div className="mt-3 divide-y divide-silver border-y border-silver">
      {result.variants.map(v =>
        <details key={v.provider} data-compare-request={v.provider}>
          <summary className="row flex-wrap gap-x-4 py-3">
            <span className="font-medium">{names[v.provider]} · {v.model}</span>
            <span className="text-ink/75">{v.override ? t('Custom prompt','Özel komut') : t('Shared prompt','Ortak komut')}</span>
            <CaretDownIcon className="caret ml-auto"/>
          </summary>
          <div className="space-y-2 pb-4 [overflow-wrap:anywhere]">
            <p className="font-mono">{v.transport.toUpperCase()} · {v.operation} · {v.model_id}</p>
            <p className="whitespace-pre-wrap" data-compare-effective={v.provider}>
              {'params' in v.payload ? v.payload.params.prompt : v.payload.prompt}
            </p>
            <p className="note">SHA-256 · <code className="select-all">{v.request_sha256}</code></p>
            <pre data-compare-payload={v.provider} className="whitespace-pre-wrap rounded bg-panel p-3 text-xs">{JSON.stringify(v.payload,null,2)}</pre>
          </div>
        </details>
      )}
    </div>}
  </section>
}
