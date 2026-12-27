import { afterEach, expect, it, vi } from 'vitest'
import { ranges,registerBuilder,concealed,eligible,roll,reveal } from '../selectors/rolls'
import { previewChain } from '../selectors/chainPreview'

const cleanups = []
afterEach(()=>cleanups.splice(0).forEach(fn=>fn()))
const cards = ['Cloudy','Noon','Late'].map((label,i)=>({
  field:'lighting', group:i<2?'Soft':'Hard', label, value:label, text:label,
}))
const options = ranges([...cards,{field:'theme',label:'Sky',text:''}])
const scope = JSON.stringify(['lighting','Soft'])
const graph = ()=>({beforeChange:vi.fn(),afterChange:vi.fn(),nodes:[]})

function add(g, active=true) {
  const text={name:'text',value:'Cloudy'}
  const entry={
    node:{comfyClass:'BasementPromptBuilder',widgets:[text]},graph:()=>g,
    current:()=>active ? {scope,preset:cards[0]} : undefined,
    apply:vi.fn(card=>{text.value=card.text}),render:vi.fn(),
  }
  cleanups.push(registerBuilder(entry))
  return entry
}

it('filters by the selected group and omits decorative theme cards',()=>{
  expect(options.map(r=>r.items.length)).toEqual([3,2,1])
  expect(options.find(r=>r.key===scope).items.map(i=>i.label)).toEqual(['Cloudy','Noon'])
})

it('only rolls a numbered custom folder by explicit path and keeps the line order',()=>{
  const inFolder = folder=>({field:'custom',label:'Wavy',folder,group:folder,value:JSON.stringify([folder,'Wavy'])})
  const first=inFolder('Line 3 - Line 6/Characters/One/Hair')
  const second=inFolder('Line 3 - Line 6/Characters/Two/Hair')
  const legacy={field:'custom',label:'Wavy',folder:'Custom/Hair',group:'Hair'}
  const choices=ranges([
    inFolder('Line 10/Props'), first, second, inFolder('Line 2/Scene'), legacy,
    {field:'location',folder:'Line 7/Location',group:'General'},
    {field:'lighting',folder:'Line 1/Lighting',group:'General'},
  ])
  expect(choices.map(c=>c.group||c.field)).toEqual([
    'lighting','Line 2/Scene',first.group,second.group,'location','Line 10/Props','custom','Hair'
  ])
  expect(choices[2].items).toEqual([first])
  expect(choices[3].items).toEqual([second])
  expect(choices[6].items).toEqual([legacy])
  expect(ranges([first,second]).some(c=>c.group===null)).toBe(false)
})

it('rolls enabled builders in this workflow once, even across shared nested definitions',()=>{
  const g=graph(), child={rootGraph:g,nodes:[]}, unused={rootGraph:g}, other=graph()
  g.nodes=[{subgraph:child},{subgraph:child},{mode:4,subgraph:unused}]
  const a=add(g), b=add(child), controls=[add(g,false),add(other),add(unused)]
  expect(eligible(g,options)).toHaveLength(2)
  expect(roll(child,options,false)).toHaveLength(2)
  for(const target of [a,b]){
    expect(target.apply).toHaveBeenCalledTimes(1)
    expect(target.apply).toHaveBeenCalledWith(cards[1])
  }
  for(const target of controls) expect(target.apply).not.toHaveBeenCalled()
  expect(g.beforeChange).toHaveBeenCalledTimes(1)
  expect(g.afterChange).toHaveBeenCalledTimes(1)
})

it('rolls all 20 opted-in builders in one undo step regardless of the visible reels',()=>{
  const g=graph()
  const players=Array.from({length:20},()=>add(g))
  const fixed=add(g,false)
  expect(roll(g,options,true)).toHaveLength(20)
  for (const player of players) {
    expect(player.apply).toHaveBeenCalledTimes(1)
    expect(concealed.has(player.node)).toBe(true)
  }
  expect(fixed.apply).not.toHaveBeenCalled()
  expect(g.beforeChange).toHaveBeenCalledTimes(1)
  expect(g.afterChange).toHaveBeenCalledTimes(1)
  reveal(g)
  for (const player of players) expect(concealed.has(player.node)).toBe(false)
})

it('keeps a blind draw out of the live chain preview until reveal',()=>{
  const g=graph(), b=add(g)
  roll(g,options,true)
  expect(concealed.has(b.node)).toBe(true)
  expect(previewChain(b.node)).toBe('[Hidden pick]')
  reveal(graph())
  expect(concealed.has(b.node)).toBe(true)
  reveal(g)
  expect(previewChain(b.node)).toBe('Noon')
  expect(b.render).toHaveBeenCalledTimes(1)
})

it('leaves the graph untouched if nobody opted in or the configured group disappeared',()=>{
  const g=graph()
  add(g,false)
  expect(roll(g,options,true)).toEqual([])
  add(g)
  expect(roll(g,[],false)).toEqual([])
  expect(g.beforeChange).not.toHaveBeenCalled()
})
