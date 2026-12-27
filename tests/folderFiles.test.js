import { expect, it } from 'vitest'
import { commentDraft, fromFiles, matchPictures } from '../selectors/folderFiles'

it('uses the matching on-disk model extension, preserving case, spaces and inner dots',()=>{
  const pics=matchPictures([{name:'Ink.v2.preview.png'},{name:'Soft LIGHT.JpG'},{name:'Ink.v2.safetensors.webp'}],
    ['Ink.v2.safetensors','Soft Light.GGUF'])
  expect(pics.map(p=>p.fallback)).toEqual(['Ink.v2.safetensors','Ink.v2.safetensors','Soft Light.GGUF'])
  expect(commentDraft(pics[0],{text:'existing comment'})).toBe('existing comment')
  expect(commentDraft(pics[0],{text:'   '})).toBe('Ink.v2.safetensors')
})

it('leaves unmatched and ambiguous pictures blank, with no placeholder in saved text',()=>{
  const pics=matchPictures([{name:'extra.png'},{name:'moon.jpg'},{name:'absent.safetensors.png'}],
    ['moon.safetensors','Moon.ckpt','extra.json'])
  for(const picture of pics) expect(commentDraft(picture,{text:''})).toBe('')
})

it('only matches sibling filenames, without reading model weights',()=>{
  const files=['one.png','two.webp','one.pt','sub/two.safetensors'].map(relative=>({
    webkitRelativePath:'Collection/'+relative,name:relative.split('/').at(-1),
    arrayBuffer(){throw Error('weights must not be read')}
  }))
  expect(fromFiles(files).pictures.map(p=>p.fallback)).toEqual(['one.pt',''])
})
