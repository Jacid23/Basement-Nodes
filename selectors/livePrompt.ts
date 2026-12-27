import { previewParts, type ChainNode, type Preview } from './chainPreview'

type Target = {name:string; value:unknown; serialize?:boolean}
type Mirror = {before:string; last:string}
const listeners = new Map<ChainNode,(value:Preview)=>void>()
const mirrored = new Map<Target, Mirror>()
let timer:number|undefined
let queued = false

// Only update Comfy's temporary text display. Never write workflow widgets or run a node.
function update() {
  queued = false
  const active = new Set<Target>()
  for (const [node,notify] of listeners) {
    const parts = previewParts(node)
    notify(parts)
    if (parts.pending || !node.getOutputNodes) continue
    for (const target of node.getOutputNodes(0) || []) {
      if ((target?.comfyClass || target?.type)!=='PreviewAny' || target.mode) continue
      const source = target.inputs?.findIndex(i=>i.name==='source') ?? -1
      if (source<0 || target.getInputNode?.(source)!==node) continue
      const field = target.widgets?.find(w=>w.name==='preview_text' && w.serialize===false)
      if (!field || typeof field.value!=='string') continue
      const value = parts.incoming+parts.added
      active.add(field)
      if (field.value===value) continue
      const old = mirrored.get(field)
      const before = old && field.value===old.last ? old.before : field.value
      mirrored.set(field,{before,last:value})
      field.value = value
    }
  }
  for (const [field,{before,last}] of mirrored) {
    if (active.has(field)) continue
    if (field.value===last) field.value = before
    mirrored.delete(field)
  }
}

// Coalesce simultaneous changes, including a lever roll, before the next paint.
export function refreshPrompts() {
  if (queued) return
  queued = true
  queueMicrotask(update)
}

export function watchPrompt(node:ChainNode,notify:(value:Preview)=>void) {
  let previous:Preview|undefined
  listeners.set(node,value=>{
    if (previous && previous.incoming===value.incoming && previous.added===value.added &&
        previous.pending===value.pending && previous.lastRun===value.lastRun &&
        previous.runtime?.join()===value.runtime?.join()) return
    previous = value
    notify(value)
  })
  refreshPrompts()
  // External text sources, mute, bypass and undo do not all fire widget events.
  timer ??= window.setInterval(refreshPrompts,250)
  return ()=>{
    listeners.delete(node)
    if (!listeners.size) {
      window.clearInterval(timer)
      timer = undefined
    }
    refreshPrompts()
  }
}
