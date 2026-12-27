import { controls, names, type Field, type Item } from './catalog'

export type Preset = {field:Field; value:string; label:string; group:string}
export type Block = {
  text:string; separator:string; enabled:boolean; preset?:Preset; strings_only?:boolean
  scope:string; armed:boolean; wildcard:string
}
export type Range = {key:string; name:string; field:Field; group:string|null; items:Item[]}

function lineNumber(range:Range) {
  const line = range.items[0].folder?.match(/^Line (\d+)/)
  return line ? Number(line[1]) : Number.MAX_SAFE_INTEGER
}

export function inRange(item:Item, {field,group}:Pick<Range,'field'|'group'>) {
  if (item.field!==field) return false
  if (group!==null) return item.group===group
  // Numbered custom folders are independent choices, even when leaf names match.
  return field!=='custom' || !item.folder?.startsWith('Line ')
}

export function ranges(items:Item[]): Range[] {
  const result:Range[] = []
  for (const field of [...controls,'custom'] as Field[]) {
    const pool = items.filter(i=>i.field===field)
    if (!pool.length) continue
    const groups = [...new Set(pool.map(i=>i.group))]
    const broad = pool.filter(i=>inRange(i,{field,group:null}))
    if (broad.length) result.push({key:JSON.stringify([field,null]),name:names[field],field,group:null,items:broad})
    if (groups.length===1 && field!=='custom' && groups[0]==='General') continue
    for (const group of groups) {
      const name = field==='custom' && group.startsWith('Line ') ? group : names[field]+' / '+group
      result.push({key:JSON.stringify([field,group]),name,field,group,
        items:pool.filter(i=>i.group===group)})
    }
  }
  return result.sort((a,b)=>lineNumber(a)-lineNumber(b))
}

export function selection({field,value,label,group,text}:Item) {
  if (field==='theme') throw Error('Theme covers cannot be used as prompts.')
  return {preset:{field,value,label,group}, text}
}

export type RollGraph = {
  rootGraph?:RollGraph; nodes?:{mode?:number;subgraph?:RollGraph}[]
  beforeChange?():void; afterChange?():void
}
type Entry = {
  node:object
  graph():RollGraph|undefined
  render():void
  current(): {scope:string; preset?:Preset}|undefined
  apply(item:Item):void
}
export type Slot = {entry:Entry; range:Range; item?:Item}
const entries = new Set<Entry>()
export const concealed = new WeakSet<object>()
export function hiddenBuilders(graph:RollGraph|undefined) {
  return [...entries].filter(entry=>{
    const owner = entry.graph()
    return graph && owner && (owner.rootGraph || owner)===(graph.rootGraph || graph) && concealed.has(entry.node)
  })
}
export function reveal(graph:RollGraph|undefined) {
  for (const entry of hiddenBuilders(graph)) {
    concealed.delete(entry.node)
    entry.render()
  }
}
export function registerBuilder(entry:Entry) {
  entries.add(entry)
  return ()=>{entries.delete(entry)}
}

// Visit only subgraphs used by enabled nodes. An unused definition may still be registered.
function activeGraphs(graph:RollGraph) {
  const reachable = new Set([graph.rootGraph || graph])
  for (const current of reachable) {
    for (const n of current.nodes || []) if (!n.mode && n.subgraph) reachable.add(n.subgraph)
  }
  return reachable
}

export function eligible(graph:RollGraph|undefined, choices:Range[]): Slot[] {
  if (!graph) return []
  const active = activeGraphs(graph)
  const slots:Slot[] = []
  for (const entry of entries) {
    const owner = entry.graph()
    if (!owner || !active.has(owner)) continue
    const state = entry.current()
    const range = state && choices.find(r=>r.key===state.scope)
    if (range) slots.push({entry, range, item:range.items.find(i=>i.field===state?.preset?.field && i.value===state?.preset?.value)})
  }
  return slots
}

export function roll(graph:RollGraph, choices:Range[], blind:boolean) {
  const picks = eligible(graph,choices).map(({entry,range,item})=>{
    const pool = range.items.length>1 ? range.items.filter(i=>i!==item) : range.items
    return {entry,range,item:pool[Math.floor(Math.random()*pool.length)]}
  })
  if (picks.length) {
    const root = graph.rootGraph || graph
    root.beforeChange?.()
    try {
      for (const pick of picks) {
        if (blind) concealed.add(pick.entry.node)
        else concealed.delete(pick.entry.node)
        pick.entry.apply(pick.item)
      }
    }
    finally { root.afterChange?.() }
  }
  return picks
}
