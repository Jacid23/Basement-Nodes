import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from './comfy_api_stub.js'
import { installStrip } from '../selectors/register.tsx'

const items = ['Station', 'Garden'].map(label => ({
  field:'location', label, value:label, text:'At the ' + label, group:'General', thumb:label
}))

function setup(combined = false) {
  const callback = vi.fn()
  const combo = {name:'location', value:'None', callback}
  let host
  const node = {
    comfyClass:'BasementLocation', widgets:[combo], size:[400,300],
    graph:{beforeChange:vi.fn(),afterChange:vi.fn()},
    setDirtyCanvas:vi.fn(), setSize:vi.fn(), onWidgetChanged:vi.fn(),
    addDOMWidget(name,type,element,options) {
      expect(options.serialize).toBe(false)
      host = element
      document.body.appendChild(host)
      return {computeLayoutSize:() => ({})}
    }
  }
  if (combined === 'builder') {
    node.comfyClass = 'BasementPromptBuilder'
    node.widgets = [{name:'text',value:''}, {name:'separator',value:'. '}, {name:'enabled',value:true},
      {name:'wildcard',value:''}, {name:'strings_only',value:false}]
    node.inputs = [{name:'string_in'}]
  } else if (combined) {
    node.comfyClass = 'BasementSceneLoader'
    for (const name of ['framing', 'camera_angle', 'composition', 'lighting']) {
      node.widgets.push({name, value:'None'})
    }
    node.widgets.push({name:'saved_options', value:'{}'})
  }
  installStrip(node)
  node.onAdded()
  return {node, combo, callback, find:selector => host.shadowRoot.querySelector(selector)}
}

beforeEach(() => {
  api.fetchApi.mockResolvedValue({ok:true,json:async()=>({items})})
  HTMLDialogElement.prototype.showModal = function(){this.open=true}
  HTMLDialogElement.prototype.close = function(){this.open=false}
})

it('supports one editable preset per builder, with separate pause and separator controls', async () => {
  const custom = {...items[0], field:'custom', group:'Transit', value:'["Transit","Station"]'}
  api.fetchApi.mockResolvedValue({ok:true,json:async()=>({items:[...items,custom]})})
  const {node,find} = setup('builder')
  try {
    await vi.waitFor(() => expect(find('.builder .browse')).toBeTruthy())
    expect(node.inputs).toEqual([{name:'string_in',label:'String In'}])
    expect(node.widgets.every(w=>w.hidden)).toBe(true)
    find('.browse').click()
    await vi.waitFor(() => expect(find('.cards button b')?.textContent).toContain('Station'))
    find('.cards button').click()
    find('dialog').dispatchEvent(new Event('close'))
    await vi.waitFor(() => expect(find('.builder textarea').value).toBe(custom.text))
    expect(node.properties.promptPreset.value).toBe(custom.value)
    const field = find('.builder textarea')
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field,'My edits')
    field.dispatchEvent(new Event('input',{bubbles:true}))
    const join = find('.joins select')
    join.value='\\n\\n'
    join.dispatchEvent(new Event('change',{bubbles:true}))
    find('.switch').click()
    expect(node.widgets.map(w=>w.value)).toEqual(['My edits','\\n\\n',false,'',false])
    node.onConfigure()
    await vi.waitFor(() => expect(find('.builder input').value).toBe('\\n\\n'))
    expect(find('.builder textarea').value).toBe('My edits')
    find('.switch').click()
    expect(node.widgets[2].value).toBe(true)
    expect(node.graph.beforeChange.mock.calls.length).toBe(node.graph.afterChange.mock.calls.length)
  } finally {node.onRemoved()}
})

it('restores the fragment and lever settings after joining strings only from the preset menu',async()=>{
  const {node,find}=setup('builder')
  const choose=value=>{
    const picker=find('.toolbar select')
    picker.value=value
    picker.dispatchEvent(new Event('change',{bubbles:true}))
  }
  try {
    const group='["location",null]'
    await vi.waitFor(()=>expect(find('.toolbar select')?.options.length).toBeGreaterThan(2))
    choose(group)
    await vi.waitFor(()=>expect(find('.step').disabled).toBe(false))
    find('.step').click()
    await vi.waitFor(()=>expect(find('.builder textarea').value).toContain('At the'))
    const original=find('.builder textarea').value
    find('.preview-tools .roll-options button:nth-child(2)').click()
    await vi.waitFor(()=>expect(node.properties.promptLever).toBe(true))
    choose('only')
    await vi.waitFor(()=>expect(find('.chosen')).toBeNull())
    expect(find('.builder textarea')).toBeNull()
    expect(find('.joins input')).toBeTruthy()
    await vi.waitFor(()=>expect(find('.chain-text').textContent).toBe(''))
    choose('restore')
    await vi.waitFor(()=>expect(find('.builder textarea')?.value).toBe(original))
    await vi.waitFor(()=>expect(find('.chain-text').textContent).toBe(original))
    expect(find('.toolbar select').value).toBe(group)
    expect(find('.roll-options button[aria-pressed=true]').textContent).toBe('Lever')
    expect(find('.toolbar + .chosen')).toBeTruthy()
    expect(find('.joins + .chain + .preview-tools')).toBeTruthy()
  } finally {node.onRemoved()}
})

it('shows live accumulated text and passes through a visibly disabled builder',async()=>{
  const a=setup('builder'), b=setup('builder')
  b.node.inputs[0].link=1
  b.node.getInputNode=()=>a.node
  try {
    await vi.waitFor(()=>expect(a.find('.builder textarea')).toBeTruthy())
    for (const [builder,text] of [[a,'First'],[b,'Second']]) {
      const field=builder.find('.builder textarea')
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(field,text)
      field.dispatchEvent(new Event('input',{bubbles:true}))
    }
    await vi.waitFor(()=>expect(b.find('.chain-text').textContent).toBe('First. Second'))
    expect(b.find('.chain-text em').textContent).toBe('First')
    expect(b.find('.chain-text strong').textContent).toBe('. Second')
    b.find('.switch').click()
    await vi.waitFor(()=>expect(b.find('.builder').dataset.enabled).toBe('false'))
    expect(b.find('.chosen').hasAttribute('inert')).toBe(true)
    expect(b.find('.chain-text').textContent).toBe('First')
    expect(b.find('.builder textarea').value).toBe('Second')
    b.find('.switch').click()
    await vi.waitFor(()=>expect(b.find('.chain-text').textContent).toBe('First. Second'))
  } finally {a.node.onRemoved();b.node.onRemoved()}
})

it('keeps custom groups out of the five scene controls and count', async () => {
  api.fetchApi.mockResolvedValue({ok:true,json:async()=>({items:[...items,{...items[0],field:'custom'}]})})
  const {node,find} = setup(true)
  try {
    await vi.waitFor(() => expect(find('.toolbar button span')?.textContent).toBe('2'))
    expect(find('.strip').children).toHaveLength(5)
  } finally {node.onRemoved()}
})
afterEach(() => {
  document.body.replaceChildren()
  delete HTMLDialogElement.prototype.showModal
  delete HTMLDialogElement.prototype.close
})

it('stores the selected thumbnail in the native input and clears back to None', async () => {
  const {node, combo, callback, find} = setup()
  try {
    await vi.waitFor(() => expect(find('.strip button')?.disabled).toBe(false))
    find('.strip button').click()
    await vi.waitFor(() => expect(find('.cards button')).toBeTruthy())
    find('.cards button').click()
    expect(combo.value).toBe('Station')
    expect(callback).toHaveBeenCalledWith('Station')
    expect(node.onWidgetChanged).toHaveBeenCalledWith('location','Station','None',combo)
    await vi.waitFor(() => expect(find('footer button').disabled).toBe(false))
    find('footer button').click()
    expect(combo.value).toBe('None')
    expect(node.graph.beforeChange).toHaveBeenCalledTimes(2)
    expect(node.graph.afterChange).toHaveBeenCalledTimes(2)
  } finally {node.onRemoved()}
})
it('mirrors native picks and restored workflow values without writing to the graph', async () => {
  const {node, combo, find} = setup()
  try {
    combo.value='Garden'
    node.onConfigure()
    await vi.waitFor(() => expect(find('.caption')?.textContent).toContain('Garden'))
    combo.value='Station'
    combo.callback('Station')
    await vi.waitFor(() => expect(find('.caption')?.textContent).toContain('Station'))
    expect(node.graph.beforeChange).not.toHaveBeenCalled()
  } finally {node.onRemoved()}
})

it('shows how the five controls feed the four existing outputs without selecting cards', async () => {
  const {node, find} = setup(true)
  try {
    await vi.waitFor(() => expect(find('.strip button')?.disabled).toBe(false))
    const ports = ['camera', 'camera', 'camera', 'lighting', 'location']
    const strip = find('.strip')
    expect([...strip.querySelectorAll('.caption small')].map(el => el.textContent)).toEqual(ports)
    find('.toolbar button').click()
    await vi.waitFor(() => expect(find('.routes')).toBeTruthy())
    const tabs = find('nav[aria-label="Prompt controls"]').querySelectorAll('button')
    expect(tabs).toHaveLength(5)
    for (const [index, tab] of tabs.entries()) {
      tab.click()
      await vi.waitFor(() => expect(tab.getAttribute('aria-pressed')).toBe('true'))
      const guide = find('.routes')
      expect([...guide.querySelectorAll('b')].map(el => el.textContent)).toEqual([ports[index], 'prompt'])
      expect(guide.textContent).toContain(index < 3 ? 'Framing + Camera angle + Composition' : tab.textContent)
    }
    expect(node.graph.beforeChange).not.toHaveBeenCalled()
  } finally {node.onRemoved()}
})

it('keeps the saved prompt after reopening a combined loader with a missing card', async () => {
  const {node, combo} = setup(true)
  try {
    const snapshot = node.widgets.find(w => w.name === 'saved_options')
    const location = {value:'Archived garden', text:'At the secluded garden'}
    combo.value = location.value
    node.properties = {sceneSavedOptions:{location}}
    node.onConfigure()
    await vi.waitFor(() => expect(JSON.parse(snapshot.value)).toEqual({location}))
    expect(node.graph.beforeChange).not.toHaveBeenCalled()
    combo.value = 'None'
    combo.callback('None')
    expect(JSON.parse(snapshot.value)).toEqual({})
    expect(node.properties.sceneSavedOptions).toBeUndefined()
  } finally {node.onRemoved()}
})

it('remembers thumbnail size without changing the workflow and focuses search on open', async () => {
  const storage = new Map()
  vi.stubGlobal('localStorage', {getItem:key => storage.get(key), setItem:(key,value) => storage.set(key,value)})
  const {node, find} = setup(true)
  try {
    await vi.waitFor(() => expect(find('.strip button')?.disabled).toBe(false))
    find('.toolbar button').click()
    const slider = () => find('input[type="range"]')
    await vi.waitFor(() => expect(slider()?.value).toBe('100'))
    expect(slider().getRootNode().activeElement).toBe(find('input[type="search"]'))
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
    setter.call(slider(), '145')
    slider().dispatchEvent(new Event('input', {bubbles:true}))
    await vi.waitFor(() => expect(find('dialog').style.getPropertyValue('--scale')).toBe('1.45'))
    slider().dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true, cancelable:true}))
    expect(find('dialog').open).toBe(false)
    find('dialog').dispatchEvent(new Event('close'))
    await vi.waitFor(() => expect(find('dialog')).toBeNull())
    find('.toolbar button').click()
    await vi.waitFor(() => expect(slider()?.value).toBe('145'))
    find('header button').click()
    await vi.waitFor(() => {
      const file = find('input[type="file"]')
      expect(file).toBeTruthy()
      expect(file.getRootNode().activeElement).toBe(file)
    })
    expect(node.graph.beforeChange).not.toHaveBeenCalled()
  } finally {
    node.onRemoved()
    vi.unstubAllGlobals()
  }
})
