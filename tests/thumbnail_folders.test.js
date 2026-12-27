import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createElement } from 'react'
import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { api } from './comfy_api_stub.js'
import { AddCard } from '../selectors/AddCard'
import { PresetImporter } from '../selectors/PresetImporter'
import { syncPreset } from '../selectors/folderFiles'

const nested='Line 3 - Line 6/Characters/One/Body/Appearance/Hair/Long hair/Color/Highlights and lowlights'
const folders=['Line 10/Props',nested,'Line 2/Scene']
let root, host
function render(component, props) {
  flushSync(()=>root.render(createElement(component,props)))
}
function change(select,value) {
  select.value=value
  flushSync(()=>select.dispatchEvent(new Event('change',{bubbles:true})))
}

beforeEach(()=>{
  host=document.createElement('div')
  root=createRoot(host)
  api.fetchApi.mockReset()
})
afterEach(()=>root.unmount())

it('submits an entire empty folder path or a free custom group, never both',()=>{
  render(AddCard,{field:'custom',groups:['Old'],folders,group:'Old',draft:''})
  const form=host.querySelector('form')
  const select=form.querySelector('select')
  expect([...select.options].map(o=>o.value)).toEqual(['','Line 2/Scene',nested,'Line 10/Props'])
  expect(new FormData(form).getAll('group')).toEqual(['Old'])
  change(select,nested)
  expect(new FormData(form).getAll('group')).toEqual([nested])
  change(select,'')
  expect(form.querySelector('input[name=group]')).toBeTruthy()
})

it('offers empty folders in the importer and hides the comment hint once all are ready',()=>{
  render(PresetImporter,{catalog:{items:[],folders,uncaptioned:58},caption:''})
  expect(host.querySelector('.importer-tools').textContent).toContain('58 images need a comment')
  change(host.querySelector('select'),nested)
  expect(host.querySelector('input[name=group]')).toBeNull()
  render(PresetImporter,{catalog:{items:[],folders,uncaptioned:0},caption:''})
  expect(host.querySelector('.importer-tools').textContent).not.toContain('need a comment')
  expect(host.querySelector('select').value).toBe(nested)
})

it('switches the library separately from a preset and preserves the open draft',async()=>{
  const location={ok:true,source:'shared',path:'/current',defaultPath:'/default',sharedPath:'/current',available:true}
  const switched=vi.fn()
  const actions=[]
  api.fetchApi.mockImplementation(async(path,params)=>{
    if(path==='/basement/visual-catalog') return {ok:true,json:async()=>({items:[]})}
    expect(path).toBe('/basement/scene-cards/library')
    expect(params.headers['X-Basement-Scene']).toBe('1')
    const data=JSON.parse(params.body)
    actions.push(data.action)
    if(data.action==='browse') return {ok:true,json:async()=>({ok:true,path:data.path,parent:'/',folders:[{name:'New',path:'/current/New'}]})}
    return {ok:true,json:async()=>({...location,...(data.action==='use' && {path:data.path,source:'custom'})})}
  })
  render(AddCard,{field:'custom',groups:[],group:'Old',count:12,draft:'Draft',libraryChanged:switched})
  const button=label=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent===label)
  await vi.waitFor(()=>expect(button('Change folder')?.disabled).toBe(false))
  host.querySelector('input[name=label]').value='Test name'
  button('Change folder').click()
  await vi.waitFor(()=>expect(button('New')).toBeTruthy())
  button('New').click()
  await vi.waitFor(()=>expect(host.querySelector('[aria-label="Library path"]').value).toBe('/current/New'))
  expect(switched).not.toHaveBeenCalled()
  button('Use folder').click()
  await vi.waitFor(()=>expect(host.querySelector('.location-current')?.textContent).toContain('/current/New'))
  expect(switched).toHaveBeenCalledOnce()
  expect(actions).toEqual(['status','browse','browse','use'])
  expect(api.fetchApi).toHaveBeenLastCalledWith('/basement/visual-catalog')
  const form=new FormData(host.querySelector('form'))
  expect(form.get('text')).toBe('Draft')
  expect(form.get('label')).toBe('Test name')
  expect(form.get('group')).toBe('')
  expect(form.has('path')).toBe(false)
})

it('does not upload a second copy when a file comment is already indexed at its destination',async()=>{
  const indexed={field:'custom',label:'Wavy',folder:nested,group:nested,text:'Wavy hair'}
  api.fetchApi.mockResolvedValue({ok:true,json:async()=>({items:[indexed]})})
  const saved=await syncPreset({name:'Wavy.webp'},{text:''},{original:true,library:true,group:nested},indexed.text)
  expect(saved).toEqual(indexed)
  expect(api.fetchApi).toHaveBeenCalledTimes(1)
  expect(api.fetchApi).toHaveBeenCalledWith('/basement/visual-catalog')
})
