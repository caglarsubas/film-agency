import { useEffect, useRef, useState } from 'react'
import { ArrowClockwiseIcon, CopySimpleIcon, FilmStripIcon } from '@phosphor-icons/react'
import { api } from './api'
import { useLanguage } from './language'
import type { Catalog } from './Library'

type Labels = {
  project: string; work: string; revision: string; plan: string; take: string
  provider: string; model: string
}
type Props = {
  labels: Labels; disabled: boolean; available: boolean; selected: string | null
  onChecking: (active: boolean) => void
  onLink: (catalog: Catalog, id: string) => void
}
const command = '.venv/bin/python -B -m araclar.take_archive --interactive'
const validCode = /^[A-Za-z0-9_-]{1,32}$/

// Only the operator tool sees the file path. Studio checks the read-only
// catalog and the server-verified bytes before changing any draft selection.
export function LocalTake(props: Props) {
  const {t} = useLanguage()
  const [open, setOpen] = useState(false)
  const {provider} = props.labels
  return <>
    <button type="button" className="cmp-add" data-compare-import={provider}
      aria-expanded={open} aria-controls={'import-' + provider} disabled={props.disabled}
      onClick={() => setOpen(!open)}>
      <FilmStripIcon size={17}/>{open ? t('Close instructions','Yönergeleri kapat') : t('Add local MP4','Yerel MP4 ekle')}
    </button>
    {open && <Instructions key={JSON.stringify(props.labels)} {...props}/>}
  </>
}

function Instructions({labels, selected, disabled, available, onChecking, onLink}: Props) {
  const {t} = useLanguage()
  const {project, work, revision, plan, take, provider, model} = labels
  const [copied, setCopied] = useState<'command'|'labels'|'manual'>()
  const [result, setResult] = useState<'missing'|'stale'|'error'|'checking'|'linked'>()
  const [linked, setLinked] = useState<string>()
  const input = useRef<HTMLTextAreaElement>(null)
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  // Explicitly project the seven labels. Prompts, review notes, local paths
  // and saved settings must never become part of the clipboard payload.
  const text = JSON.stringify({project, work, revision, plan, take, provider, model})
  async function copy(kind: 'command'|'labels') {
    try {
      await navigator.clipboard.writeText(kind === 'command' ? command : text)
      setCopied(kind)
    } catch {
      if (kind === 'labels') input.current?.select()
      setCopied('manual')
    }
  }
  async function attach() {
    if (disabled || request.current) return
    const controller = new AbortController()
    request.current = controller
    const signal = controller.signal
    onChecking(true)
    setResult('checking')
    try {
      const catalog = await api<Catalog>('/api/library', {signal})
      const scope = catalog.projects.find(p => p.id === project)?.works.find(w => w.id === work)
      if (!scope || scope.revision !== revision) return setResult('stale')
      const matches = scope.clips.filter(c => c.group === 'take' && c.local_import === true
        && c.provider === provider && c.model === model && c.plan === plan && c.take === take)
      if (matches.length !== 1) return setResult(matches.length ? 'error' : 'missing')
      const {id, take_key} = matches[0]
      if (!take_key) return setResult('error')
      const response = await fetch('/api/library/' + encodeURIComponent(project) + '/' +
        encodeURIComponent(work) + '/clips/' + encodeURIComponent(id) + '?take_key=' + encodeURIComponent(take_key), {
        method:'HEAD', cache:'no-store', mode:'same-origin', redirect:'error',
        signal:AbortSignal.any([signal, AbortSignal.timeout(15000)]),
      })
      if (signal.aborted) return
      if (response.status !== 200 || response.headers.get('content-type') !== 'video/mp4') return setResult('error')
      onLink(catalog, id)
      setLinked(id)
      setResult('linked')
    } catch {
      if (!signal.aborted) setResult('error')
    } finally {
      request.current = null
      if (!signal.aborted) onChecking(false)
    }
  }
  const messages = {
    missing: t('No exact local import. Check the seven labels and retry.', 'Birebir eşleşen kopya yok. Yedi etiketi kontrol edip yeniden deneyin.'),
    stale: t('The scene changed. Reload the library.', 'Sahne değişti. Kitaplığı yenileyin.'),
    error: t('Could not verify a unique MP4. The selection is unchanged.', 'Tek bir MP4 doğrulanamadı. Seçim korundu.'),
    checking: t('Checking the local copy…', 'Yerel kopya doğrulanıyor…'),
    linked: t('Verified and linked to this draft. Save to keep a version.', 'Doğrulanıp taslağa bağlandı. Sürüm oluşturmak için kaydedin.'),
  }
  return <div className="cmp-import" id={'import-' + provider}>
    {!available || !validCode.test(plan) || !validCode.test(take) || revision.length > 120
      ? <p role="alert">{t('Check the shot, take, revision and route.', 'Planı, denemeyi, sürümü ve rotayı kontrol edin.')}</p>
      : <>
        <p>{t('Only use a video that matches this model and take. Run this command from the project folder on your Mac.',
          'Yalnız bu model ve denemeye ait videoyu kullanın. Mac’te kod dizininden şu komutu çalıştırın.')}</p>
        <code>{command}</code>
        <button type="button" className="cmp-add" onClick={() => void copy('command')}>
          <CopySimpleIcon/>{copied === 'command' ? t('Command copied','Komut kopyalandı') : t('Copy command','Komutu kopyala')}
        </button>
        <label>{t('Paste the labels and press Return. Then drag the MP4 into Terminal and press Return again. Both inputs are hidden.',
          'Etiketleri yapıştırıp Enter’a basın. Sonra MP4’ü Terminal’e sürükleyip tekrar Enter’a basın. İki giriş de gizlidir.')}
          <textarea data-import-labels={provider} rows={3} ref={input} readOnly value={text}
            spellCheck={false} onFocus={e => e.target.select()}/>
        </label>
        <button type="button" className="cmp-add" onClick={() => void copy('labels')}>
          <CopySimpleIcon/>{copied === 'labels' ? t('Labels copied','Etiketler kopyalandı') : t('Copy labels','Etiketleri kopyala')}
        </button>
        {copied === 'manual' && <p role="status">{t('Select and copy the text manually.', 'Metni seçip elle kopyalayın.')}</p>}
        <p>{t('When the command succeeds, link the verified copy to this draft.',
          'Komut başarıyla tamamlanınca doğrulanmış kopyayı bu taslağa bağlayın.')}</p>
        <button type="button" className="secondary" data-import-refresh={provider} disabled={disabled}
          onClick={() => void attach()}><ArrowClockwiseIcon/>{t('Refresh and link','Yenile ve bağla')}</button>
        {result && (result !== 'linked' || linked === selected) &&
          <p role="status" data-import-status={provider} data-result={result}>{messages[result]}</p>}
      </>}
  </div>
}
