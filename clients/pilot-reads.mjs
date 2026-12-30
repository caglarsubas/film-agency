// One reader per checker invocation. The host supplies its already connected MCP client.
const work = 'demo-D01-S04'
const status = {tool:'film_agency_status', arguments:{work}}
const panel = [status, {tool:'film_agency_inbox', arguments:{work, view:'works'}}, status]
const higgsfield = [{tool:'models_get', arguments:{model_id:'seedance_2_5'}}, {tool:'balance', arguments:{}}]
const version = 'work attempt revision edition'
const counts = 'active total excluded'

function requireValid(value) {
  if (!value) throw new Error('Invalid pilot read')
}
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value)
function pick(row, fields) {
  requireValid(record(row))
  const result = {}
  for (const k of fields.split(' ')) if (Object.hasOwn(row,k)) {
    const v = row[k]
    requireValid(v === null || typeof v === 'string' || Number.isSafeInteger(v))
    result[k] = v
  }
  return result
}
function strings(values) {
  requireValid(Array.isArray(values) && values.every(v => typeof v === 'string'))
  return [...values]
}

function project(tool, response) {
  const data = response.structuredContent
  for (const row of [response, data]) {
    requireValid(record(row) && !Object.hasOwn(row,'error') && (!Object.hasOwn(row,'isError') || row.isError === false))
  }
  if (tool === 'film_agency_status') {
    requireValid(data.work === work)
    const result = pick(data, version+' '+counts+' project production scene epoch status reason release')
    if (data.plans != null) result.plans = data.plans.map(p => pick(p,'scene plan'))
    return result
  }
  if (tool === 'film_agency_inbox') {
    const works = data.works.map(row => {
      requireValid(row.work === work)
      const result = pick(row,version+' active_release plans')
      if (row.counts != null) result.counts = pick(row.counts,counts)
      if (row.scenes != null) result.scenes = strings(row.scenes)
      return result
    })
    return {...pick(data,'next_works'), works}
  }
  if (tool === 'models_get') {
    requireValid(data.id === 'seedance_2_5' && typeof data.supports_unlim === 'boolean')
    const parameters = data.parameters.filter(p => ['mode','duration','resolution'].includes(p.name)).map(p => {
      if (p.name === 'duration') return pick(p,'name min max')
      return {...pick(p, p.name === 'mode' ? 'name default' : 'name'), options:strings(p.options)}
    })
    return {...pick(data,'id output_type'), supports_unlim:data.supports_unlim,
      aspect_ratios:strings(data.aspect_ratios), parameters}
  }
  const trial = data.free_trial
  const lines = response.content.filter(v => v.type === 'text').flatMap(v => v.text.split(/\r?\n/))
    .filter(line => line.startsWith('Unlimited generations:'))
  requireValid(lines.length === 1 && typeof trial.unlim_available === 'boolean')
  return {...pick(trial,'unlim_remaining unlim_expires_at'), unlim_available:trial.unlim_available,
    unlimited_line:lines[0]}
}

export function createPilotReader(kind, callTool) {
  requireValid((kind === 'panel' || kind === 'higgsfield') && typeof callTool === 'function')
  const steps = kind === 'panel' ? panel : higgsfield
  let next = 0
  return async message => {
    const index = next
    next = steps.length // Prevent overlap and never retry a failed read.
    try {
      const expected = steps[index]
      requireValid(expected && record(message) && Object.keys(message).length === 2 &&
        Object.hasOwn(message,'tool') && Object.hasOwn(message,'arguments') && message.tool === expected.tool)
      const args = message.arguments
      requireValid(record(args) && Object.keys(args).length === Object.keys(expected.arguments).length &&
        Object.entries(expected.arguments).every(([k,v]) => Object.hasOwn(args,k) && args[k] === v))
      const response = await callTool({name:expected.tool, arguments:{...expected.arguments}})
      const result = project(expected.tool, response)
      next = index + 1
      return result
    } catch {
      return {isError:true}
    }
  }
}
