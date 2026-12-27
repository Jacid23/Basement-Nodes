import { app } from '../../scripts/app.js'
import { api } from '../../scripts/api.js'
import type { Prompt } from '../id-editor/copies'
import { concealed, hiddenBuilders, type RollGraph } from './rolls'

type Target = {id?: string|number}
type Values = Record<string,string>
type Link = [string|number, number]
const builder = 'BasementPromptBuilder'
const pending = new WeakMap<Target, Promise<Values>>()

function findBuilder(output:Prompt, node:Target) {
  if (node.id==null) throw Error('Connect this builder to the workflow first.')
  const id = String(node.id)
  const nested = 'graph' in node && node.graph && app.rootGraph && node.graph!==app.rootGraph
  if (!nested && Object.hasOwn(output,id) && output[id].class_type===builder) return id
  const matches = Object.keys(output).filter(k=>k.endsWith(':'+id) && output[k].class_type===builder)
  if (matches.length!==1) throw Error('Cannot identify this builder uniquely in the exported workflow.')
  return matches[0]
}

function isLink(value:unknown):value is Link {
  return Array.isArray(value) && value.length===2 && ['string','number'].includes(typeof value[0])
    && Number.isInteger(value[1]) && value[1]>=0
}

function outputsToDiskOrUI(kind:string) {
  // The built-in Preview as Text is also a STRING source. Its only effect
  // is a text result, identical to the temporary preview below.
  if (kind==='PreviewAny') return false
  const definition = window.LiteGraph?.registered_node_types?.[kind] as {nodeData?:{output_node?:boolean}}|undefined
  return definition?.nodeData?.output_node || /save|export|writefile|upload|publish|sendmessage|^preview/i.test(kind)
}

// Only visit edges feeding the requested string sockets. Unrelated outputs never enter the request.
function isolate(output:Prompt, target:string, names:string[]) {
  const values:Values = {}
  const prompt:Prompt = Object.create(null)
  const previews = new Map<string,string>()
  const visiting = new Set([target])
  const classes = new Set<string>()
  function visit([source]:Link) {
    const id = String(source)
    if (visiting.has(id)) throw Error('Cannot pull text through a cycle.')
    if (prompt[id]) return
    if (!Object.hasOwn(output,id)) throw Error('A source is missing. Check the upstream wires.')
    const {class_type:kind, inputs} = output[id]
    if (outputsToDiskOrUI(kind)) throw Error('Pull stopped at output node '+kind+'.')
    visiting.add(id)
    for (const value of Object.values(inputs)) if (isLink(value)) visit(value)
    visiting.delete(id)
    prompt[id] = {class_type:kind, inputs}
    classes.add(kind)
  }
  for (const name of new Set(names)) {
    if (!/^string_in(?:_(?:[2-9]|\d{2,}))?$/.test(name)) throw Error('Choose a String In socket.')
    const value = output[target].inputs[name]
    if (typeof value==='string') values[name] = value
    else if (isLink(value)) {
      visit(value)
      let id = 'basement_pull_'+previews.size
      while (Object.hasOwn(output,id)) id += '_'
      previews.set(id,name)
      prompt[id] = {class_type:'PreviewAny',inputs:{source:value}}
    } else throw Error('This string is unavailable. Check its connection.')
  }
  return {values, prompt, previews, classes}
}

function checkHidden(node:Target, prompt:Prompt) {
  if (concealed.has(node) || hiddenBuilders(app.rootGraph as RollGraph).some(entry=>{
    const source = String((entry.node as Target).id)
    return Object.keys(prompt).some(id=>prompt[id].class_type===builder && (id===source || id.endsWith(':'+source)))
  })) throw Error('Reveal the blind pick before pulling text.')
}

async function run(node:Target, names:string[]):Promise<Values> {
  if (!names.length) return {}
  const {output} = await app.graphToPrompt()
  const {values,prompt,previews,classes} = isolate(output, findBuilder(output,node), names)
  checkHidden(node,prompt)
  if (!previews.size) return values
  if (!window.confirm('Queue only these upstream nodes and temporary text previews?\n\n'
    + [...classes].join(', ') + '\n\nThey may use GPU time or external services. ComfyUI stores this run in history.')) return {}

  const controller = new AbortController()
  const {signal} = controller
  const timer = setTimeout(()=>controller.abort(), 120000)
  try {
    const response = await api.fetchApi('/prompt', {
      method:'POST', headers:{'Content-Type':'application/json'}, signal,
      body:JSON.stringify({prompt,partial_execution_targets:[...previews.keys()]}),
    })
    if (!response.ok) throw Error('ComfyUI rejected the text preview. Check the upstream inputs.')
    const {prompt_id:id, node_errors} = await response.json()
    if (typeof id!=='string' || !id || Object.keys(node_errors || {}).length) {
      throw Error('ComfyUI could not queue every requested string.')
    }
    while (!signal.aborted) {
      const history = await api.fetchApi('/history/'+encodeURIComponent(id),{signal})
      if (!history.ok) throw Error('Could not read preview history.')
      const job = (await history.json())[id]
      if (job) {
        if (job.status?.status_str==='error' || job.status?.completed===false) {
          throw Error('Upstream preview failed or was interrupted. Check ComfyUI history.')
        }
        checkHidden(node,prompt)
        for (const [key,name] of previews) {
          const text = job.outputs?.[key]?.text
          if (!Array.isArray(text) || text.length!==1 || typeof text[0]!=='string') {
            throw Error('Expected a single string from '+name+'.')
          }
          values[name] = text[0]
        }
        return values
      }
      await new Promise(resolve=>setTimeout(resolve,750))
    }
    throw signal.reason
  } catch (error) {
    if (signal.aborted) throw Error('Text preview timed out. The job may still be in ComfyUI.')
    throw error
  } finally {
    clearTimeout(timer)
  }
}

export async function pullStrings(node:Target, names:string[]):Promise<Values> {
  const current = pending.get(node)
  if (current) return current
  const task = run(node,names)
  pending.set(node,task)
  try { return await task }
  finally { pending.delete(node) }
}
