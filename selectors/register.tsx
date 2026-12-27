import { createRoot, type Root } from 'react-dom/client'
import { app } from '../../scripts/app.js'
import { Strip } from './Strip'
import { PromptBuilder } from './PromptBuilder'
import { WildcardLever } from './WildcardLever'
import { concealed, registerBuilder, selection, type Block, type Preset, type RollGraph } from './rolls'
import { recordDraw, recordStrings, type ChainNode, type Draw } from './chainPreview'
import { refreshPrompts } from './livePrompt'
import { syncStringPorts } from './stringPorts'
import { PresetImporter } from './PresetImporter'
import { controls, refresh, subscribe, type Catalog, type Field, type Selection, type Snapshot } from './catalog'
import styles from './style.css?inline'
import machineStyles from './lever.css?inline'

type Widget = {
  hidden?: boolean; type?: string; options?: {values?:string[]; hideInPanel?:boolean}
  computeSize?: () => number[]
  name: string; value: string | boolean; callback?: (...args: any[]) => void}
type Node = {
  comfyClass: string
  mode?:number
  getInputNode?(slot:number):ChainNode|null
  widgets: Widget[]
  inputs?: {name: string; label?:string; link?: number | null; widget?:object}[]
  outputs?: {name:string; label?:string}[]
  addInput?(name:string, type:string, options?:object):unknown
  removeInput?(index: number): void
  properties?: {scenePaused?:Selection; sceneSavedOptions?:Snapshot; promptPreset?:Preset; promptScope?:string; promptLever?:boolean}
  graph?: RollGraph
  size: number[]
  setSize(size: number[]): void
  setDirtyCanvas(bg: boolean, fg: boolean): void
  onWidgetChanged?(key: string, value: Widget['value'], old: Widget['value'], w: Widget): void
  onConfigure?(...args: any[]): void
  onConnectionsChange?(...args:any[]):void
  onExecuted?(message: {caption?:string[]; draw?:Draw[]; strings?:Record<string,string>[]}): void
  onAdded?(...args: any[]): void
  onRemoved?(...args: any[]): void
  addDOMWidget(name: string, type: string, el: HTMLElement, options: object): {
    computeLayoutSize(...args: unknown[]): object
  }
}

const kinds: Record<string, Field[]> = {
  BasementSceneLoader:controls,
  BasementCameraLighting:['framing', 'camera_angle', 'composition', 'lighting'],
  BasementLocation:['location'],
}

export function installStrip(node: Node) {
  if (node.comfyClass === 'BasementWildcardLever') {
    mount(node, [], [406,257,504,350], catalog=><WildcardLever node={node} catalog={catalog}/>)
    return
  }
  if (node.comfyClass === 'BasementPresetImporter') return installImporter(node)
  if (node.comfyClass === 'BasementPromptBuilder') return installBuilder(node)
  const fields = kinds[node.comfyClass]
  if (!fields) return
  const combos = node.widgets.filter(w => fields.includes(w.name as Field))
  if (combos.length !== fields.length) return
  const combined = node.comfyClass === 'BasementSceneLoader'
  const snapshot = node.widgets.find(w => w.name === 'saved_options')
  if (snapshot) hideInput(node, snapshot)
  if (combined) for (const combo of combos) hideInput(node, combo)
  const camera = fields.length > 1
  const render = mount(node, combos, combined ? [412,445,540,645] : camera ? [382,150,480,380] : [300,116,380,250], strip)
  function choose(field: Field, value: string, pause = false) {
    const combo = combos.find(w => w.name === field)!
    const old = String(combo.value)
    if (old === value && !node.properties?.scenePaused?.[field]) return
    node.graph?.beforeChange?.()
    try {
      node.properties ??= {}
      const paused = node.properties.scenePaused ??= {}
      if (pause) paused[field] = old
      else delete paused[field]
      combo.value = value
      combo.callback?.(value)
      node.onWidgetChanged?.(field, value, old, combo)
      node.setDirtyCanvas(true,true)
      render()
    } finally {
      node.graph?.afterChange?.()
    }
  }
  function strip(catalog: Catalog|undefined, error: boolean) {
    const values: Selection = {}
    const saved: Snapshot = {}
    // Some frontend builds reset hidden text inputs while restoring a graph.
    let previous: Snapshot = node.properties?.sceneSavedOptions ?? {}
    try { previous = {...JSON.parse(String(snapshot?.value || '{}')), ...previous} } catch { /* Older graphs have no snapshot. */ }
    const paused = node.properties?.scenePaused ?? {}
    for (const combo of combos) {
      const key = combo.name as Field
      values[key] = String(combo.value || 'None')
      const current = values[key] === 'None' ? paused[key] : values[key]
      const choices = catalog?.items.filter(i => i.field === key)
      const item = choices?.find(i => i.value === current)
      if (item) saved[key] = {value:item.value, text:item.text}
      else if (current && previous[key]?.value === current) saved[key] = previous[key]
      if (choices && combo.options && Array.isArray(combo.options.values)) {
        const menu = ['None', ...choices.map(i => i.value)]
        if (current && !menu.includes(current)) menu.push(current)
        combo.options.values = menu
      }
    }
    if (snapshot && catalog) {
      const json = JSON.stringify(saved)
      if (snapshot.value !== json) snapshot.value = json
      node.properties ??= {}
      if (Object.keys(saved).length) node.properties.sceneSavedOptions = saved
      else delete node.properties.sceneSavedOptions
    }
    return <Strip {...{fields, values, choose, saved, paused, catalog, error}}/>
  }
}

function installImporter(node: Node) {
  let caption = ''
  const render = mount(node, [], [340,119,404,206], catalog =>
    <PresetImporter catalog={catalog} caption={caption}/>)
  const previous = node.onExecuted
  node.onExecuted = function(message) {
    previous?.call(this,message)
    caption = message.caption?.[0] || ''
    render()
  }
}

function installBuilder(node: Node) {
  const widgets = node.widgets.filter(w=>['text','enabled','separator','wildcard','strings_only'].includes(w.name))
  if (widgets.length < 3) return
  for (const w of widgets) hideInput(node, w)
  let scheduled=false
  function syncPorts() {
    if (scheduled) return
    scheduled=true
    // Wait for both ends of the drag (or workflow load) to finish updating.
    queueMicrotask(()=>{
      scheduled=false
      if (node.graph) syncStringPorts(node)
      refreshPrompts()
    })
  }
  syncStringPorts(node)
  const value = (name:string) => widgets.find(w=>w.name===name)?.value
  let last:Draw|undefined
  const drawBuilder = mount(node, widgets, [392,360,478,446], (catalog, error) =>
    <PromptBuilder text={String(value('text'))} separator={String(value('separator'))} enabled={!!value('enabled')}
      strings_only={widgets.some(w=>w.name==='strings_only')?!!value('strings_only'):undefined}
      node={node} scope={node.properties?.promptScope || ''} armed={node.properties?.promptLever===true}
      hidden={concealed.has(node)} reveal={()=>{concealed.delete(node); render()}}
      wildcard={String(value('wildcard')||'')} last={last}
      preset={node.properties?.promptPreset} change={change} catalog={catalog} error={error}/>)
  function render() {
    drawBuilder()
    refreshPrompts()
  }
  const {onAdded,onRemoved,onExecuted,onConfigure,onConnectionsChange} = node
  node.onConnectionsChange = function(...args) {
    const result = onConnectionsChange?.apply(this,args)
    syncPorts()
    return result
  }
  let detach:(()=>void)|undefined
  node.onAdded = function(...args) {
    onAdded?.apply(this,args)
    syncPorts()
    detach ??= registerBuilder({
      node, render,
      graph:()=>node.graph,
      current:()=>{
        const p = node.properties
        if (node.mode || p?.promptLever!==true || !p.promptScope || !value('enabled') || value('wildcard') || value('strings_only')) return
        return {scope:p.promptScope, preset:p.promptPreset}
      },
      apply:item=>change(selection(item),true),
    })
  }
  node.onRemoved = function(...args) {
    detach?.()
    detach = undefined
    onRemoved?.apply(this,args)
  }
  node.onConfigure = function(...args) {
    last = undefined
    concealed.delete(node)
    recordDraw(node)
    recordStrings(node)
    // Older workflows have a blank preview widget where the new toggle lives.
    const only = widgets.find(w=>w.name==='strings_only')
    if (only && typeof only.value!=='boolean') only.value=false
    onConfigure?.apply(this,args)
    syncPorts()
  }
  node.onExecuted = function(message) {
    onExecuted?.call(this,message)
    if (message.strings?.length===1) recordStrings(node,message.strings[0])
    else recordStrings(node)
    refreshPrompts()
    const draw = message.draw?.[0]
    if (!draw || draw.wildcard!==value('wildcard')) return
    last = draw
    recordDraw(node,draw)
    render()
  }
  function change(patch: Partial<Block>, batch=false) {
    if (!batch) node.graph?.beforeChange?.()
    try {
      node.properties ??= {}
      if (patch.scope!==undefined) node.properties.promptScope = patch.scope
      if (patch.armed!==undefined) node.properties.promptLever = patch.armed
      if (patch.wildcard!==undefined && patch.wildcard!==value('wildcard')) {
        last = undefined
        recordDraw(node)
      }
      if ('preset' in patch) {
        if (patch.preset) node.properties.promptPreset = patch.preset
        else delete node.properties.promptPreset
      }
      for (const w of widgets) {
        const next = patch[w.name as Exclude<keyof Block,'preset'>]
        if (next === undefined || w.value===next) continue
        const previous = w.value
        w.value = next
        w.callback?.(next)
        node.onWidgetChanged?.(w.name, next, previous, w)
      }
      node.setDirtyCanvas(true,true)
      render()
    } finally { if (!batch) node.graph?.afterChange?.() }
  }
}

function hideInput(node:Node, w:Widget) {
  w.hidden = true
  const i = node.inputs?.findIndex(input => input.name === w.name && input.widget && input.link == null) ?? -1
  if (i >= 0) node.removeInput?.(i)
  w.computeSize = () => [0, -4]
  if (w.options) w.options.hideInPanel = true
}

function mount(node:Node, widgets:Widget[], [minWidth,minHeight,width,height]:number[],
               content:(catalog:Catalog|undefined, error:boolean)=>React.ReactNode) {
  const host = document.createElement('div')
  host.dataset.basementExamples = node.comfyClass
  host.dataset.captureWheel = 'true'
  host.style.cssText = 'width:100%;height:100%;pointer-events:auto;'
  for (const event of ['pointerdown','mousedown','touchstart','wheel','keydown','keyup','dblclick','contextmenu']) {
    host.addEventListener(event, e => e.stopPropagation())
  }
  const shadow = host.attachShadow({mode:'open'})
  const css = document.createElement('style')
  css.textContent = node.comfyClass==='BasementWildcardLever' ? styles+machineStyles : styles
  const slot = document.createElement('section')
  shadow.append(css, slot)
  const widget = node.addDOMWidget('examples','div',host,{
    serialize:false, hideInPanel:true, hideOnZoom:false, socketless:true, getMinHeight:()=>minHeight,
  })
  const layout = widget.computeLayoutSize.bind(widget)
  widget.computeLayoutSize = (...args) => ({...layout(...args), minWidth})
  node.setSize([Math.max(node.size[0],width), Math.max(node.size[1],height)])
  let root: Root | undefined
  let catalog: Catalog | undefined
  let error = false
  let detach: (() => void) | undefined
  const render = () => root?.render(content(catalog,error))
  for (const combo of widgets) {
    const callback = combo.callback
    combo.callback = function(...args) {
      const result = callback?.apply(this,args)
      render()
      return result
    }
  }
  const {onAdded, onRemoved, onConfigure} = node
  node.onAdded = function(...args) {
    onAdded?.apply(this,args)
    root ??= createRoot(slot)
    detach ??= subscribe(data => {catalog = data; error = false; render()})
    refresh().catch(() => {error = true; render()})
    render()
  }
  node.onRemoved = function(...args) {
    detach?.()
    detach = undefined
    root?.unmount()
    root = undefined
    onRemoved?.apply(this,args)
  }
  node.onConfigure = function(...args) {
    onConfigure?.apply(this,args)
    render()
  }
  return render
}

app.registerExtension({
  name:'Basement.VisualSelectors', nodeCreated:installStrip,
  beforeRegisterVueAppNodeDefs(defs: {name:string}[]) {
    for (const old of ['BasementCameraLighting','BasementLocation']) {
      const index = defs.findIndex(d => d.name === old)
      if (index >= 0) defs.splice(index, 1)
    }
  },
})
