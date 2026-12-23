import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renamePrompt, EDITOR, validName } from '../id-editor/copies'
import { editorHost } from '../id-editor/host'
import { app } from '../../scripts/app.js'
import { api } from '../../scripts/api.js'
import { backup } from '../id-editor/backup'

vi.mock('../id-editor/backup', () => ({backup:vi.fn()}))

describe('API remapping', () => {
  it('swaps and remaps nested paths without altering literal values', () => {
    const input = {
      1:{class_type:'Prompt',inputs:{text:'1'},_meta:{title:'1'}},
      2:{class_type:'Seed',inputs:{seed:1}},
      '11:3':{class_type:'KSampler',inputs:{seed:['2',0],prompt:['1',1],list:{__value__:['2',0]}}},
      8:{class_type:'Sink',inputs:{data:['11:3',0]}},
      9:{class_type:EDITOR,inputs:{}}
    }
    const result = renamePrompt(input, {1:'2',2:'1','11:3':'11:7'})
    expect(result[9]).toBeUndefined()
    expect(result[1].inputs.seed).toBe(1)
    expect(result[2]).toEqual(input[1])
    expect(result['11:7'].inputs).toEqual({seed:['1',0],prompt:['2',1],list:{__value__:['2',0]}})
    expect(result[8].inputs.data).toEqual(['11:7',0])
    expect(input[8].inputs.data).toEqual(['11:3',0])
  })
  it('rejects duplicates, missing endpoints and an empty graph', () => {
    const source = {class_type:'A',inputs:{}}
    expect(() => renamePrompt({1:source,2:source},{1:'2'})).toThrow(/Duplicate/)
    expect(() => renamePrompt({1:{...source,inputs:{link:['8',0]}}},{})).toThrow(/Broken/)
    expect(() => renamePrompt({},{})).toThrow(/no executable/i)
  })
})

describe('create a new copy only', () => {
  let graph, host
  beforeEach(() => {
    graph = {id:'original',revision:7,nodes:[{id:1,type:'Source'},{id:9,type:EDITOR}],links:[]}
    app.rootGraph = {serialize:()=>graph,clear:vi.fn(),configure:vi.fn()}
    api.storeUserData = vi.fn().mockResolvedValue({ok:true, status:200})
    backup.mockReset()
    host = editorHost(()=>true)
  })
  it('keeps Live Preview in the copy and updates its sampler without touching the original or backup', async () => {
    graph.nodes[0].type = 'KSampler'
    graph.nodes.push({id:7,type:'BasementLivePreview',properties:{basementPreviewSampler:'1'}})
    graph.nodes.push({id:8,type:'BasementLivePreview',properties:{basementPreviewSampler:''}})
    const before=structuredClone(graph)
    await host.create(host.read().stamp,{'original:1':'42'},'workflow','New IDs')
    const copy=api.storeUserData.mock.calls[0][1]
    expect(copy.nodes.map(n=>n.id)).toEqual([42,7,8])
    expect(copy.nodes[1]).toEqual({id:7,type:'BasementLivePreview',properties:{basementPreviewSampler:'42'}})
    expect(copy.nodes[2].properties.basementPreviewSampler).toBe('')
    expect(backup.mock.calls[0][0].graph.nodes[1].properties.basementPreviewSampler).toBe('1')
    expect(graph).toEqual(before)
  })
  it('takes a clean backup and never overwrites a workflow', async () => {
    await host.create(host.read().stamp,{'original:1':'31'},'workflow','New name')
    const [path,doc,opts] = api.storeUserData.mock.calls[0]
    expect(backup.mock.calls[0][0].graph.nodes).toEqual([{id:1,type:'Source'}])
    expect(path).toBe('workflows/New name.json')
    expect(opts.overwrite).toBe(false)
    expect(doc.nodes).toEqual([{id:31,type:'Source'}])
    expect(doc.id).not.toBe(graph.id)
    expect(graph.nodes[0].id).toBe(1)
    expect(graph.nodes).toHaveLength(2)
    expect(app.rootGraph.clear).not.toHaveBeenCalled()
    expect(app.rootGraph.configure).not.toHaveBeenCalled()
  })
  it('blocks stale plans and unexpected file paths', async () => {
    const stamp=host.read().stamp
    graph.nodes[0].id=35
    await expect(host.create(stamp,{},'workflow','Copy')).rejects.toThrow(/changed/)
    expect(validName('../other')).toBe(false)
    expect(validName('aux')).toBe(false)
    expect(validName('file name')).toBe(true)
    expect(api.storeUserData).not.toHaveBeenCalled()
  })
  it('fails closed on backup error and refuses existing files', async () => {
    const stamp=host.read().stamp
    backup.mockRejectedValueOnce(new Error('Storage full'))
    await expect(host.create(stamp,{'original:1':'2'},'workflow','Copy')).rejects.toThrow(/full/)
    expect(api.storeUserData).not.toHaveBeenCalled()
    api.storeUserData.mockResolvedValueOnce({status:409,ok:false})
    await expect(host.create(stamp,{'original:1':'2'},'workflow','Copy')).rejects.toThrow(/exists/)
    expect(api.storeUserData).toHaveBeenCalledTimes(1)
  })
})
