import '../selectors/register'
import { createRoot, type Root } from 'react-dom/client'
import { app } from '../../scripts/app.js'
import { EDITOR } from './copies'
import { editorHost } from './host'
import { Editor } from './Editor'
import styles from './style.css?inline'

const title = 'Basement Node ID Editor'
// Both entry points use the same isolated React tree and copy-only host.
export function createIdEditor(active: () => boolean) {
  const root = document.createElement('div')
  root.dataset.basementIds = ''
  root.dataset.captureWheel = 'true'
  root.style.cssText = 'width:100%;height:100%;min-height:var(--basement-editor-height,0);overflow:hidden;pointer-events:auto;contain:strict'
  const shadow = root.attachShadow({mode:'open'})
  const sheet = document.createElement('style')
  sheet.textContent = styles
  const slot = document.createElement('section')
  slot.setAttribute('aria-label', title)
  shadow.append(sheet, slot)
  for (const event of ['pointerdown','mousedown','touchstart','wheel','keydown','keyup','dblclick','contextmenu']) {
    root.addEventListener(event, e => e.stopPropagation())
  }
  let mount: Root | undefined
  return {
    element: root,
    mount() {
      if (mount) return
      mount = createRoot(slot)
      mount.render(<Editor host={editorHost(active)}/>)
    },
    unmount() {
      mount?.unmount()
      mount = undefined
    }
  }
}

app.registerExtension({
  name: 'Basement.NodeIDEditor',
  registerCustomNodes() {
    class EditorNode extends window.LGraphNode {
      static title = title
      static category = 'Basement'
      private editor: ReturnType<typeof createIdEditor>
      private frame = 0
      constructor(label?: string) {
        super(label || title)
        this.isVirtualNode = true
        this.serialize_widgets = false
        this.editor = createIdEditor(() => !!this.graph && this.graph === app.rootGraph)
        const widget = this.addDOMWidget('id_editor', 'div', this.editor.element, {
          serialize:false, hideInPanel:true, hideOnZoom:false, socketless:true,
          getMinHeight: () => 380,
        })
        const size = widget.computeLayoutSize.bind(widget)
        widget.computeLayoutSize = (...args) => ({...size(...args), minWidth: 444})
        this.setSize([564,574])
      }
      onAdded() {
        cancelAnimationFrame(this.frame)
        this.frame = requestAnimationFrame(() => {
          if (this.graph) this.editor.mount()
        })
      }
      onRemoved() {
        cancelAnimationFrame(this.frame)
        this.editor.unmount()
      }
    }
    window.LiteGraph.registerNodeType(EDITOR, EditorNode)
    EditorNode.category = 'Basement'
  },
  beforeRegisterVueAppNodeDefs(defs: {name: string}[]) {
    // Only filter the catalog. Older workflows still need the registered class.
    const index = defs.findIndex(def => def.name === EDITOR)
    if (index >= 0) defs.splice(index, 1)
  }
})
