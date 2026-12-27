import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { app } from '../../scripts/app.js'
import { api } from '../../scripts/api.js'
import { concealed, registerBuilder } from '../selectors/rolls'
import { pullStrings } from '../selectors/pullStrings'

const builder = inputs=>({class_type:'BasementPromptBuilder', inputs})
const source = (inputs={})=>({class_type:'CaptionImage', inputs})
const ok = data=>({ok:true, json:async()=>data})
const target = {id:6}
const slots = ['string_in','string_in_2']
let ask, output

beforeEach(()=>{
  output = {
    1:{class_type:'LoadImage',inputs:{image:'source.png'}},
    2:source({image:['1',0]}),
    6:builder({string_in:['2',1],string_in_2:['2',0],string_in_3:['3',0],text:'own fragment'}),
    3:{class_type:'Unused',inputs:{}},
    7:{class_type:'SaveImage',inputs:{images:['6',0]}},
  }
  app.rootGraph = {}
  app.graphToPrompt = vi.fn(async()=>({output}))
  ask = vi.spyOn(window,'confirm').mockReturnValue(true)
  api.fetchApi.mockReset()
})

afterEach(()=>{
  delete app.graphToPrompt
  delete app.rootGraph
  concealed.delete(target)
  vi.restoreAllMocks()
  vi.useRealTimers()
})

it('queues one isolated prompt, sharing only requested ancestors and waiting for its own history',async()=>{
  vi.useFakeTimers()
  const original = structuredClone(output)
  let post
  api.fetchApi.mockImplementationOnce(async(path,options)=>{
    expect(path).toBe('/prompt')
    expect(options.method).toBe('POST')
    expect(ask).toHaveBeenCalledWith(expect.stringMatching(/upstream.*LoadImage, CaptionImage/s))
    post = JSON.parse(options.body)
    return ok({prompt_id:'ticket'})
  }).mockResolvedValueOnce(ok({})).mockImplementationOnce(async path=>{
    expect(path).toBe('/history/ticket')
    const [a,b] = post.partial_execution_targets
    return ok({ticket:{status:{completed:true}, outputs:{[a]:{text:['first']},[b]:{text:['']}}}})
  })
  const requests = Promise.all([pullStrings(target,[...slots,slots[0]]),pullStrings(target,slots)])
  await vi.advanceTimersByTimeAsync(750)
  const expected = {string_in:'first',string_in_2:''}
  expect(await requests).toEqual([expected,expected])
  const [a,b] = post.partial_execution_targets
  expect(post.prompt).toEqual({
    1:output[1],2:output[2],
    [a]:{class_type:'PreviewAny',inputs:{source:['2',1]}},
    [b]:{class_type:'PreviewAny',inputs:{source:['2',0]}},
  })
  expect(output).toEqual(original)
  expect(api.fetchApi).toHaveBeenCalledTimes(3)
  expect(app.graphToPrompt).toHaveBeenCalledTimes(1)
  expect(vi.getTimerCount()).toBe(0)
})

it('returns literal inputs locally and resolves only an exact builder or unique nested builder ID',async()=>{
  output[6] = builder({string_in:'main'})
  output['11:6'] = builder({string_in:'inside'})
  expect(await pullStrings(target,[slots[0]])).toEqual({string_in:'main'})
  output[6] = source({string_in:'wrong kind'})
  expect(await pullStrings(target,[slots[0]])).toEqual({string_in:'inside'})
  output['15:2:6'] = builder({string_in:'other'})
  await expect(pullStrings(target,[slots[0]])).rejects.toThrow(/uniquely/)
  await expect(pullStrings({id:7},[slots[0]])).rejects.toThrow(/uniquely/)
  await expect(pullStrings({},slots)).rejects.toThrow(/Connect/)
  expect(ask).not.toHaveBeenCalled()
  expect(api.fetchApi).not.toHaveBeenCalled()
})

it('abandons mixed pulls on decline without submitting or returning partial data',async()=>{
  output[6].inputs.string_in = 'literal'
  ask.mockReturnValue(false)
  expect(await pullStrings(target,slots)).toEqual({})
  expect(api.fetchApi).not.toHaveBeenCalled()
})

it('blocks unsafe upstream paths, missing links, unrelated sockets and cycles before confirmation',async()=>{
  for (const kind of ['BasementUISave','SaveImage','PreviewImage','VideoExport']) {
    output[1].class_type = kind
    await expect(pullStrings(target,slots)).rejects.toThrow(/output node/)
  }
  output[1] = source({link:['6',0]})
  await expect(pullStrings(target,slots)).rejects.toThrow(/cycle/)
  delete output[1]
  await expect(pullStrings(target,slots)).rejects.toThrow(/missing/)
  await expect(pullStrings(target,['text'])).rejects.toThrow(/socket/)
  expect(ask).not.toHaveBeenCalled()
  expect(api.fetchApi).not.toHaveBeenCalled()
})

it('never exposes a blind pick directly or through a nested builder',async()=>{
  concealed.add(target)
  await expect(pullStrings(target,slots)).rejects.toThrow(/Reveal/)
  concealed.delete(target)
  const hidden = {id:'4'}
  concealed.add(hidden)
  const unregister = registerBuilder({node:hidden,graph:()=>app.rootGraph})
  try {
    output['17:4'] = builder({text:'hidden'})
    output[2] = source({text:['17:4',0]})
    await expect(pullStrings(target,slots)).rejects.toThrow(/Reveal/)
    expect(ask).not.toHaveBeenCalled()
    expect(api.fetchApi).not.toHaveBeenCalled()
  } finally {unregister()}
})

it('reports rejection, interruption and missing results without resubmitting',async()=>{
  api.fetchApi.mockResolvedValueOnce({ok:false})
  await expect(pullStrings(target,slots)).rejects.toThrow(/rejected/)
  for (const job of [{status:{status_str:'error'}},{outputs:{}}]) {
    api.fetchApi.mockResolvedValueOnce(ok({prompt_id:'job'})).mockResolvedValueOnce(ok({job}))
    await expect(pullStrings(target,slots)).rejects.toThrow(/interrupted|single string/)
  }
  expect(api.fetchApi).toHaveBeenCalledTimes(5)
})

it('times out only the pending pull and leaves the queue intact',async()=>{
  vi.useFakeTimers()
  api.fetchApi.mockResolvedValueOnce(ok({prompt_id:'slow'})).mockResolvedValue(ok({}))
  const result = expect(pullStrings(target,slots)).rejects.toThrow(/timed out/)
  await vi.advanceTimersByTimeAsync(121000)
  await result
  expect(api.fetchApi.mock.calls.filter(([path])=>path!=='/history/slow')).toHaveLength(1)
  expect(vi.getTimerCount()).toBe(0)
})
