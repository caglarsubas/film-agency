#!/usr/bin/env node
import { parseArgs } from 'node:util'
import { callStudio } from './studio.mjs'

const usage = `Pictal Studio · local commands
  productions
  desktop-context
  propose-correction --allow-local-writes < proposal.json
  shot-checks [--project ID [--work ID [--clip ID]]] [--table]
  shot-detail --project ID --work ID --clip ID --review-key KEY
  repair-plans [--project ID --work ID]
  takes --project ID --work ID [--provider NAME] [--offset N] [--limit N]
  comparisons --project ID --work ID
  rules [--id NUMBER]
  routes [--view pilot|draft|access|preparation]
  pilot-videos
  pilot-rehearsal
  collected
  save-brief --allow-local-writes < change.json
  add-finding --allow-local-writes < change.json
  record-repair --allow-local-writes < change.json

Output is JSON by default. The write commands accept one JSON object
on stdin. Synthetic proposals require revision, context_id, base_version,
correction and request_id. Other writes include project, work and request_id. Briefs and findings also
require clip and review_key. Repairs require plan, key, base_version, kind,
frame and note. Use route for feedback, or outcome, take_id, take_key,
take_frame, adjacent and preserved for a recheck.
PICTAL_PORT selects the port on 127.0.0.1 (default 8777).
No generation, payments or approvals.`

const invalid = () => { throw Object.assign(new Error(), {code:'INVALID_INPUT'}) }
async function readChange() {
  let size=0
  const chunks=[]
  for await (const chunk of process.stdin) {
    size+=chunk.length
    if (size>65536) invalid()
    chunks.push(chunk)
  }
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')) }
  catch { invalid() }
}

function table(data) {
  const rows=[]
  for (const project of data.projects) for (const work of project.works) {
    for (const edit of work.edits) {
      const c=edit.checks
      rows.push({project:project.id,work:work.id,clip:edit.id,state:edit.state,
        ranges:edit.shots,unmarked:edit.unmarked_frames,missing:c?.missing_briefs ?? '-',
        partial:c?.partial_briefs ?? '-', gaps:c?.missing_handoffs ?? '-',
        linked:c?.verified_references ?? '-', flagged:edit.after_cut?.flagged_ranges ?? '-',
        signals:edit.after_cut?.measured_ranges ? edit.after_cut.signals : '-',
        v2:edit.analysis?.cues ?? (edit.analysis ? 'unavailable' : '-'),
        open:c?.open_findings ?? '-',blockers:c?.blockers ?? '-'})
    }
  }
  if (rows.length) console.table(rows)
  else console.log('No edits with two or more markers.')
  console.log('Ranges use edit markers. Gaps count pairs with missing notes. Panel unchecked. No shooting permission.')
}

async function main(argv) {
  if (!argv.length || (argv.length===1 && ['-h','--help'].includes(argv[0]))) {
    console.log(usage)
    return
  }
  const [name,...args]=argv
  if (!/^[a-z]+(?:-[a-z]+)*$/.test(name)) invalid()
  const operation=name.replaceAll('-','_')
  const write=['propose_correction','save_brief','add_finding','record_repair'].includes(operation)
  const opts=Object.fromEntries(['project','work','clip','review-key','provider','offset','limit','id','view']
    .map(k=>[k,{type:'string'}]))
  opts['allow-local-writes']={type:'boolean'}
  opts.table={type:'boolean'}
  let values
  try {
    const parsed=parseArgs({args,options:opts,tokens:true,strict:true})
    if (new Set(parsed.tokens.map(t=>t.name)).size!==parsed.tokens.length) invalid()
    values=parsed.values
  } catch { invalid() }
  const {table:showTable,'allow-local-writes':allow,...input}=values
  if (write!==!!allow || (write && Object.keys(input).length) || (showTable && operation!=='shot_checks')) invalid()
  const params={}
  for (const [k,v] of Object.entries(input)) {
    const numeric=k==='offset' || k==='limit'
    if (numeric && !/^\d+$/.test(v)) invalid()
    params[k.replaceAll('-','_')]=numeric ? Number(v) : v
  }
  const result=await callStudio(operation,write ? await readChange() : params)
  if (showTable) table(result)
  else process.stdout.write(JSON.stringify(result)+'\n')
}

main(process.argv.slice(2)).catch(err=>{
  const known=['WRITE_DISABLED','INVALID_INPUT','CONFLICT','NOT_FOUND','INVALID_RESPONSE','OFFLINE','TIMEOUT']
  const code=known.includes(err?.code) ? err.code : 'LOCAL_REQUEST_FAILED'
  process.stderr.write(JSON.stringify({allowed:false,error:code})+'\n')
  process.exitCode=code==='INVALID_INPUT'?2:1
})
