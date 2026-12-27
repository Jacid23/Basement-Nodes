import { refresh, update, type Item } from './catalog'
import { readComment, writeComment } from './imageComments'

type Folder = FileSystemDirectoryHandle & { values(): AsyncIterableIterator<FileSystemHandle> }
type Picker = (options:{mode:'readwrite'; id:string}) => Promise<Folder>
const picker = (window as Window & {showDirectoryPicker?:Picker}).showDirectoryPicker
export const canPickFolder = !!picker
export type Picture = {name:string; fallback:string; handle?:FileSystemFileHandle; file?:File}
export type Batch = {folder:string; pictures:Picture[]; writable:boolean}
export type Metadata = Awaited<ReturnType<typeof readComment>>
export type Target = {group:string; original:boolean; library:boolean}
const supported = (name:string) => /\.(png|jpe?g|webp)$/i.test(name)
const byName = (a:Picture,b:Picture)=>a.name.localeCompare(b.name,undefined,{numeric:true})

export function pictureName(name:string) {
  return name.replace(/\.(?:png|jpe?g|webp)$/i,'')
}

// Resolve names from the directory listing only. Model files never need to be opened.
export function matchPictures<T extends {name:string}>(pictures:T[],files:string[]) {
  const suffix = /\.(?:safetensors|ckpt|sft|pt|pth|bin|gguf)$/i
  const matches = new Map<string,string|null>()
  const exact = new Map<string,string>()
  for (const name of files) {
    if (!suffix.test(name)) continue
    exact.set(name.toLowerCase(),name)
    const stem = name.replace(suffix,'').toLowerCase()
    matches.set(stem,matches.has(stem)?null:name)
  }
  return pictures.map(picture=>{
    const name = pictureName(picture.name)
    const key = name.toLowerCase()
    const plain = key.replace(/\.preview$/,'')
    const fallback = exact.get(key) || matches.get(key) ||
      (!matches.has(key) && (exact.get(plain) || matches.get(plain))) || ''
    return {...picture,fallback}
  }).sort(byName)
}

export function commentDraft(picture:Picture,metadata:Metadata) {
  return metadata.text.trim() ? metadata.text : picture.fallback
}

export async function pickFolder(): Promise<Batch> {
  const dir = await picker!.call(window,{mode:'readwrite',id:'basement-prompts'})
  const pictures: {name:string; handle:FileSystemFileHandle}[] = []
  const files:string[] = []
  for await (const entry of dir.values()) {
    if (entry.kind!=='file') continue
    files.push(entry.name)
    if (supported(entry.name)) pictures.push({name:entry.name, handle:entry as FileSystemFileHandle})
  }
  return {folder:dir.name, pictures:matchPictures(pictures,files), writable:true}
}

export function fromFiles(files:File[]): Batch {
  const folder = files[0].webkitRelativePath.split('/')[0] || 'Custom'
  const local = files.filter(f=>f.webkitRelativePath.split('/').length<=2)
  const pictures = matchPictures(local.filter(f=>supported(f.name)).map(file=>({name:file.name,file})),local.map(f=>f.name))
  return {folder, pictures, writable:false}
}

export const getFile = async (p:Picture) => p.handle ? p.handle.getFile() : p.file!

async function assertUnchanged(handle:FileSystemFileHandle, file:File) {
  const current = await handle.getFile()
  if (file.size!==current.size || file.lastModified!==current.lastModified) {
    throw Error('This file changed outside ComfyUI. Reopen the folder before saving.')
  }
}

export async function saveOriginal(picture:Picture, file:File, text:string) {
  const handle = picture.handle
  if (!handle) throw Error('This browser can only save library copies.')
  await assertUnchanged(handle,file)
  const encoded = await writeComment(file,text)
  if ((await readComment(encoded)).text!==text) throw Error('Could not verify the comment. Original untouched.')
  const writer = await handle.createWritable()
  try {
    await writer.write(encoded)
    await assertUnchanged(handle,file)
    await writer.close()
  } catch (error) {
    await writer.abort().catch(()=>{})
    throw error
  }
  return handle.getFile()
}

// Only a small, metadata-free preview goes into the library copy.
async function preview(file:File) {
  const bitmap = await createImageBitmap(file)
  const canvas = document.createElement('canvas')
  try {
    const scale = Math.min(1,512/Math.max(bitmap.width,bitmap.height))
    canvas.width = Math.max(1,Math.round(bitmap.width*scale))
    canvas.height = Math.max(1,Math.round(bitmap.height*scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) throw Error('Cannot make a library preview.')
    ctx.drawImage(bitmap,0,0,canvas.width,canvas.height)
  } finally { bitmap.close() }
  return new Promise<Blob>((resolve,reject)=>canvas.toBlob(blob=>{
    if (blob) resolve(blob)
    else reject(Error('Could not encode the preview.'))
  },'image/png'))
}

export async function syncPreset(file:File, source:Metadata, target:Target, text:string, existing?:Item) {
  if (target.original && (source.card || target.group.startsWith('Line ') || !target.library)) {
    // A comment written in a numbered folder can already be the live preset.
    const {items} = await refresh()
    const card = source.card
    const label = card?.label || pictureName(file.name)
    const indexed = items.find(i=>i.field==='custom' && i.folder===target.group && i.group===target.group &&
      i.label===label && i.text===text)
    if (indexed) return indexed
    if (card && items.some(i=>i.field===card.field && i.group===card.group && i.label===card.label && i.text===text)) return
  }
  if (!target.library) return
  const form = new FormData()
  form.set('image',await preview(file),'preview.png')
  form.set('label',pictureName(file.name))
  form.set('field','custom')
  form.set('group',target.group)
  form.set('text',text)
  if (existing) form.set('replace_thumb',existing.thumb)
  return (await update('import',form)).item
}
