import { createRoot, type Root } from 'react-dom/client'
import { app } from '../../scripts/app.js'
import { Strip } from './Strip'
import { controls, refresh, subscribe, type Catalog, type Field, type Selection, type Snapshot } from './catalog'
import styles from './style.css?inline'

type Widget = {
  hidden?: boolean; type?: string; options?: {values?:string[]; hideInPanel?:boolean}
  computeSize?: () => number[]
  name: string; value: string; callback?: (...args: any[]) => void}
type Node = {
  comfyClass: string
  widgets: Widget[]
  inputs?: {name: string; link?: number | null; widget?:object}[]
  removeInput?(index: number): void
  properties?: {scenePaused?:Selection; sceneSavedOptions?:Snapshot}
  graph?: {beforeChange?(): void; afterChange?(): void}
  size: number[]
  setSize(size: number[]): void
  setDirtyCanvas(bg: boolean, fg: boolean): void
  onWidgetChanged?(key: string, value: string, old: string, w: Widget): void
  onConfigure?(...args: any[]): void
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
  const fields = kinds[node.comfyClass]
  if (!fields) return
  const combos = node.widgets.filter(w => fields.includes(w.name as Field))
  if (combos.length !== fields.length) return
  const combined = node.comfyClass === 'BasementSceneLoader'
  const snapshot = node.widgets.find(w => w.name === 'saved_options')
  for (const w of node.widgets) {
    if (w === snapshot || (combined && combos.includes(w))) {
      w.hidden = true
      const i = node.inputs?.findIndex(input => input.name === w.name && input.widget && input.link == null) ?? -1
      if (i >= 0) node.removeInput?.(i)
      w.computeSize = () => [0, -4]
      if (w.options) w.options.hideInPanel = true
    }
  }
  const host = document.createElement('div')
  host.dataset.basementExamples = node.comfyClass
  host.dataset.captureWheel = 'true'
  host.style.cssText = 'width:100%;height:100%;pointer-events:auto;'
  for (const event of ['pointerdown','mousedown','touchstart','wheel','keydown','keyup','dblclick','contextmenu']) {
    host.addEventListener(event, e => e.stopPropagation())
  }
  const shadow = host.attachShadow({mode:'open'})
  const css = document.createElement('style')
  css.textContent = styles
  const slot = document.createElement('section')
  shadow.append(css, slot)
  const camera = fields.length > 1
  const widget = node.addDOMWidget('examples','div',host,{
    serialize:false, hideInPanel:true, hideOnZoom:false, socketless:true,
    getMinHeight: () => combined ? 445 : camera ? 150 : 116,
  })
  const layout = widget.computeLayoutSize.bind(widget)
  widget.computeLayoutSize = (...args) => ({...layout(...args), minWidth:combined ? 412 : camera ? 382 : 300})
  node.setSize([Math.max(node.size[0],combined ? 540 : camera ? 480 : 380), Math.max(node.size[1],combined ? 645 : camera ? 380 : 250)])
  let root: Root | undefined
  let catalog: Catalog | undefined
  let error = false
  let detach: (() => void) | undefined
  function choose(field: Field, value: string, pause = false) {
    const combo = combos.find(w => w.name === field)!
    const old = combo.value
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
  function render() {
    if (!root) return
    const values: Selection = {}
    const saved: Snapshot = {}
    // Some frontend builds reset hidden text inputs while restoring a graph.
    let previous: Snapshot = node.properties?.sceneSavedOptions ?? {}
    try { previous = {...JSON.parse(snapshot?.value || '{}'), ...previous} } catch { /* Older graphs have no snapshot. */ }
    const paused = node.properties?.scenePaused ?? {}
    for (const combo of combos) {
      const key = combo.name as Field
      values[key] = combo.value || 'None'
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
    root.render(<Strip {...{fields, values, choose, saved, paused, catalog, error}}/>)
  }
  for (const combo of combos) {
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
