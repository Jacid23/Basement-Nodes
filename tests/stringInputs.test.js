import { expect, it, vi } from 'vitest'
import { previewParts, previewChain, recordStrings, runtimeLinks } from '../selectors/chainPreview'
import { syncStringPorts } from '../selectors/stringPorts'

function node(type,fields={},links={}) {
  const names=Object.keys(links)
  return { comfyClass:type, widgets:Object.entries(fields).map(([name,value])=>({name,value})),
    inputs:names.map((name,i)=>({name,type:'STRING',link:i+1})),getInputNode:i=>links[names[i]] }
}
const raw=value=>node('PrimitiveStringMultiline',{value})
const block=(inputs,fields={})=>node('BasementPromptBuilder',{text:'End',separator:'. ',...fields},inputs)

it('previews linked scene and wardrobe lookups and clears unmatched tags',()=>{
  const scene=raw('diner')
  const era=node('JsonExtractString',{json_string:'{"diner":"retro","hub":"future"}'},{key:scene})
  const tag=node('JsonExtractString',{json_string:'{"retro":"1950s cut","future":"Seamless panels"}'},{key:era})
  const outfit=block({string_in:raw('Blue shirt'),string_in_2:tag},{strings_only:true})
  expect(previewChain(outfit)).toBe('Blue shirt. 1950s cut')
  scene.widgets[0].value='hub'
  expect(previewChain(outfit)).toBe('Blue shirt. Seamless panels')
  for(const missing of ['beach','constructor','__proto__']) {
    scene.widgets[0].value=missing
    expect(previewChain(outfit)).toBe('Blue shirt')
  }
  era.widgets[0].value='some embedded JSON {"diner":"retro"}'
  expect(previewParts(outfit).pending).toBe(true)
})

it('keeps a spare socket and leaves connected slots untouched when a middle wire is removed',()=>{
  const n=block({})
  n.inputs=[{name:'string_in',link:null}]
  n.size=[470,446]
  n.addInput=(name,type,opts)=>n.inputs.push({name,type,link:null,...opts})
  n.removeInput=i=>n.inputs.splice(i,1)
  n.setSize=s=>{n.size=s}
  n.setDirtyCanvas=vi.fn()
  syncStringPorts(n)
  for (let i=0;i<25;i++){
    n.inputs[i].link=i
    syncStringPorts(n)
    expect(n.inputs.length).toBe(i+2)
    expect(n.inputs.at(-1).name).toBe('string_in_'+(i+2))
  }
  n.inputs[2].link=null
  syncStringPorts(n)
  expect(n.inputs[3].link).toBe(3)
  n.inputs[24].link=null
  syncStringPorts(n)
  expect(n.inputs).toHaveLength(25)
  expect(n.inputs.at(-1).link).toBeNull()
})

it('cleans up the retired prompt socket without discarding any wired or widget inputs',()=>{
  const n=block({})
  const legacy={name:'prompt',type:'STRING',link:null}
  const wired={...legacy,link:4}
  const widget={...legacy,widget:{name:'prompt'}}
  const second={name:'string_in_2',link:21}
  n.inputs=[{name:'string_in',link:18},legacy,second,wired,widget]
  n.removeInput=vi.fn(i=>n.inputs.splice(i,1))
  n.size=[480,480]
  syncStringPorts(n)
  syncStringPorts(n)
  expect(n.removeInput).toHaveBeenCalledTimes(1)
  expect(n.removeInput).toHaveBeenCalledWith(1)
  expect(n.inputs.slice(1)).toEqual([second,wired,widget])
  expect(second.label).toBe('String In 2')
})

it('uses socket numbers, handles fan-out, and suppresses the local wildcard only in strings-only mode',()=>{
  const repeat=raw('shared')
  const n=block({string_in_10:repeat,string_in:repeat,string_in_3:raw(''),string_in_2:raw('two!')})
  expect(previewParts(n)).toEqual({incoming:'shared. two! shared',added:'. End',pending:false})
  n.widgets.push({name:'strings_only',value:true},{name:'wildcard',value:'["custom","Hats"]'})
  expect(previewChain(n)).toBe('shared. two! shared')
  n.widgets.push({name:'enabled',value:false})
  expect(previewChain(n)).toBe('shared')
})

it('resolves named Format Text arguments, WAS, KJ and Concatenate widgets without running a graph',()=>{
  const was=node('Text Multiline',{text:'Summer\n   #ignore\nrain\n'})
  const kj=node('StringConstantMultiline',{string:'  C\nafé  ',strip_newlines:true})
  const format=node('StringFormat',{f_string:'{a} from {b} {{today}}'},{'values.b':kj,'values.a':was})
  const concat=node('StringConcatenate',{delimiter:' — ',string_b:'dusk'},{string_a:format})
  const n=block({string_in:concat})
  expect(previewChain(n)).toBe('Summer\nrain from Café {today} — dusk. End')
  was.widgets[0].value='Snow'
  expect(previewChain(n)).toBe('Snow from Café {today} — dusk. End')
  format.widgets[0].value='{a.__class__}'
  expect(previewParts(n).pending).toBe(true)
})

it('keeps visible fields live while a formatter waits for a computed argument',()=>{
  const a=raw('Summer')
  const format=node('StringFormat',{f_string:'{a} in {b}'},{'values.a':a,'values.b':node('Captioner')})
  const n=block({string_in:format})
  expect(previewChain(n)).toBe('Summer in [input at run]. End')
  expect(previewParts(n).runtime).toEqual(['string_in'])
  a.widgets[0].value='Winter'
  expect(previewChain(n)).toBe('Winter in [input at run]. End')
  recordStrings(n,{string_in:'Winter in New York'})
  expect(previewChain(n)).toBe('Winter in New York. End')
})

it('follows Preview as Text through substring, replace and trim without expanding replacement tokens',()=>{
  const part=node('StringSubstring',{start:1,end:7},{string:raw('🌅 dusk ')})
  const replace=node('StringReplace',{find:'dusk',replace:'$& sunset'},{string:part})
  const trim=node('StringTrim',{mode:'Both'},{string:replace})
  const preview=node('PreviewAny',{preview_text:'stale'},{source:trim})
  expect(previewChain(block({string_in:preview}))).toBe('$& sunset. End')
})

it('follows subgraph output slots and promoted fields',()=>{
  const child=node('Text Multiline',{text:'Local'},{text:{id:-10}})
  child.getInputLink=()=>({origin_id:-10,origin_slot:0})
  const sub={isSubgraphNode:()=>true,resolveSubgraphOutputLink:port=>port===3?{outputNode:child}:undefined}
  const n=block({string_in:sub})
  n.getInputLink=()=>({origin_slot:3})
  expect(previewChain(n)).toBe('Local. End')
  const host=node('sub',{}, {text:raw('Parent')})
  child.graph={rootGraph:{nodes:[host]}}
  host.subgraph=child.graph
  expect(previewChain(n)).toBe('Parent. End')
})

it('follows the selected instance into a formatter nested two subgraphs deep',()=>{
  const leaf=node('Text Multiline',{text:'Local'},{text:{id:-10}})
  const format=node('StringFormat',{f_string:'Scene {a}'},{'values.a':leaf})
  const inner={getLink:()=>({origin_id:-10,origin_slot:0})}
  leaf.graph=inner
  const outer={getLink:()=>({origin_id:-10,origin_slot:2})}
  const sub={
    graph:outer, subgraph:inner, inputs:[{name:'Title',link:20}],
    isSubgraphNode:()=>true, resolveSubgraphOutputLink:()=>({outputNode:format}),
    getInputLink:()=>{ throw Error('Comfy returns an output here') },
  }
  function instance(v) {
    return {inputs:[{},{},{name:'Title',link:23}], subgraph:outer, isSubgraphNode:()=>true,
      resolveSubgraphOutputLink:()=>({outputNode:sub,link:{origin_slot:1}}),
      getInputNode:()=>raw(v)}
  }
  const first=instance('A')
  const n=block({string_in:first,string_in_2:instance('B')})
  expect(previewChain(n)).toBe('Scene A. Scene B. End')
  first.inputs[2].link=null
  expect(previewChain(n)).toBe('Scene Local. Scene B. End')
})

it('displays run-only text per connection and drops stale replies on a rewire',()=>{
  const n=block({string_in:raw('A'),string_in_2:node('Captioner',{text:'instructions only'})})
  const snapshot=runtimeLinks(n)
  expect(previewParts(n).runtime).toEqual(['string_in_2'])
  recordStrings(n,{string_in:'old',string_in_2:'red roof'},snapshot)
  expect(previewChain(n)).toBe('A. red roof. End')
  n.inputs[1].link=88
  recordStrings(n,{string_in_2:'late reply'},snapshot)
  expect(previewParts(n).pending).toBe(true)
  expect(previewChain(n)).not.toContain('late reply')
})
