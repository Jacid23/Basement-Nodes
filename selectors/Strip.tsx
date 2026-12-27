import { useCallback, useEffect, useRef, useState } from 'react'
import { Aperture, Archive, ArrowRight, Check, ChevronRight, Focus, Frame, Grid2X2, Grid3X3, ImageOff, MapPin, Plus, Power, RefreshCw, Search, Sun, X } from 'lucide-react'
import { api } from '../../scripts/api.js'
import { names, refresh, update, type Field, type Item, type Catalog, type Picks } from './catalog'
import { AddCard } from './AddCard'

const icons = {framing:Frame, camera_angle:Aperture, composition:Focus, lighting:Sun, location:MapPin, custom:Grid2X2}
const outputs = {framing:'camera', camera_angle:'camera', composition:'camera', lighting:'lighting', location:'location', custom:'prompt'}

function OutputGuide({fields, field}: {fields: Field[]; field: Field}) {
  const output = outputs[field]
  const parts = fields.filter(key => outputs[key] === output).map(key => names[key])
  return <div className="routes" aria-label="Scene Loader outputs" role="group">
    <span>{parts.join(' + ')} <ArrowRight size={14} aria-label="feeds"/> <b>{output}</b></span>
    <span>All enabled picks + input <ArrowRight size={14} aria-label="feed"/> <b>prompt</b></span>
  </div>
}

export function Thumbnail({item}: {item: Item}) {
  const [missing, setMissing] = useState('')
  if (missing === item.thumb) return <ImageOff aria-hidden size={19}/>
  return <img loading="lazy" decoding="async" alt="" draggable={false}
    src={api.apiURL('/basement/visual-thumbnail/' + item.thumb)} onError={() => setMissing(item.thumb)}/>
}

export function Strip(props: Picks & {catalog?:Catalog;error:boolean}) {
  const [field, open] = useState<Field>()
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const {catalog, fields, saved, values, paused, choose} = props
  const items = catalog?.items || []
  const combined = fields.length === 5
  async function reload() {
    setBusy(true)
    setFailed(false)
    try { await refresh() } catch { setFailed(true) } finally {setBusy(false)}
  }
  if (props.error || failed) return <button className="retry" onClick={reload}>Library unavailable · Retry</button>
  return <>
    {combined && <div className="toolbar">
      <button onClick={()=>open('framing')}>Browse library <span>{catalog ? items.filter(i=>i.field!=='theme' && fields.includes(i.field)).length : '…'}</span></button>
      {!!catalog?.skipped && <small title={catalog.warnings?.join('\n')}>{catalog.skipped} skipped</small>}
      <button disabled={busy} onClick={reload} title="Scan the PNG library"><RefreshCw size={15}/>{busy?'Scanning…':'Refresh'}</button>
    </div>}
    <div className={'strip ' + (combined ? 'stack' : fields.length === 1 ? 'place' : '')}>
      {fields.map(key => {
        const off = values[key] === 'None'
        const value = off ? paused[key] : values[key]
        const selected = items.find(i => i.field === key && i.value === value)
        const Icon = icons[key]
        const label = selected?.label || value
        const details = selected?.text || saved[key]?.text
        const button = <button key={key} disabled={!catalog} onClick={() => open(key)}
          aria-haspopup="dialog" title={details || 'Browse ' + names[key].toLowerCase()}>
          <span className="example">{selected ? <Thumbnail item={selected}/> : <Icon aria-hidden size={22}/>}</span>
          <span className="caption"><b>{names[key]}
            {combined && <small><ArrowRight size={13} aria-label="feeds"/>{outputs[key]}</small>}
          </b>
            <span>{label || (combined?'Choose…':'Browse')}{label && !selected && (details?' · saved':' · missing')}</span>
          </span>
          {(combined || key==='location') && <ChevronRight size={16}/>}
        </button>
        if (!combined) return button
        return <div className="pick" key={key} data-paused={!!value && off}>
          {button}
          <button className="power" disabled={!value} aria-pressed={!off}
            aria-label={'Use ' + names[key].toLowerCase()} title={off?'Enable this choice':'Disable and remember this choice'}
            onClick={()=>choose(key,off?value!:'None',!off)}><Power size={16}/></button>
        </div>
      })}
    </div>
    {field && <Library {...props} field={field} items={items} close={() => open(undefined)}/>}
  </>
}

const scaleKey = 'Basement.SceneLoader.thumbnailScale'
function ThumbnailScale({onScale}: {onScale: (size: number) => void}) {
  const [percent, setPercent] = useState(() => {
    try {
      const saved = Number(localStorage.getItem(scaleKey))
      if (saved >= 80 && saved <= 180) return saved
    } catch { /* Storage is optional for a temporary browser session. */ }
    return 100
  })
  useEffect(() => { onScale(percent / 100) }, [percent, onScale])
  return <label className="scale" title={'Thumbnail size · ' + percent + '%'}>
    <Grid3X3 size={15} aria-hidden/>
    <input type="range" aria-label="Thumbnail size" aria-valuetext={percent + '%'}
      min={80} max={180} step={5} value={percent}
      onChange={e => {
        setPercent(e.target.valueAsNumber)
        try { localStorage.setItem(scaleKey, e.target.value) } catch { /* Session only. */ }
      }}/>
    <Grid2X2 size={20} aria-hidden/>
  </label>
}

export function Library({fields, values, paused, choose, field: initial, items, close, builder}: Omit<Picks,'saved'> & {
  field: Field; items: Item[]; close(): void
  builder?: {draft:string; adding:boolean; group?:string; folders?:string[]; select(item:Item):void}
}) {
  const title = builder ? 'Prompt library' : 'Scene library'
  const [field, setField] = useState(initial)
  const [query, search] = useState('')
  const [group, filter] = useState<string|undefined>(builder?.group)
  const [preview, setPreview] = useState<Item>()
  const [editing, edit] = useState(!!builder?.adding)
  const [remove, confirm] = useState<Item>()
  const [notice, say] = useState('')
  const [undo, setUndo] = useState<string>()
  const [busy, setBusy] = useState(false)
  const modal = useRef<HTMLDialogElement>(null)
  const setScale = useCallback((size: number) => {
    modal.current?.style.setProperty('--scale', String(size))
  }, [])
  const list = useRef<HTMLDivElement>(null)
  const category = items.filter(i => i.field === field)
  const groups = [...new Set(category.map(i=>i.group))]
  const matches = category.filter(i => (!group || i.group === group)
    && (i.label + ' ' + i.group + ' ' + i.text).toLowerCase().includes(query.trim().toLowerCase()))
  const current = values[field] === 'None' ? paused[field] : values[field]
  const selection = category.find(i => i.value === current)
  const detail = preview || selection
  useEffect(() => {
    const el = modal.current!
    el.showModal()
    return () => el.close()
  }, [])
  useEffect(() => {
    // Changing views removes the active button. Keep keyboard events inside the dialog.
    const target = editing ? 'input[type="file"]' : 'input[type="search"]'
    modal.current?.querySelector<HTMLInputElement>(target)?.focus({preventScroll:true})
  }, [editing])
  useEffect(() => {
    setPreview(undefined)
    confirm(undefined)
    if (list.current) list.current.scrollTop = 0
  }, [query, field, group, editing])
  async function archive(item?:Item) {
    if (busy) return
    setBusy(true)
    try {
      const result = item ? await update('archive',{thumb:item.thumb}) : await update('restore',{token:undo!})
      if (item && current === item.value) choose(field,'None')
      setUndo(item ? result.token : undefined)
      setPreview(undefined)
      filter(undefined)
      say(item ? item.label + ' archived' : 'Card restored')
    } catch(e) {
      say(e instanceof Error ? e.message : 'Unable to update library')
    } finally {confirm(undefined);setBusy(false)}
  }
  const hide = () => modal.current?.close()
  return <dialog ref={modal} onClose={close} aria-label={title}
    onKeyDown={e => {
      if (e.key !== 'Escape' || e.nativeEvent.isComposing) return
      e.preventDefault()
      e.stopPropagation()
      hide()
    }}
    onClick={e => { if (e.target === modal.current && !editing) hide() }}>
    <div className="library">
      <header>
        <h2>{editing ? 'Add to library' : title}</h2>
        {!editing && <>
          <ThumbnailScale onScale={setScale}/>
          <label><Search size={17}/><input type="search" aria-label="Search examples" value={query}
            placeholder={'Search ' + names[field].toLowerCase()} onChange={e => search(e.target.value)}/></label>
          <button onClick={()=>edit(true)}><Plus size={16}/>Add card</button>
        </>}
        <button aria-label="Close" onClick={hide}><X size={20}/></button>
      </header>
      {editing ? <AddCard field={field} groups={groups} draft={builder?.draft} group={group} folders={builder?.folders}
        count={items.length} libraryChanged={()=>{filter(undefined);search('');say('');setUndo(undefined)}}
        cancel={()=>edit(false)} finish={(name,item)=>{
        if (builder && item && item.field !== 'theme') { builder.select(item); hide(); return }
        edit(false);search('');filter(undefined);say('Added ' + name)
      }}/> : <>
        {fields.length > 1 && <div className="controls">
          <nav aria-label="Prompt controls">
            {fields.map(key => <button key={key} aria-pressed={key === field}
              onClick={() => {setField(key); search('');filter(undefined)}}>{names[key]}
              {values[key] && values[key] !== 'None' && <Check size={14}/>}
            </button>)}
          </nav>
          {fields.length === 5 && <OutputGuide fields={fields} field={field}/>}
        </div>}
        {groups.length > 1 && <nav aria-label="Groups" className="groups">
          <button aria-pressed={!group} onClick={()=>filter(undefined)}>All</button>
          {groups.map(g => {
            const theme = field==='location' && items.find(i => i.field === 'theme' && i.label === g)
            return <button key={g} aria-pressed={group===g} onClick={()=>filter(g)}>
              {theme && <Thumbnail item={theme}/>}{g}
            </button>
          })}
        </nav>}
        {notice && <div className="notice" role="status">{notice}
          {undo && <button disabled={busy} onClick={()=>archive()}>Undo archive</button>}
          <button aria-label="Dismiss" onClick={()=>say('')}><X size={15}/></button></div>}
        <div className="cards" ref={list} onPointerLeave={()=>setPreview(undefined)}>
          {matches.map(item=><button key={item.thumb} aria-pressed={selection===item}
            onFocus={()=>setPreview(item)} onBlur={()=>setPreview(undefined)}
            onPointerEnter={()=>setPreview(item)} onClick={()=>{
              if (builder) { builder.select(item); hide() }
              else { choose(field,item.value);confirm(undefined) }
            }}>
            <span className="example"><Thumbnail item={item}/></span>
            <b>{item.label}{field==='custom' && !group && <small>{item.group}</small>}</b>
            {selection===item && <span className="tick"><Check size={16}/></span>}
          </button>)}
          {!matches.length && <p role="status">{category.length ? 'No matches.' : 'No cards yet.'}
            {category.length ? <button onClick={()=>{search('');filter(undefined)}}>Reset search</button> :
              <button onClick={()=>edit(true)}>Add a card</button>}</p>}
        </div>
        <footer>
          {remove ? <>
            <div className="detail"><b>Archive {remove.label}?</b><p>Moves this image out of the library. Existing workflows keep their saved text.</p></div>
            <button disabled={busy} onClick={()=>confirm(undefined)}>Cancel</button>
            <button className="done" disabled={busy} onClick={()=>archive(remove)}>Archive card</button>
          </> : <>
            <div className="detail"><b>{detail?.label || matches.length + ' cards'}</b>
              <p>{detail?.text || 'Choose a card to add its description to the prompt.'}</p></div>
            <button disabled={!current} onClick={()=>{choose(field,'None');setPreview(undefined)}}>Clear {builder?'preset':names[field].toLowerCase()}</button>
            <button aria-label="Archive selected card" title={selection?'Archive '+selection.label:'Choose a card first'}
              disabled={!selection} onClick={()=>confirm(selection)}><Archive size={17}/></button>
            <button className="done" onClick={hide}>Done</button>
          </>}
        </footer>
      </>}
    </div>
  </dialog>
}
