import { expect, it } from 'vitest'
import { previewChain, previewParts, recordDraw } from '../selectors/chainPreview'
import { refreshPrompts, watchPrompt } from '../selectors/livePrompt'

function primitive(value, comfyClass = 'PrimitiveStringMultiline') {
  return {comfyClass, widgets:[{name:'value',value}]}
}

function block(upstream, text, options = {}) {
  const fields = {text, separator:'. ', enabled:true, wildcard:'', ...options}
  return {
    comfyClass:'BasementPromptBuilder',
    widgets:Object.entries(fields).map(([name,value])=>({name,value})),
    inputs:[{name:'other'}, {name:'string_in', type:'STRING', link:upstream ? 1 : null}],
    getInputNode: slot=>slot===1 ? upstream : null,
  }
}

it('separates incoming text from only the added characters, including repeated fragments',()=>{
  const a = block(null,'night')
  const b = block(a,'night',{separator:', '})
  expect(previewParts(b)).toEqual({incoming:'night',added:', night',pending:false})
  b.widgets.find(w=>w.name==='enabled').value=false
  expect(previewParts(b)).toEqual({incoming:'night',added:'',pending:false})
  expect(previewChain(block(primitive('styles\\'),'Ink.v2.safetensors',{separator:''}))).toBe('styles\\Ink.v2.safetensors')
})

it('updates the temporary text preview on edits and releases it on disconnect',async()=>{
  const a=block(null,'first')
  const b=block(a,'next')
  const field={name:'preview_text',serialize:false,value:'last run'}
  const preview={comfyClass:'PreviewAny',widgets:[field],inputs:[{name:'source'}],getInputNode:()=>b}
  b.getOutputNodes=()=>[preview]
  const updates=[]
  const stop=watchPrompt(b,parts=>updates.push(parts))
  try {
    await Promise.resolve()
    expect(field.value).toBe('first. next')
    a.widgets[0].value='edited'
    refreshPrompts()
    await Promise.resolve()
    expect(updates.at(-1).incoming).toBe('edited')
    expect(field.value).toBe('edited. next')
    preview.getInputNode=()=>null
    refreshPrompts()
    await Promise.resolve()
    expect(field.value).toBe('last run')
    preview.getInputNode=()=>b
    field.serialize=true
    refreshPrompts()
    await Promise.resolve()
    expect(field.value).toBe('last run')
  } finally {stop()}
})

it('reads live widget edits and links in wire order across 20 blocks', () => {
  const first = block(null,'one')
  let node = first
  for (let i=2; i<=20; i++) node = block(node,String(i),{enabled:i!==5,separator:' | '})
  const suffix = Array.from({length:19},(_,i)=>i+2).filter(i=>i!==5).join(' | ')
  expect(previewChain(node)).toBe('one | '+suffix)
  first.widgets[0].value = 'edited'
  expect(previewChain(node)).toBe('edited | '+suffix)
  node.getInputNode = ()=>primitive('rewired','PrimitiveString')
  expect(previewChain(node)).toBe('rewired | 20')
})

it('keeps the input unchanged including punctuation, spaces and literal escapes', () => {
  const cases = [
    ['First,', '. ', ' Next', 'First, Next'],
    ['First! ', ', ', '  Next', 'First! Next'],
    ['First\n', '. ', ' Next', 'First\nNext'],
    ['  \n', '. ', ' Next', '  \n Next'],
    ['', '. ', ' Next', ' Next'],
    ['First ', ', ', ' \n ', 'First '],
    ['A', '', ' B', 'A B'],
    ['A', '\\n\\n', ' B', 'A\n\n B'],
    ['A', '\\\\n', 'B', 'A\\nB'],
    ['C:\\new','\\t→ ', '水', 'C:\\new\t→ 水'],
  ]
  for (const [prompt,separator,text,expected] of cases) {
    expect(previewChain(block(primitive(prompt),text,{separator}))).toBe(expected)
  }
})

it('shows placeholders until a matching run and keeps draws local to each builder', () => {
  const wildcard = '["custom","Hats"]'
  const draw = {wildcard, field:'custom', group:'Hats', value:'["Hats","Red"]', label:'Red', text:'a red hat'}
  const first = block(null,'Fixed',{wildcard})
  const second = block(first,'Fixed',{wildcard})
  expect(previewChain(second)).toBe('[Random: Hats]. [Random: Hats]')
  recordDraw(first,draw)
  expect(previewChain(second)).toBe('a red hat. [Random: Hats]')
  expect(previewChain(second)).toBe('a red hat. [Random: Hats]')
  second.widgets.find(w=>w.name==='enabled').value=false
  expect(previewChain(second)).toBe('a red hat')
  first.widgets.find(w=>w.name==='wildcard').value='["camera_angle",null]'
  expect(previewChain(second)).toBe('[Random: Camera angle]')
  recordDraw(first)
  first.widgets.find(w=>w.name==='wildcard').value=wildcard
  expect(previewChain(second)).toBe('[Random: Hats]')
})

it('shows an unresolved source instead of inventing the value of a runtime connection', () => {
  const caption = primitive('example only','Captioner')
  expect(previewChain(block(caption,'Next'))).toBe('[input at run]. Next')
  const connected = {...primitive('stale'), inputs:[{name:'value',link:4}]}
  expect(previewChain(block(connected,'Next'))).toBe('[input at run]. Next')
  const unresolved = block(caption,'Next')
  unresolved.getInputNode = ()=>null
  expect(previewChain(unresolved)).toBe('[input at run]. Next')
})

it('passes through a reroute and bypass, cuts off at mute and safely terminates cycles', () => {
  const a = block(null,'A')
  const reroute = {type:'Reroute', inputs:[{name:'',link:3}], getInputNode:()=>a}
  const b = block(reroute,'B')
  const c = block(b,'C')
  expect(previewChain(c)).toBe('A. B. C')
  b.mode=4
  expect(previewChain(c)).toBe('A. C')
  b.mode=2
  expect(previewChain(c)).toBe('C')
  b.mode=0
  reroute.getInputNode=()=>c
  expect(previewChain(c)).toBe('[cycle]. B. C')
})
