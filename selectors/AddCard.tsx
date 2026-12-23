import { useEffect, useState, type FormEvent } from 'react'
import { ImagePlus } from 'lucide-react'
import { names, update, type Field } from './catalog'

export function AddCard({field, groups, cancel, finish}: {
  field: Field; groups: string[]; cancel(): void; finish(label:string): void
}) {
  const [importing, setImporting] = useState(false)
  const [image, setImage] = useState<File>()
  const [preview, setPreview] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (!image) {setPreview(''); return}
    const url = URL.createObjectURL(image)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [image])
  async function save(e:FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!image || busy) return
    const form = new FormData(e.currentTarget)
    form.set('image',image)
    setBusy(true)
    setMessage('')
    try {
      if (!importing) {
        form.set('field',field)
        if (!String(form.get('group') || '').trim()) form.set('group','General')
      }
      await update('import',form)
      finish(importing ? image.name : String(form.get('label')))
    } catch (e) {
      setMessage(e instanceof Error ? e.message : 'Could not save this card.')
    } finally {
      setBusy(false)
    }
  }
  return <form className="author" onSubmit={save}>
    <div className="editor">
      <div className="photo">
        {preview ? <img alt="Card preview" src={preview}/> : <ImagePlus size={38}/>}
        <input type="file" aria-label="Choose picture" required
          accept={importing?'image/png':'image/png,image/jpeg,image/webp'}
          onChange={e=>setImage(e.currentTarget.files?.[0])}/>
      </div>
      <div className="fields">
        <div className="modes">
          <button type="button" aria-pressed={!importing} onClick={()=>setImporting(false)}>New card</button>
          <button type="button" aria-pressed={importing} onClick={()=>setImporting(true)}>Import PNG card</button>
        </div>
        {importing ? <p>Choose a Basement PNG with its own prompt. It goes into the category saved in the file.</p> : <>
          <label>{names[field]} name<input required name="label" maxLength={90} placeholder="Name on the card"/></label>
          <label>Group<input name="group" list="card-groups" placeholder="General" maxLength={80}/></label>
          <datalist id="card-groups">{groups.map(g=><option value={g} key={g}/>)}</datalist>
          <label>Prompt<textarea required name="text" rows={5} maxLength={8000}
            placeholder="Describe what this option adds to a scene."/></label>
          <p>One PNG saves the picture and prompt together. Your original image stays untouched.</p>
        </>}
        {message && <p role="alert">{message}</p>}
      </div>
    </div>
    <footer>
      <button type="button" disabled={busy} onClick={cancel}>Cancel</button>
      <button className="done" disabled={busy || !image}>{busy?'Saving…':importing?'Import card':'Save card'}</button>
    </footer>
  </form>
}
