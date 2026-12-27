import { useEffect, useRef, useState } from 'react'
import { Check, Save, TextQuote } from 'lucide-react'
import { commentDraft, getFile, saveOriginal, syncPreset, type Metadata, type Picture, type Target } from './folderFiles'
import { readComment } from './imageComments'
import type { Item } from './catalog'

type Props = {
  picture:Picture; target:Target; caption:string; existing?:Item
  dirty(name:string, value:boolean):void; saving(value:boolean):void
}

export function FolderCard({picture, target, caption, existing, dirty, saving}: Props) {
  const container = useRef<HTMLElement>(null)
  const [visible, show] = useState(false)
  const [src, setSrc] = useState('')
  const [file, setFile] = useState<File>()
  const [source, setSource] = useState<Metadata>()
  const [draft, setDraft] = useState('')
  const [lastSaved, setLastSaved] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [message, report] = useState('')
  const [error, fail] = useState('')
  const [unsupported, warn] = useState('')

  useEffect(()=>{
    const observer = new IntersectionObserver(([entry])=>show(entry.isIntersecting),{rootMargin:'350px'})
    observer.observe(container.current!)
    return ()=>observer.disconnect()
  },[])
  useEffect(()=>{
    if (!visible || file) return
    let active = true
    getFile(picture).then(async current=>{
      let data:Metadata
      try { data = await readComment(current) }
      catch (e) {
        if (!active) return
        warn(e instanceof Error ? e.message : 'Cannot read file metadata.')
        data = {text:''}
      }
      if (!active) return
      setFile(current)
      setSource(data)
      setDraft(commentDraft(picture,data))
    }).catch(e=>{if (active) fail(e.message)})
    return ()=>{active=false}
  },[visible,file,picture])
  useEffect(()=>{
    if (!visible || !file) return
    const url = URL.createObjectURL(file)
    setSrc(url)
    return ()=>URL.revokeObjectURL(url)
  },[visible,file])
  function edit(value:string) {
    setDraft(value)
    report('')
    fail('')
    dirty(picture.name,!!source && value!==commentDraft(picture,source))
  }
  async function save() {
    if (!file || !source || busy) return
    const text = draft.trim()
    if (!text || text.length>8000) {fail('Use 1–8,000 characters.'); return}
    if (target.library && existing && existing.thumb!==lastSaved && existing.text!==source.text && existing.text!==text &&
        !window.confirm('Replace the existing preset “'+existing.label+'” in '+target.group+'? Its previous copy will be archived.')) return
    setBusy(true)
    saving(true)
    fail('')
    report('')
    let originalDone = false
    try {
      const saved = target.original ? await saveOriginal(picture,file,text) : file
      if (target.original) {
        originalDone = true
        setFile(saved)
        setSource({...source,text})
      }
      const updated = await syncPreset(saved,source,target,text,existing)
      setLastSaved(updated?.thumb)
      report(originalDone ? (target.library?'File and preset saved':'Comment saved') : 'Library copy saved')
      setDraft(text)
      dirty(picture.name,false)
    } catch (e) {
      fail((originalDone?'File saved. Library update failed. ':'')+(e instanceof Error ? e.message : 'Could not save.'))
    } finally {
      setBusy(false)
      saving(false)
    }
  }
  const blocked = busy || !file || !(target.library || target.original) ||
    (target.library && !target.group) || (target.original && !!unsupported)
  return <article ref={container} className="folder-card">
    <div className="file-preview">{visible && src && <img src={src} alt="" decoding="async" draggable={false}/>}</div>
    <div className="file-title">
      <b title={picture.name}>{picture.name}</b>
      {caption && <button aria-label={'Use caption for '+picture.name} title="Use the caption draft"
        disabled={!file || busy} onClick={()=>edit(caption)}><TextQuote size={17}/></button>}
      <button className="save-file" aria-label={'Save '+picture.name} title="Save this image"
        disabled={blocked || !draft.trim()} onClick={save}>{message?<Check size={18}/>:<Save size={18}/>}</button>
    </div>
    <textarea rows={3} disabled={busy || !file} aria-label={'Comment for '+picture.name} value={draft}
      placeholder="Process image or enter text…" onChange={e=>edit(e.currentTarget.value)}/>
    <small role="status" data-error={!!error || !!unsupported && target.original}>
      {error || (busy?'Saving…':message || (target.original && unsupported ? unsupported + ' Use library only.' :
        draft.length>8000 ? 'Over 8,000 characters' :
        source && !source.text.trim() && draft && draft===picture.fallback ? 'Model filename · Save to use' :
        source && !source.text.trim() && !draft.trim() ? 'No comment or matching model' :
        draft!==source?.text ? 'Unsaved changes' : existing ? 'In library' : ''))}
    </small>
  </article>
}
