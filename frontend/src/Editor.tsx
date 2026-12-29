import { useState } from 'react'
import { FloppyDiskIcon, CheckIcon, PlusIcon } from '@phosphor-icons/react'
import { type Draft, type Question, type Detail, session, useMutation, useResource } from './api'
import { Action, Alert, Loading } from './shared'
import { useLanguage } from './language'

interface Scope { base: string; attempt: number }

export function Editor({base, attempt, initial}: Scope & {initial: Draft}) {
  const {t} = useLanguage()
  const key = [session, base, attempt, 'draft'].join('/')
  const [saved, setSaved] = useState(initial)
  const [draft, setDraft] = useState<Draft>(() => {
    const cached: Draft | null = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    return cached && cached.text !== initial.text ? cached : initial
  })
  const [success, setSuccess] = useState(false)
  const mutation = useMutation<Draft>(base + '/draft', attempt, 'PUT')
  const dirty = draft.text !== saved.text
  const conflict = draft.version !== saved.version || mutation.error?.status === 409
  const edit = (next: Draft) => {
    setDraft(next)
    if (next.text === saved.text) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, JSON.stringify(next))
    setSuccess(false)
  }
  return <form className="mt-4 space-y-3 border-t border-silver pt-5" onSubmit={e => {
    e.preventDefault()
    if (!dirty || conflict || mutation.pending) return
    mutation.submit(draft, updated => {
      setDraft(updated)
      setSaved(updated)
      setSuccess(true)
      sessionStorage.removeItem(key)
    })
  }}>
    <div className="row justify-between">
      <label htmlFor="draft">{t('Scene draft', 'Sahne taslağı')}</label>
      <span className="numbers text-ink/70">{draft.text.length} / 8000</span>
    </div>
    <textarea rows={5} id="draft" name="draft" maxLength={8000} value={draft.text}
      readOnly={mutation.pending}
      placeholder={t('Describe the eyeline, movement and transition to the next shot…', 'Bakış yönü, hareket ve plan geçişleri için notlarını yaz…')}
      onChange={e => edit({...draft, text: e.target.value})}/>
    {conflict ? <Resolve base={base} attempt={attempt} resolve={(remote, useLocal) => {
      setSaved(remote)
      mutation.clearError()
      const next = useLocal ? {...remote, text: draft.text} : remote
      setDraft(next)
      if (next.text === remote.text) sessionStorage.removeItem(key)
      else sessionStorage.setItem(key, JSON.stringify(next))
    }}/> : <Alert message={mutation.error?.message}/>}
    <div className="row flex-wrap justify-between gap-3">
      <span role="status" className="note row gap-1">
        {success && <CheckIcon size={16} className="text-carriage"/>}
        {dirty ? t('Unsaved changes', 'Kaydedilmedi') : success ? t('Draft saved', 'Taslak kaydedildi') :
          saved.version ? `${t('Saved version', 'Kayıtlı sürüm')} · ${saved.version}` : t('This session only', 'Yalnız bu oturumda')}
      </span>
      <Action disabled={mutation.pending || !dirty || conflict}><FloppyDiskIcon size={18}/>{mutation.pending ? t('Saving…', 'Kaydediliyor…') : t('Save draft', 'Taslağı kaydet')}</Action>
    </div>
  </form>
}

function Resolve({base, attempt, resolve}: Scope & {resolve: (draft: Draft, local: boolean) => void}) {
  const {t} = useLanguage()
  const latest = useResource<Detail>(base + '?scenario=normal')
  const remote = latest.data
  return <div className="space-y-3 rounded-lg bg-silver/20 p-3">
    <p role="alert" className="font-medium">
      {t('Version conflict. Review the latest draft and choose which version to keep.', 'Sürüm çakışması. Yeni kaydı inceleyip sürdüreceğin taslağı seç.')}
    </p>
    {!remote ? <Loading {...latest}/> : remote.current_attempt !== attempt ?
      <p>{t('The latest submission changed. Copy your notes and refresh the page.', 'Güncel başvuru değişti. Notlarını kopyalayıp sayfayı yenile.')}</p> : <>
        <p className="note">{t('Saved version', 'Kayıtlı sürüm')} · {remote.draft.version}</p>
        <p className="max-h-48 overflow-auto whitespace-pre-wrap break-words">{remote.draft.text || t('Empty draft', 'Boş taslak')}</p>
        <div className="row flex-wrap">
          <button type="button" className="secondary" onClick={() => resolve(remote.draft, true)}>{t('Keep my edits', 'Yazdığımı koru')}</button>
          <button type="button" className="secondary" onClick={() => resolve(remote.draft, false)}>{t('Open saved draft', 'Kayıtlı olanı aç')}</button>
        </div>
      </>}
  </div>
}

export function Questions({base, attempt, questions, update}: Scope & {questions: Question[]; update: (next: Question[]) => void}) {
  const {t, submission} = useLanguage()
  const key = [session, base, attempt, 'question'].join('/')
  const [text, setText] = useState(() => sessionStorage.getItem(key) ?? '')
  const mutation = useMutation<Question>(base + '/questions', attempt)
  return <section className="surface space-y-5">
    <h2>{t('Questions', 'Sorular')} · {submission(attempt)}</h2>
    <form className="space-y-3" onSubmit={e => {
      e.preventDefault()
      if (!text.trim() || mutation.pending) return
      mutation.submit({text: text.trim()}, question => {
        update([...questions.filter(item => item.id !== question.id), question])
        setText('')
        sessionStorage.removeItem(key)
      })
    }}>
      <label htmlFor="question">{t('New question', 'Yeni soru')}</label>
      <textarea name="question" id="question" placeholder={t('What do you want to clarify about this scene?', 'Bu sahnede neyi netleştirmek istiyorsun?')} maxLength={1000} rows={4} value={text}
        readOnly={mutation.pending} onChange={e => {
          setText(e.target.value)
          sessionStorage.setItem(key, e.target.value)
        }}/>
      <Alert message={mutation.error?.message}/>
      <div className="row flex-wrap justify-between gap-3">
        <p className="note">{t('Saved for this session only.', 'Yalnız bu oturuma kaydedilir.')}</p>
        <Action disabled={!text.trim() || mutation.pending}><PlusIcon size={16}/>{mutation.pending ? t('Saving…', 'Kaydediliyor…') : t('Save question', 'Soruyu kaydet')}</Action>
      </div>
    </form>
    <div className="border-t border-silver pt-5" aria-live="polite">
      <h3 className="mb-2">{t('Saved questions', 'Kayıtlı sorular')}</h3>
      {!questions.length && <p className="note">{t('No questions yet for this submission.', 'Bu başvuruya henüz soru eklenmedi.')}</p>}
      <ul className="divide-y divide-silver">
        {questions.map(item => <li className="whitespace-pre-wrap break-words py-3" key={item.id}>{item.text}</li>)}
      </ul>
    </div>
  </section>
}
