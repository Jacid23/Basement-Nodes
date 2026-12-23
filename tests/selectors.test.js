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
  if (combined) {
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
