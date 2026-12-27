import { names, type Field } from './catalog'
import { concealed } from './rolls'
import { stringPorts } from './stringPorts'
import { textSource } from './textSources'

type Edge = {origin_id?:number|string;origin_slot?:number}
type ChainGraph = {
  rootGraph?:unknown; nodes?:unknown[]
  getLink?(id:number):Edge|undefined
  getNodeById?(id:string|number):ChainNode|null
}

export type ChainNode = {
  id?: string|number
  comfyClass?: string
  graph?: ChainGraph
  subgraph?: ChainGraph
  getInputLink?(slot:number):Edge|null
  isSubgraphNode?():boolean
  resolveSubgraphOutputLink?(slot:number):{outputNode?:ChainNode;link?:{origin_slot:number}}|undefined
  type?: string
  mode?: number
  widgets?: {name:string; value:unknown; serialize?:boolean}[]
  inputs?: {name:string; type?:string; link?:number|null}[]
  getInputNode?(slot:number): ChainNode|null
  getOutputNodes?(slot:number): ChainNode[]|null
}

export type Draw = {wildcard:string; field:string; group:string; value:string; label:string; text:string}
const draws = new WeakMap<ChainNode, Draw>()
const unknown = '[input at run]'

export function recordDraw(node:ChainNode, draw?:Draw) {
  if (draw) draws.set(node,draw)
  else draws.delete(node)
}

function wildcardText(node:ChainNode, wildcard:string) {
  const draw = draws.get(node)
  if (draw?.wildcard === wildcard) return draw.text
  try {
    const [field,group] = JSON.parse(wildcard)
    const label = group || names[field as Field]
    if (typeof label === 'string') return '[Random: '+label+']'
  } catch { /* A broken or older scope cannot supply a preview. */ }
  return '[Random]'
}

// Keep in sync with py/prompt_builder.py. Escapes belong to the separator only.
function append(prompt:string, text:string, separator:string) {
  if (!text.trim()) return prompt
  if (!prompt.trim()) return prompt + text
  let joiner = separator.replace(/\\([\\nt])/g, (_,c)=>c==='n'?'\n':c==='t'?'\t':'\\')
  if (joiner === '. ' || joiner === ', ') {
    if (/\s$/.test(prompt)) joiner = ''
    else if (/[.,!?…]$/.test(prompt)) joiner = ' '
    text = text.trimStart()
  }
  return prompt + joiner + text
}

function value(node:ChainNode, name:string) {
  return node.widgets?.find(w=>w.name===name)?.value
}

export type Preview = {
  incoming:string; added:string; pending:boolean
  runtime?:string[]; lastRun?:boolean
}
type Reading = {text:string; pending?:boolean; runtime?:boolean; lastRun?:boolean; blind?:boolean}
const waiting:Reading={text:unknown,pending:true,runtime:true}
type Stored = {link:number; text:string}
const received=new WeakMap<ChainNode,Map<string,Stored>>()

export function runtimeLinks(node:ChainNode) {
  return new Map(stringPorts(node).map(p=>[p.input.name,p.input.link]))
}

export function recordStrings(node:ChainNode,values?:Record<string,string>,links=runtimeLinks(node)) {
  if (!values) {received.delete(node); return}
  const entries=received.get(node) || new Map<string,Stored>()
  for (const [name,text] of Object.entries(values)) {
    const link=links.get(name)
    if (link!=null && typeof text==='string') entries.set(name,{link,text})
  }
  received.set(node,entries)
}

function readChain(root:ChainNode):Preview {
  const active=new Set<ChainNode>()
  const cache=new Map<ChainNode,Reading>()
  const path:ChainNode[]=[]
  const runtime:string[]=[]
  let incoming=''

  function hostFor(graph:ChainGraph|undefined) {
    if (!graph) return
    for (let i=path.length-1;i>=0;i--) if (path[i].subgraph===graph) return path[i]
    // A builder inside a subgraph may be the start of this preview.
    const root=graph.rootGraph as {nodes?:ChainNode[];subgraphs?:Map<string,{nodes?:ChainNode[]}>}|undefined
    if (!root) return
    let host:ChainNode|undefined
    for (const parent of [root,...(root.subgraphs?.values?.() ?? [])]) {
      for (const candidate of parent.nodes ?? []) {
        if (candidate.subgraph!==graph) continue
        if (host) return
        host=candidate
      }
    }
    return host
  }

  function wire(node:ChainNode,slot:number,innerValue?:unknown):Reading {
    if (slot<0 || node.inputs?.[slot]?.link==null) return {text:''}
    if ('graph' in node && !node.graph) return waiting
    const depth=path.length
    try {
      // SubgraphNode.getInputLink resolves an inner *output*. For a promoted
      // input, follow the actual incoming edge in its enclosing graph.
      const link=node.graph?.getLink?.(node.inputs[slot].link) ?? node.getInputLink?.(slot)
      let from=link?.origin_id!=null && node.graph?.getNodeById
        ? node.graph.getNodeById(link.origin_id) : node.getInputNode?.(slot)
      let port=link?.origin_slot ?? 0
      // A promoted input is fed by the enclosing subgraph instance, or by its
      // local widget when the external socket isn't wired.
      if (String(link?.origin_id)==='-10' || String(from?.id)==='-10') {
        const host=hostFor(node.graph)
        const v=innerValue ?? value(node,node.inputs[slot].name)
        if (host?.inputs?.[port]?.link!=null) return wire(host,port,v)
        return typeof v==='string'?{text:v}:waiting
      }
      while (from?.isSubgraphNode?.()) {
        if (path.includes(from)) return waiting
        path.push(from)
        const edge=from.resolveSubgraphOutputLink?.(port)
        from=edge?.outputNode
        port=edge?.link?.origin_slot ?? 0
      }
      if (!from) return waiting
      if (port!==0 && from.mode!==4) return waiting
      return visit(from)
    } catch {
      // LiteGraph temporarily detaches nodes while rewiring / restoring.
      return waiting
    } finally {
      path.length=depth
    }
  }

  function source(node:ChainNode,kind:string):Reading {
    let incomplete:Reading|undefined
    let lastRun=false, blind=false, needsRun=false
    const text=textSource(kind,name=>{
      const slot=node.inputs?.findIndex(i=>i.name===name) ?? -1
      if (slot<0 || node.inputs?.[slot].link==null) return value(node,name)
      const r=wire(node,slot)
      if (r.blind) blind=true
      if (r.lastRun) lastRun=true
      if (r.pending) {
        incomplete=r
        if (r.runtime) needsRun=true
        // A computed field should not hide the rest of a Format Text template.
        if (kind!=='StringFormat' || !name.startsWith('values.')) return
      }
      return r.text
    })
    if (incomplete) return {text:text ?? incomplete.text,pending:true,runtime:needsRun,lastRun,blind}
    return text===undefined?waiting:{text,lastRun,blind}
  }

  function builder(node:ChainNode):Reading {
    const separator=String(value(node,'separator') ?? '. ')
    const enabled=value(node,'enabled')!==false
    let prompt='', pending=false, needsRun=false, lastRun=false, blind=false
    for (const {input,index,n} of stringPorts(node)) {
      if (!enabled && n!==1 || input.link==null) continue
      const r=wire(node,index)
      let fragment=r.text
      if (r.blind) blind=true
      if (r.lastRun) lastRun=true
      if (r.runtime && !r.blind) {
        if (node===root) runtime.push(input.name)
        const saved=received.get(node)?.get(input.name)
        if (saved && saved.link===input.link) {
          fragment=saved.text
          lastRun=true
        } else {
          pending=true
          needsRun=true
        }
      } else if (r.pending) pending=true
      prompt=n===1?fragment:append(prompt,fragment,separator)
    }
    if (node===root) incoming=prompt
    if (enabled && !value(node,'strings_only')) {
      const scope=value(node,'wildcard')
      const hidden=concealed.has(node)
      if (hidden) blind=true
      if (scope && !hidden && draws.get(node)?.wildcard!==scope) pending=true
      const text=hidden?'[Hidden pick]':typeof scope==='string' && scope
        ?wildcardText(node,scope):String(value(node,'text') ?? '')
      prompt=append(prompt,text,separator)
    }
    return {text:prompt,pending,runtime:needsRun,lastRun,blind}
  }

  function visit(node:ChainNode):Reading {
    if (active.has(node)) return {text:'[cycle]',pending:true}
    const cached=path.length ? undefined : cache.get(node)
    if (cached) return cached
    active.add(node)
    const kind=node.comfyClass || node.type || ''
    let out:Reading
    if (node.mode===2) out={text:''}
    else if (node.mode===4) out=wire(node,node.inputs?.findIndex(i=>i.type==='STRING'||i.name==='string_in') ?? -1)
    else if (kind==='Reroute' || kind==='Reroute (rgthree)') out=wire(node,0)
    else if (kind==='BasementPromptBuilder') out=builder(node)
    else out=source(node,kind)
    active.delete(node)
    if (!path.length) cache.set(node,out)
    return out
  }

  const result=visit(root)
  if (root.mode===4) incoming=result.text
  return {incoming,added:result.text.slice(incoming.length),pending:!!result.pending,
    ...(runtime.length?{runtime}:{}),...(result.lastRun?{lastRun:true}:{})}
}

export function previewParts(node:ChainNode) {
  return readChain(node)
}

export function previewChain(node:ChainNode):string {
  const {incoming,added}=previewParts(node)
  return incoming+added
}
