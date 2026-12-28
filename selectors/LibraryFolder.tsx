import { useEffect, useRef, useState } from 'react'
import { ArrowUp, ChevronRight, Folder, FolderOpen, HardDrive, RefreshCw } from 'lucide-react'
import { browseFolders, libraryLocation, rescan, type Directory, type LibraryLocation } from './catalog'

type Props = {
  count:number; disabled:boolean; open:boolean
  setOpen(value:boolean):void; onSwitch():void
}

function message(error:unknown) {
  return error instanceof Error ? error.message : 'Cannot read the library folder.'
}

export function LibraryFolder({count,disabled,open,setOpen,onSwitch}:Props) {
  const [location,setLocation]=useState<LibraryLocation>()
  const [path,setPath]=useState('')
  const [directory,setDirectory]=useState<Directory>()
  const [busy,setBusy]=useState<'browse'|'save'|'scan'>()
  const [error,setError]=useState('')
  const input=useRef<HTMLInputElement>(null)
  const change=useRef<HTMLButtonElement>(null)
  const list=useRef<HTMLDivElement>(null)
  const locked=location?.source==='environment'
  const label=location?.available ? count+(count===1?' preset':' presets') : location?.source==='default'
    ? 'Created on first save' : 'Folder unavailable'

  useEffect(()=>{
    let active=true
    libraryLocation('status').then(value=>{if (active) setLocation(value)})
      .catch(e=>{if (active) setError(message(e))})
    return ()=>{active=false}
  },[])
  useEffect(()=>{
    if (open) input.current?.focus()
  },[open])

  async function browse(target:string) {
    setBusy('browse')
    setError('')
    setPath(target)
    try {
      const page=await browseFolders(target)
      setDirectory(page)
      setPath(page.path)
      if (list.current) list.current.scrollTop=0
    } catch(e) {
      setDirectory(undefined)
      setError(message(e))
    } finally {setBusy(undefined)}
  }
  function close() {
    setOpen(false)
    setError('')
    requestAnimationFrame(()=>change.current?.focus())
  }
  async function apply() {
    if (!location || !path.trim() || busy) return
    setError('')
    setBusy('save')
    const action=path===location.defaultPath?'default':path===location.sharedPath?'shared':'use'
    try {
      const result=await libraryLocation(action,path)
      setLocation(result)
      onSwitch()
      close()
      await rescan()
    } catch(e) {setError(message(e))}
    finally {setBusy(undefined)}
  }
  async function refresh() {
    setBusy('scan')
    setError('')
    try {
      setLocation(await libraryLocation('status'))
      await rescan()
    } catch(e) {setError(message(e))}
    finally {setBusy(undefined)}
  }
  if (!open || !location) return <div className="library-location">
    <FolderOpen size={19} aria-hidden/>
    <div className="location-current">
      <b>Library location</b>
      {location && <span>{locked?'Set by BASEMENT_VISUAL_ROOT':label}</span>}
      <div title={location?.path}>{location?.path || (error?'Open ComfyUI on localhost to manage folders.':'Reading folder…')}</div>
      {error && <p role="alert">{error}</p>}
    </div>
    <button type="button" ref={change} disabled={disabled || !!busy || locked || !location}
      onClick={()=>{
        if (!location) return
        setOpen(true)
        browse(location.available ? location.path : '')
      }}>Change folder</button>
    <button type="button" aria-label="Rescan library" title="Rescan library" disabled={disabled || !!busy}
      onClick={refresh}><RefreshCw size={16}/>{busy==='scan' && 'Scanning…'}</button>
  </div>

  return <div className="folder-browser" role="region" aria-label="Choose library folder" aria-busy={!!busy}
    onKeyDown={e=>{
      if (e.key==='Escape') {
        e.stopPropagation()
        e.preventDefault()
        if (!busy) close()
      }
    }}>
    <div className="folder-heading">
      <h3>Library location</h3>
      <p>Changes the preset library for all builders and scene selectors on this ComfyUI server. Files stay where they are.</p>
    </div>
    <div className="folder-path">
      <button type="button" aria-label="Show allowed libraries" title="Show allowed libraries" disabled={!!busy} onClick={()=>browse('')}><HardDrive size={17}/></button>
      <button type="button" aria-label="Parent folder" title="Parent folder" disabled={!!busy || directory?.parent==null}
        onClick={()=>browse(directory?.parent ?? '')}><ArrowUp size={17}/></button>
      <input aria-label="Library path" ref={input} type="text" spellCheck={false} autoComplete="off"
        placeholder="Paste an approved library path" value={path} readOnly={!!busy}
        onChange={e=>{setPath(e.currentTarget.value);setError('')}}
        onKeyDown={e=>{if (e.key==='Enter' && !e.nativeEvent.isComposing) {e.preventDefault();if (!busy) browse(path)}}}/>
      <button type="button" disabled={!!busy} onClick={()=>browse(path)}>Browse</button>
    </div>
    <div className="folder-shortcuts">
      <button type="button" disabled={!!busy} onClick={()=>browse(location.path)}>Current folder</button>
      <button type="button" disabled={!!busy} title={location.defaultPath}
        onClick={()=>{setPath(location.defaultPath);setDirectory(undefined);setError('')}}>Default folder</button>
      {location.sharedPath && <button type="button" disabled={!!busy} title={location.sharedPath}
        onClick={()=>browse(location.sharedPath)}>Shared library</button>}
    </div>
    <div ref={list} className="folder-list">
      {error ? <p role="alert">{error}</p> : busy==='browse' ? <p role="status">Reading folders…</p>
        : directory?.path!==path ? <p>{path===location.defaultPath?'The default library is created on first save.':'Browse to see subfolders or use the path above.'}</p>
        : directory.folders.length ? directory.folders.map(f=>
          <button type="button" key={f.path} disabled={!!busy} onClick={()=>browse(f.path)}>
            <Folder size={17}/><span>{f.name}</span><ChevronRight size={15}/>
          </button>) : <p>No subfolders. Select this folder to use it.</p>}
    </div>
    <footer>
      <button type="button" disabled={!!busy} onClick={close}>Cancel</button>
      <button type="button" className="done" disabled={!!busy || !path.trim()} onClick={apply}>
        {busy==='save'?'Switching…':'Use folder'}
      </button>
    </footer>
  </div>
}
