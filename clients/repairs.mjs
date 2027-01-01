// The repair workflow only records local observations against existing edit and take frames.
import {z} from 'zod'

const slug = z.string().regex(/^[a-z0-9][a-z0-9_-]{0,63}$/)
const key = z.string().regex(/^[a-f0-9]{64}$/)
const route = z.enum(['inspect','edit','alternate','regenerate'])
const outcome = z.enum(['improved','regressed','inconclusive'])
const index = z.int().nonnegative()
const rate = z.number().positive()
const text = z.string().regex(/^[^\u0000]*$/)
const note = text.trim().min(1).max(600)
const scope = {project:slug, work:slug}

export const repairQuery = z.strictObject({project:slug.optional(),work:slug.optional()})
  .refine(a=>Boolean(a.project)===Boolean(a.work))

// MCP requires an object at the root. Keep the two mutually exclusive input shapes
// together so the CLI and MCP validate the exact same fields before sending a POST.
export const repairInput = z.strictObject({
  ...scope, plan:slug, key, brief_key:key.optional(), request_id:z.guid(), base_version:index.lt(100),
  kind:z.enum(['feedback','recheck']), frame:index, note,
  route:route.optional(), outcome:outcome.optional(), take_id:slug.optional(),
  take_key:key.optional(), take_frame:index.optional(), adjacent:z.boolean().optional(),
  preserved:z.boolean().optional(),
}).refine(row=>{
  const recheck = ['outcome','take_id','take_key','take_frame','adjacent','preserved']
  if (row.kind==='feedback') return !!row.route && recheck.every(k=>!Object.hasOwn(row,k))
  return !Object.hasOwn(row,'route') && recheck.every(k=>row[k]!==undefined)
    && (row.outcome!=='improved' || row.adjacent && row.preserved)
})

const envelope = {version:z.literal(1),allowed:z.literal(false),network:z.literal(false),submissions:z.literal(0)}
const work = z.strictObject({...scope,title:text,revision:text,clip:slug,review_key:key,fps:rate,frames:z.int().positive()})
const take = z.strictObject({id:slug,title:text,take_key:key,frames:z.int().positive(),fps:rate})
const lesson = z.strictObject({id:slug,title:text,source:text,feedback:text,fix:text,outcome:text,
  rule:text,number:z.int().positive().nullable()})
const shotCode = z.string().regex(/^[A-Za-z0-9_-]{1,32}$/)
const shot = z.strictObject({code:shotCode,start:index,end_exclusive:z.int().positive(),action:note})
const assessment = z.strictObject({
  result:z.enum(['aligned','different','partial','decision']), expected:note,
  observed:note, next_step:note, points:z.array(index).min(1).max(16),
})
const brief = z.strictObject({
  key, revision:note, attempt:z.int().positive(), fps:rate.max(1000), frames:z.int().positive(),
  shots:z.array(shot).min(1).max(100), assessment:assessment.nullable(),
})
const coverage = z.strictObject({
  id:slug,source:z.enum(['take','cut','historical','rehearsal']),source_key:key,title:note,
  shot:shotCode,guide_frame:index,frames:z.int().positive(),fps:rate.max(1000),
  start:index,end_exclusive:z.int().positive(),cue:index,use:z.enum(['timing','partial','reference','exclude']),
  finding:note,next_step:note,fit:z.enum(['short','exact','long']),
})
const eventFields = {version:z.int().positive(),frame:index,note,earlier:z.literal(true).optional()}
const event = z.discriminatedUnion('kind',[
  z.strictObject({...eventFields,kind:z.literal('feedback'),route,outcome:z.null(),take_id:z.null(),
    take_frame:z.null(),adjacent:z.null(),preserved:z.null()}),
  z.strictObject({...eventFields,kind:z.literal('recheck'),route:z.null(),outcome,take_id:slug,
    take_frame:index,adjacent:z.boolean(),preserved:z.boolean()}),
])
const plan = z.strictObject({
  id:slug,key,title:text,start:index,end_exclusive:z.int().positive(),marker:index,reference:slug.nullable(),
  focus:text,route,review_only:z.boolean().optional(),reason:text,preserve:text,change:text,check:text,lesson_ids:z.array(slug),
  state:z.enum(['planned','feedback','improved','regressed','inconclusive','stale']),
  version:index,events:z.array(event).max(100),candidate_ids:z.array(slug),prompt_delta:text.nullable(),brief:brief.optional(),
  coverage:z.array(coverage).min(1).max(16).optional(),
})
const listing = z.strictObject({...envelope,works:z.array(work)})
const detail = z.strictObject({...envelope,works:z.tuple([work]),lessons:z.array(lesson),
  plans:z.array(plan),takes:z.array(take),coverage_unavailable:z.literal(true).optional()})

function validBrief(row, edit) {
  const {revision, shots, frames, assessment} = row.brief
  if (revision!==edit.revision || new Set(shots.map(s=>s.code)).size!==shots.length) return false
  // Shot intervals belong to the brief. Evidence points use the independent guide clock.
  if (shots.some((s,i)=>s.start>=s.end_exclusive || s.end_exclusive>frames ||
      (i>0 && s.start<shots[i-1].end_exclusive))) return false
  if (!assessment) return true
  const {result, points} = assessment
  return (result==='different' || row.review_only===true) &&
    points.every((p,i)=>p<edit.frames && (i===0 || p>points[i-1])) &&
    points.some(p=>p>=row.start && p<row.end_exclusive)
}

function validCoverage(row, edit, takes) {
  const {brief, coverage} = row
  if (!brief?.assessment || row.state==='stale' ||
      new Set(coverage.map(c=>c.id)).size!==coverage.length) return false
  return coverage.every(c=>{
    const shot = brief.shots.find(s=>s.code===c.shot)
    if (!shot || c.id===edit.clip || c.source_key===edit.review_key || !brief.assessment.points.includes(c.guide_frame) ||
        c.guide_frame<row.start || c.guide_frame>=row.end_exclusive ||
        c.start>c.cue || c.cue>=c.end_exclusive || c.end_exclusive>c.frames) return false
    if (c.source==='take') {
      const target = takes.get(c.id)
      if (!target || target.take_key!==c.source_key || target.frames!==c.frames || target.fps!==c.fps ||
          !row.events.some(e=>e.kind==='recheck' && e.take_id===c.id)) return false
    } else if (takes.has(c.id)) return false
    if ((c.source==='historical' || c.source==='rehearsal') && !/^result-[a-f0-9]{24}$/.test(c.id)) return false
    // The trim belongs to the source clock. Compare durations against the brief, never the guide.
    const span = (c.end_exclusive-c.start)*brief.fps
    const required = (shot.end_exclusive-shot.start)*c.fps
    return c.fit===(span===required ? 'exact' : span<required ? 'short' : 'long')
  })
}

export function validRepairs(data, args) {
  if (!args.project) return listing.safeParse(data).success &&
    new Set(data.works.map(row=>row.project+'/'+row.work)).size === data.works.length
  if (!detail.safeParse(data).success) return false
  const [edit] = data.works
  if (edit.project!==args.project || edit.work!==args.work) return false
  const lessons = new Set(data.lessons.map(row=>row.id))
  const takes = new Map(data.takes.map(row=>[row.id,row]))
  if (lessons.size!==data.lessons.length || takes.size!==data.takes.length ||
      new Set(data.plans.map(row=>row.id)).size!==data.plans.length) return false
  return data.plans.every(row=>{
    if (row.marker>row.start || row.start>=row.end_exclusive || row.end_exclusive>edit.frames ||
        new Set(row.lesson_ids).size!==row.lesson_ids.length || row.lesson_ids.some(id=>!lessons.has(id))) return false
    if (row.brief && !validBrief(row, edit)) return false
    if (row.coverage && (data.coverage_unavailable || !validCoverage(row, edit, takes))) return false
    if (row.review_only && (row.route==='regenerate' || row.prompt_delta!==null)) return false
    const candidates = new Set(row.candidate_ids)
    if (candidates.size!==row.candidate_ids.length || row.candidate_ids.some(id=>!takes.has(id)) ||
        candidates.has(row.reference) || row.events.length!==row.version) return false
    const seen = new Set([row.reference])
    let state = 'planned'
    for (const [i,e] of row.events.entries()) {
      if (e.version!==i+1 || e.frame<row.start || e.frame>=row.end_exclusive) return false
      // Earlier editions form one prefix. Reset feedback at its end, never the used source IDs.
      if (e.earlier && (!row.brief || i>0 && !row.events[i-1].earlier)) return false
      if (!e.earlier && row.events[i-1]?.earlier) state='planned'
      if (e.kind==='feedback') {
        state='feedback'
        continue
      }
      const target = takes.get(e.take_id)
      if (state!=='feedback' || candidates.has(e.take_id) || seen.has(e.take_id) ||
          (row.state!=='stale' && (!target || e.take_frame>=target.frames)) ||
          (e.outcome==='improved' && (!e.adjacent || !e.preserved))) return false
      seen.add(e.take_id)
      state=e.outcome
    }
    if (row.events.at(-1)?.earlier) {
      if (row.prompt_delta!==null) return false
      state='planned'
    }
    return row.state==='stale' || row.state===state
  })
}

export function validRepairReceipt(data, args) {
  return z.strictObject({allowed:z.literal(false),request_id:z.literal(args.request_id),
    version:z.literal(args.base_version+1)}).safeParse(data).success
}
