import { useMemo, useRef, useState } from 'react'
import { FolderOpen, Images, Search, TextQuote, X } from 'lucide-react'
import { FolderCard } from './FolderCard'
import { GroupDestination } from './GroupDestination'
import { canPickFolder, fromFiles, pickFolder, pictureName, type Batch } from './folderFiles'
import { refresh, type Catalog } from './catalog'

function sameFolderName(folder:string, catalog?:Catalog) {
  const name = folder.toLowerCase()
  return catalog?.folders?.some(path=>path.split('/').at(-1)?.toLowerCase()===name)
}

export function PresetImporter({catalog, caption}: {catalog?:Catalog; caption:string}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const files = useRef<HTMLInputElement>(null)
  const [batch, setBatch] = useState<Batch>()
  const [generation, next] = useState(0)
  const [group, setGroup] = useState('')
  const [saveCopy, toLibrary] = useState<boolean>()
  const [original, toOriginal] = useState(true)
  const [search, setSearch] = useState('')
  const [error, fail] = useState('')
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(0)
  const changed = useRef(new Set<string>())
  const [pending, setPending] = useState(0)
  const presets = useMemo(()=>new Map(catalog?.items.filter(i=>i.field==='custom')
    .map(i=>[i.value.toLowerCase(),i])),[catalog])
  const pictures = batch?.pictures || []
  const count = catalog?.uncaptioned || 0
  const hint = count>0 ? count+(count===1?' image needs':' images need')+' a comment before rolling.' : ''
  const possibleSource = !!batch?.writable && original && sameFolderName(batch.folder,catalog)
  const library = saveCopy ?? !possibleSource
  const target = {original:!!batch?.writable && original, library, group:group.trim()}
  const query = search.trim().toLowerCase()
  function dirty(name:string, modified:boolean) {
    if (modified) changed.current.add(name)
    else changed.current.delete(name)
    setPending(changed.current.size)
  }
  function open() {
    if (!dialog.current?.open) dialog.current?.showModal()
  }
  function load(result:Batch) {
    changed.current.clear()
    setPending(0)
    setBatch(result)
    next(n=>n+1)
    setSearch('')
    setGroup(result.folder.slice(0,80))
    // Retain an explicit opt-out, but recalculate the default for each source folder.
    toLibrary(previous=>result.writable && previous===false ? false : undefined)
    refresh().catch(()=>fail('Could not refresh the prompt library.'))
    open()
  }
  async function choose() {
    if (pending && !window.confirm('Discard unsaved drafts when another folder opens?')) return
    fail('')
    if (!canPickFolder) { files.current?.click(); return }
    setBusy(true)
    try { load(await pickFolder()) }
    catch (e) {
      if (!(e instanceof DOMException && e.name==='AbortError')) fail(e instanceof Error ? e.message : 'Unable to open the folder.')
    } finally {setBusy(false)}
  }
  const picker = <button disabled={busy || saving>0} onClick={choose}><FolderOpen size={17}/>{busy?'Opening…':'Choose folder'}</button>
  return <>
    <input hidden multiple type="file" ref={files} {...{webkitdirectory:''}} onChange={e=>{
      if (e.target.files?.length) load(fromFiles(Array.from(e.target.files)))
      e.target.value=''
    }}/>
    <div className="importer">
      <button className="open-folder" onClick={batch?open:choose} disabled={busy} aria-haspopup="dialog">
        {batch?<Images size={25}/>:<FolderOpen size={25}/>}
        <span className="caption"><b>{batch?.folder || 'Choose folder'}</b>
          <span>{batch ? pictures.length+' images'+(pending?' · '+pending+' unsaved':'') : 'PNG, JPEG or WebP'}</span>
        </span>
      </button>
      <div className="importer-tools">{batch && picker}
        <small title={caption || hint || undefined}>{error || (caption?'Caption ready':hint || 'Save one picture at a time')}</small>
      </div>
    </div>
    <dialog className="import-dialog" ref={dialog} aria-label="Preset importer"
      onKeyDown={e=>{if (e.key==='Escape' && !e.nativeEvent.isComposing) {
        e.stopPropagation();e.preventDefault();dialog.current?.close()
      }}}>
      <div className="library">
        <header>
          <h2>{batch?.folder}</h2><small>{pictures.length} images{pending?' · '+pending+' unsaved':''}</small>
          {picker}
          <label><Search size={16}/><input type="search" aria-label="Filter images" placeholder="Filter by filename"
            value={search} onChange={e=>setSearch(e.currentTarget.value)}/></label>
          <button aria-label="Close" onClick={()=>dialog.current?.close()}><X size={20}/></button>
        </header>
        <div className="destinations">
          <label><input type="checkbox" checked={target.original} disabled={!batch?.writable || saving>0}
            onChange={e=>toOriginal(e.currentTarget.checked)}/>Write file comments</label>
          <label><input type="checkbox" checked={library} disabled={saving>0}
            onChange={e=>toLibrary(e.currentTarget.checked)}/>Save to Prompt Builder</label>
          {library && <GroupDestination folders={catalog?.folders} group={group}
            defaultGroup={batch?.folder.slice(0,80)} disabled={saving>0} change={setGroup}/>}
          {caption && <span title={caption}><TextQuote size={17}/>Caption ready · Use the quote button on an image</span>}
        </div>
        {possibleSource && !library &&
          <p className="notice">This folder name also appears in the library. Inside a numbered folder, saving a comment adds the preset automatically. To make a separate copy, check Save to Prompt Builder.</p>}
        {batch && !batch.writable && <p className="notice">Library copies only. Open localhost in Edge or Chrome to update original files.</p>}
        {(!library && !target.original || library && !target.group) &&
          <p className="notice">{library?'Enter a group for the saved presets.':'Choose where to save.'}</p>}
        {error && <p className="notice" role="alert">{error}</p>}
        <div className="folder-grid" key={generation}>
          {pictures.map(picture=>{
            const key = JSON.stringify([target.group,pictureName(picture.name)]).toLowerCase()
            return <div key={picture.name} hidden={!picture.name.toLowerCase().includes(query)}>
              <FolderCard picture={picture} caption={caption} target={target} existing={presets.get(key)}
                dirty={dirty} saving={started=>setSaving(n=>n+(started?1:-1))}/>
            </div>
          })}
          {!pictures.length ? <p>No PNG, JPEG or WebP pictures in this folder. Choose the folder containing the images.</p> :
            !pictures.some(p=>p.name.toLowerCase().includes(query)) && <p>No matching filenames.</p>}
        </div>
      </div>
    </dialog>
  </>
}
