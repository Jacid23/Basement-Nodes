import { afterEach, expect, it, vi } from 'vitest'
import { extension } from './comfy_app_stub.js'
import '../web/basement_id_editor.js'

afterEach(() => vi.unstubAllGlobals())

it('keeps the legacy ID editor loadable while removing just its Vue catalog entry', () => {
  const registerNodeType = vi.fn()
  vi.stubGlobal('LGraphNode', class {})
  vi.stubGlobal('LiteGraph', {registerNodeType})
  const editor = extension.current
  editor.registerCustomNodes()
  expect(registerNodeType).toHaveBeenCalledWith('BasementNodeIDEditor',expect.any(Function))
  const preview = {name:'BasementLivePreview'}, other = {name:'ThirdPartyEditor'}
  const defs=[preview,{name:'BasementNodeIDEditor'},other]
  editor.beforeRegisterVueAppNodeDefs(defs)
  editor.beforeRegisterVueAppNodeDefs(defs)
  expect(defs).toEqual([preview,other])
  expect(registerNodeType.mock.calls[0][1].title).toBe('Basement Node ID Editor')
})
