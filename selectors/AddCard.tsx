import { useEffect, useState, type FormEvent } from 'react'
import { ImagePlus } from 'lucide-react'
import { names, update, type Field, type Item } from './catalog'
import { GroupDestination } from './GroupDestination'
import { LibraryFolder } from './LibraryFolder'

export function AddCard({field, groups, cancel, finish, draft, group, folders, count, libraryChanged}: {
  field: Field; groups: string[]; cancel(): void; finish(label:string,item?:Item): void
  draft?:string; group?:string; folders?:string[]; count?:number; libraryChanged?():void
}) {
  const [mode, setMode] = useState<'new'|'embedded'|'comment'>('new')
  const [destination, setDestination] = useState(group || '')
  const [commentGroup, setCommentGroup] = useState('')
  const commentOnly = field!=='custom' && mode==='comment'
  const importing = mode === 'embedded'
  const [image, setImage] = useState<File>()
  const [preview, setPreview] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [choosing, setChoosing] = useState(false)
  useEffect(() => {
    if (!image) {setPreview(''); return}
    const url = URL.createObjectURL(image)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [image])
  async function save(e:FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!image || busy || choosing) return
    const form = new FormData(e.currentTarget)
    form.set('image',image)
    setBusy(true)
    setMessage('')
    try {
      if (!importing) {
        if (mode === 'comment') form.set('from_comment','1')
        else form.set('field',field)
        if (!String(form.get('group') || '').trim()) form.set('group','General')
      }
      const {item} = await update('import',form)
      finish(item?.label || (importing ? image.name : String(form.get('label'))),item)
    } catch (e) {
      setMessage(e instanceof Error ? e.message : 'Could not save this card.')
    } finally {
      setBusy(false)
    }
  }
  return <form className="author" onSubmit={save}>
    {count!==undefined && <LibraryFolder count={count} disabled={busy} open={choosing} setOpen={setChoosing}
      onSwitch={()=>{
        setDestination('')
        setCommentGroup('')
        setMessage('')
        libraryChanged?.()
      }}/>}
    <div className="editor" hidden={choosing}>
      <div className="photo">
        {preview ? <img alt="Card preview" src={preview}/> : <ImagePlus size={38}/>}
        <input type="file" aria-label="Choose picture" required
          accept={mode==='new'?'image/png,image/jpeg,image/webp':'image/png'}
          onChange={e=>setImage(e.currentTarget.files?.[0])}/>
      </div>
      <div className="fields">
        <div className="modes">
          <button type="button" aria-pressed={mode==='new'} onClick={()=>setMode('new')}>New card</button>
          <button type="button" aria-pressed={importing} onClick={()=>setMode('embedded')}>Import PNG card</button>
          {draft!==undefined && <button type="button" aria-pressed={mode==='comment'} onClick={()=>setMode('comment')}>PNG comment</button>}
        </div>
        {importing ? <p>Choose a Basement PNG with its own prompt. It goes into the category saved in the file.</p> : <>
          <label>{field==='custom'||mode==='comment'?'Preset':names[field]} name<input required name="label" maxLength={90} placeholder="Name on the card"/></label>
          <GroupDestination folders={field==='custom' || commentOnly ? folders : undefined}
            groups={commentOnly ? undefined : groups} group={commentOnly ? commentGroup : destination}
            change={commentOnly ? setCommentGroup : setDestination}/>
          {mode==='comment' ? <p>Use the PNG’s Comment or Description as the prompt. This saves a new Custom preset.</p> :
            <label>Prompt<textarea required name="text" rows={5} maxLength={8000} defaultValue={draft}
              placeholder="Enter the text this preset adds to your prompt."/></label>}
          <p>One PNG saves the picture and prompt together. Your original image stays untouched.</p>
        </>}
        {message && <p role="alert">{message}</p>}
      </div>
    </div>
    <footer hidden={choosing}>
      <button type="button" disabled={busy} onClick={cancel}>Cancel</button>
      <button className="done" disabled={busy || !image}>{busy?'Saving…':importing?'Import card':'Save card'}</button>
    </footer>
  </form>
}
