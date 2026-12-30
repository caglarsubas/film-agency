import { useEffect, useState } from 'react'
import { ArrowClockwiseIcon, CaretLeftIcon, CaretRightIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { api } from './api'
import { useLanguage } from './language'
import type { Production, Clip } from './Library'
import './projectChecks.css'

type Work = Production['works'][number]
type Counts = {
  cuts:number; missing_briefs:number; partial_briefs:number; missing_handoffs:number
  changed_references:number; verified_references:number; open_findings:number; blockers:number; rechecked:number
}
type Edit = {
  id:string; review_key:string; shots:number; unmarked_frames:number; timing_group:number
  semantic?:{state:string; rules:number; conflict:number; review:number; version_gap:number}
  after_cut?:{reconstructed:number;flagged_ranges:number}
  state:'checked'|'unavailable'; checks:Counts|null
}
type WorkReport = {id:string; revision:string; unmarked_edits:number; edits:Edit[]}
type Report = {version:1; allowed:false; panel:'unchecked'; projects:{id:string; works:WorkReport[]}[]}
type Props = {project:Production; back:()=>void; open:(work:Work,clip:Clip)=>void}

// Match the catalog the viewer actually has. A newer marker map or a different
// work with the same clip name must never open the wrong storyboard.
function bindReport(project:Production, data:Report) {
  const result=data.projects[0]
  if (data.version!==1 || data.allowed!==false || data.panel!=='unchecked' || data.projects.length!==1 ||
      result.id!==project.id || result.works.length!==project.works.length) return null
  const works=[]
  for (const work of project.works) {
    const row=result.works.find(w=>w.id===work.id)
    const clips=work.clips.filter(c=>c.review_key)
    if (!row || row.revision!==work.revision || row.edits.length!==clips.length) return null
    const edits=[]
    for (const clip of clips) {
      const edit=row.edits.find(e=>e.id===clip.id)
      if (!edit || edit.review_key!==clip.review_key || edit.shots!==clip.markers.length) return null
      edits.push({clip,edit})
    }
    works.push({work, edits, skipped:row.unmarked_edits})
  }
  return works
}

export function ProjectChecks({project,back,open}:Props) {
  const {t,language}=useLanguage()
  const [retry,refresh]=useState(0)
  const [rows,show]=useState<ReturnType<typeof bindReport>|'error'>()
  useEffect(()=>{
    const controller=new AbortController()
    const {signal}=controller
    show(undefined)
    // Reading each source for the first time can exceed the default UI timeout.
    api<Report>('/api/v1/shot-checks?project='+encodeURIComponent(project.id),{signal},120000)
      .then(data=>{ if (!signal.aborted) show(bindReport(project,data)) })
      .catch(()=>{ if (!signal.aborted) show('error') })
    return ()=>controller.abort()
  },[project,retry])

  const groups={cut:t('Edit','Kurgu'),mix:t('Mix','Miks'),take:t('Take','Deneme'),extra:t('Extra','Ek')}
  const heading=[t('Source','Kaynak'),t('Shot briefs','Plan notları'),t('Marker pairs missing notes','Notu eksik işaret çiftleri'),
    t('References','Referanslar'),t('Recorded findings','Kayıtlı bulgular')]
  const title=t('Project checks','Proje kontrolleri')
  return <section className="project-checks" data-project-checks aria-label={title}>
    <div className="project-heading">
      <div>
        <p className="row mb-2 text-sm text-ink/70"><span className="h-0.5 w-6 bg-brass"/>{project.title}</p>
        <h1>{title}</h1>
      </div>
      <div className="row flex-wrap text-sm">
        <button type="button" data-project-checks-back className="secondary" onClick={back}>
          <CaretLeftIcon size={17}/>{t('Back to media','Medyaya dön')}
        </button>
        <button type="button" data-project-checks-refresh disabled={rows===undefined} className="secondary"
          onClick={()=>refresh(n=>n+1)}>
          <ArrowClockwiseIcon size={17}/>{t('Refresh','Yenile')}
        </button>
      </div>
    </div>
    <p className="text-sm leading-6 text-ink/75">{t(
      'Markers can be chapters, transitions or review cues. Each row checks the latest saved notes at consecutive markers. Confirm cuts and visual continuity in the player.',
      'İşaretler bölüm, geçiş veya inceleme noktası olabilir. Her satır ardışık işaretlerin son kayıtlı notlarını denetler. Kesmeleri ve görsel sürekliliği oynatıcıda kontrol edin.')}</p>
    {rows===undefined ? <p role="status" className="mt-5">{t('Checking local edits…','Yerel kurgular kontrol ediliyor…')}</p>
      : rows===null ? <p role="alert" className="mt-5">{t('The catalog changed. Reload the page to match the current edits.',
          'Katalog değişti. Güncel kurgularla eşleştirmek için sayfayı yenileyin.')}</p>
      : rows==='error' ? <p role="alert" className="mt-5">{t('Checks unavailable. Check the local catalog and try again.',
          'Kontroller açılamadı. Yerel kataloğu kontrol edip yeniden deneyin.')}</p>
      : rows.map(({work,edits,skipped})=>{
        const shared=new Set(edits.map(({edit})=>edit.timing_group)).size<edits.length
        return <section className="mt-7" data-project-work key={work.id}>
          <div className="row mb-2 flex-wrap justify-between gap-x-5">
            <h2>{work.title} <span className="numbers ml-2 text-sm font-normal text-ink/70">{work.revision}</span></h2>
            {skipped>0 && <p data-project-skipped className="text-sm text-ink/70">
              {t('Other sources with fewer than two markers','İkiden az işaretli diğer kaynaklar')} · {skipped}
            </p>}
          </div>
          {shared && <p className="mb-3 text-sm text-ink/70">{t(
            'Matching timing numbers mean the edits share a frame rate, length and marker positions. Their content may differ.',
            'Zamanlama numarası aynı olan kurguların kare hızı, uzunluğu ve işaret konumları aynıdır. İçerik farklı olabilir.')}</p>}
          {!edits.length ? <p className="text-sm text-ink/70">{t('No edit has enough markers for shot checks.',
            'Plan kontrolü için yeterli işareti olan kurgu yok.')}</p> :
          <table className="numbers" aria-label={work.title}>
            <thead><tr>{heading.map(h=><th scope="col" key={h}>{h}</th>)}</tr></thead>
            <tbody>{edits.map(({edit,clip})=>{
              const counts=edit.state==='checked' ? edit.checks : null
              return <tr key={clip.id} data-project-edit>
                <th scope="row">
                  {counts ? <button type="button" className="row text-left font-medium text-accent" data-project-edit-open
                    onClick={()=>open(work,clip)}>
                    <span>{clip.title[language]}<span className="sr-only"> · {t('Open storyboard','Çekim panosunu aç')}</span></span>
                    <CaretRightIcon size={14} className="shrink-0"/>
                  </button> : <span className="font-medium">{clip.title[language]}</span>}
                  <span className="block text-ink/70">{groups[clip.group]} · {edit.shots} {t('ranges','aralık')}
                    {shared && <> · {t('Timing','Zamanlama')} {edit.timing_group}</>}
                  </span>
                  {!!edit.after_cut?.reconstructed && <span data-archive-summary className="block text-ink/75">
                    {edit.after_cut.reconstructed} {t('from archive','arşivden')}
                    {!!edit.after_cut.flagged_ranges && <span className="text-accent"> · {edit.after_cut.flagged_ranges} {t('flagged','işaretli')}</span>}
                  </span>}
                  {edit.semantic && <span className="block text-ink/75" data-semantic-summary>
                    {edit.semantic.state!=='measured'?t('Continuity unavailable','Süreklilik ölçülemedi'):
                      edit.semantic.rules ? <>
                        {edit.semantic.rules} {t('director checks','yönetmen kontrolü')}
                        {!!edit.semantic.conflict && <span className="text-accent"> · {edit.semantic.conflict} {t('mismatches','uyuşmazlık')}</span>}
                        {' · '}{edit.semantic.review+edit.semantic.version_gap} {t('unresolved','belirsiz')}
                      </> : t('Image scan only','Yalnızca görüntü taraması')}
                  </span>}
                  {edit.unmarked_frames>0 && <span className="block text-accent" data-project-opening>
                    {t('Unmarked start','İşaretsiz giriş')} · {edit.unmarked_frames} {t('frames','kare')}
                  </span>}
                </th>
                {!counts ? <td colSpan={4} className="text-ink/75" data-project-unavailable>
                  <span className="row"><WarningCircleIcon size={18} className="shrink-0"/>
                    {t('Source unavailable or changed. Checks skipped.','Kaynak eksik veya değişti. Kontroller atlandı.')}</span>
                </td> : <>
                  <td data-project-briefs><span aria-hidden="true">{heading[1]}</span>
                    {counts.missing_briefs} {t('missing','eksik')}
                    <span className="block text-ink/75">{counts.partial_briefs} {t('partial','kısmi')}</span>
                  </td>
                  <td data-project-cuts><span aria-hidden="true">{heading[2]}</span>{counts.missing_handoffs} / {counts.cuts}</td>
                  <td><span aria-hidden="true">{heading[3]}</span>
                    {!counts.verified_references && !counts.changed_references ? t('None linked','Bağlantı yok') :
                      <>{counts.verified_references} {t('matched','eşleşti')}
                        {!!counts.changed_references && <span className="block text-accent">
                          {counts.changed_references} {t('changed or missing','değişti veya eksik')}
                        </span>}</>}
                  </td>
                  <td data-project-findings><span aria-hidden="true">{heading[4]}</span>
                    {!counts.open_findings && !counts.rechecked ? t('None recorded','Kayıt yok') : <>
                      {counts.open_findings} {t('open','açık')}
                      {!!counts.blockers && <span className="font-medium text-accent"> · {t('Blockers','Engeller')} {counts.blockers}</span>}
                      <span className="block text-ink/75">{counts.rechecked} {t('rechecked','yeniden incelendi')}</span>
                    </>}
                  </td>
                </>}
              </tr>
            })}</tbody>
          </table>}
        </section>
      })}
  </section>
}
