import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, CornerDownRight, EyeOff, Images, LockKeyhole, Power, RefreshCw, X } from 'lucide-react'
import { controls, names, refresh, type Catalog, type Field, type Item } from './catalog'
import { Library, Thumbnail } from './Strip'
import { inRange, ranges, selection, type Block } from './rolls'
import { previewParts, recordStrings, runtimeLinks, type ChainNode, type Draw } from './chainPreview'
import { refreshPrompts, watchPrompt } from './livePrompt'
import { pullStrings } from './pullStrings'

const fields: Field[] = ['custom', ...controls]
const separators = [
  ['Period', '. '], ['Comma', ', '], ['Space', ' '], ['Line', '\\n'], ['Paragraph', '\\n\\n'], ['None', ''],
]
type Props = Block & {
  node:ChainNode; catalog?:Catalog; error:boolean; last?:Draw; hidden:boolean
  change(patch:Partial<Block>):void; reveal():void
}

function ChainText({node,enabled,children}:{node:ChainNode;enabled:boolean;children:ReactNode}) {
  const [parts, setParts] = useState(()=>previewParts(node))
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const output = useRef<HTMLDivElement>(null)
  useEffect(()=>watchPrompt(node,setParts),[node])
  useLayoutEffect(()=>{
    const field = output.current
    if (field && !field.matches(':focus')) field.scrollTop = field.scrollHeight
  },[parts])
  async function pull() {
    setError('')
    const current=previewParts(node)
    setParts(current)
    if (!current.runtime?.length) {refreshPrompts();return}
    const links=runtimeLinks(node)
    setBusy(true)
    try {
      const values=await pullStrings(node,current.runtime)
      recordStrings(node,values,links)
      refreshPrompts()
    } catch (e) {
      setError(e instanceof Error?e.message:'Unable to pull text.')
    } finally {setBusy(false)}
  }
  return <>
    <div className="chain">
      <CornerDownRight size={15} aria-hidden="true"/>
      <div className="chain-text" ref={output} tabIndex={0} role="textbox" aria-readonly="true" aria-multiline="true"
        aria-label="String Out preview" title="Italics show incoming text. Bold shows what this block adds.">
        {parts.incoming && <em>{parts.incoming}</em>}{parts.added && <strong>{parts.added}</strong>}
      </div>
    </div>
    {error && <div className="pull-error" role="alert">{error}</div>}
    <div className="preview-tools">
      <span role="status">{parts.pending?'Waiting for input':parts.lastRun?'Last result':'Live'}</span>
      <button className="pull" disabled={busy || !enabled} onClick={pull} title="Read the connected text again. You’ll be asked before running any source nodes.">
        <RefreshCw size={13}/>{busy?'Pulling…':'Pull text'}
      </button>
      {children}
    </div>
  </>
}

function Separators({separator,enabled,change}:Pick<Props,'separator'|'enabled'|'change'>) {
  return <div role="group" aria-label="Quick separators" className="joins" inert={!enabled}>
    {separators.slice(0,2).map(([label,value])=><button key={label} aria-pressed={separator===value}
      onClick={()=>change({separator:value})}>{label}</button>)}
    <div className="delimiter">
      <select aria-label="More separators" title="Space, line, paragraph or no separator" value="menu"
        onChange={e=>change({separator:e.currentTarget.value})}>
        <option disabled value="menu">Separator</option>
        {separators.slice(2).map(([label,value])=><option key={label} value={value}>{label}</option>)}
      </select>
      <input aria-label="Separator" type="text" placeholder="None" value={separator}
        title="Between each string and before the preset. Use \n for a new line."
        onChange={e=>change({separator:e.currentTarget.value})}/>
    </div>
  </div>
}

export function PromptBuilder({node,catalog,error,text,separator,enabled,preset,change,scope,armed,wildcard,last,hidden,reveal,strings_only:only}: Props) {
  const [open, setOpen] = useState<'browse'|'add'>()
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const editor = useRef<HTMLTextAreaElement>(null)
  // Picks and workflow restores can change these native widget values between keystrokes.
  useLayoutEffect(() => {
    if (editor.current && editor.current.value !== text) editor.current.value = text
  }, [text, hidden, wildcard, only])
  const items = catalog?.items || []
  const options = useMemo(()=>ranges(catalog?.items || []),[catalog])
  const rollKey = wildcard || scope
  const lock = options.find(o=>o.key===rollKey)
  const suggested = preset && (options.find(o=>o.field===preset.field && o.group===preset.group)
    || options.find(o=>o.field===preset.field && o.group===null))
  const pool = lock || (!rollKey ? suggested : undefined)
  const active = wildcard ? last : preset
  const item = active && items.find(i => i.field===active.field && i.value===active.value)
  const start = open==='add' ? 'custom' : lock?.field || preset?.field || (items.some(i=>i.field==='custom') ? 'custom' : 'framing')
  const group = lock?.field===start ? lock.group || undefined : item?.field==='custom' && start==='custom' ? item.group : undefined
  const source = item?.field==='custom' ? item.group : preset && names[preset.field]
  const status = item ? (text === item.text ? '' : ' · Edited') : preset ? ' · Saved text' : ''
  const mode = wildcard ? 'On run' : armed ? 'Lever' : 'Fixed'
  const autoText = last?.text || 'A preset will be picked when you run the workflow.'
  function setMode(next:string) {
    const key = next==='Fixed' ? rollKey : pool?.key
    if (key!==undefined) change({scope:key,armed:next==='Lever',wildcard:next==='On run'?key:''})
  }
  function setGroup(key:string) {
    if (key==='only') return change({strings_only:true})
    if (key==='restore') return change({strings_only:false})
    change({strings_only:false,scope:key,armed:!!key && armed,wildcard:wildcard ? key : ''})
  }
  function step(delta:number) {
    if (!pool) return
    const index = item ? pool.items.indexOf(item) : -1
    const from = index<0 && delta<0 ? 0 : index
    select(pool.items[(from+delta+pool.items.length)%pool.items.length])
  }
  async function reload() {
    setBusy(true)
    setFailed(false)
    try { await refresh() } catch { setFailed(true) } finally { setBusy(false) }
  }
  function select(card: Item) {
    const outside = lock && !inRange(card,lock)
    change({...selection(card),wildcard:'',...(outside && {scope:'',armed:false})})
  }
  const clear = () => change({preset:undefined, text:'',armed:false,wildcard:''})
  return <>
    <div className="builder" data-enabled={enabled}>
      <div className="toolbar">
        <button className="switch" aria-label="Use this block" aria-pressed={enabled}
          title={enabled?'Pause and keep this block':'Turn on to include this block again'}
          onClick={()=>change({enabled:!enabled})}>
          <Power size={15}/>{enabled?'On':'Off'}
        </button>
        <label>{!only && rollKey && <LockKeyhole size={14}/>}
          <select aria-label="Preset group" disabled={!enabled} value={only?'only':rollKey} onChange={e=>setGroup(e.target.value)}>
            {only && <option value="restore">Restore previous selection</option>}
            <option value="">All presets</option>
            {only!==undefined && <option value="only">Strings only</option>}
            {rollKey && !lock && <option value={rollKey}>Missing group</option>}
            {options.map(o=><option key={o.key} value={o.key}>{o.name} ({o.items.length})</option>)}
          </select>
        </label>
        {!only && <button disabled={!enabled||hidden} onClick={()=>setOpen('add')} title="Save a picture with your text">New preset</button>}
        {!only && <button aria-label="Refresh library" title="Refresh library" disabled={!enabled||busy} onClick={reload}><RefreshCw size={15}/></button>}
      </div>
      {!only && <>
      {hidden ? <button className="covered" disabled={!enabled} onClick={reveal}><EyeOff size={18}/>Blind pick · Reveal</button> :
      <div className="chosen" inert={!enabled}>
        <button className="step" aria-label="Previous preset" disabled={!pool} onClick={()=>step(-1)}><ChevronLeft size={18}/></button>
        <button className="browse" aria-haspopup="dialog" onClick={()=>setOpen('browse')}>
          <span className="example">{item ? <Thumbnail item={item}/> : <Images size={24}/>}</span>
          <span className="caption"><b>{active?.label || (wildcard ? 'Random on run' : 'Browse presets')}</b>
            <span>{error||failed ? 'Library unavailable · Refresh' : wildcard ? (last?'Last pick · Click to choose':'Click for a fixed pick') :
              source ? source+status : 'Choose a picture or type below'}</span>
          </span>
        </button>
        {wildcard && last && item ? <button className="keep" onClick={()=>select({...item,text:last.text})}>Keep</button> :
          preset && <button className="clear" aria-label="Clear preset and text" title="Clear preset and text" onClick={clear}><X size={15}/></button>}
        <button className="step" aria-label="Next preset" disabled={!pool} onClick={()=>step(1)}><ChevronRight size={18}/></button>
      </div>}
      {hidden || wildcard ?
        <textarea readOnly aria-label="Wildcard result" value={hidden?'Hidden until revealed.':autoText}/> :
        <textarea aria-label="Prompt fragment" readOnly={!enabled} ref={editor} defaultValue={text} placeholder="What should this block add?"
          onChange={e=>change({text:e.currentTarget.value})}/>}
      </>}
      <Separators separator={separator} enabled={enabled} change={change}/>
      <ChainText node={node} enabled={enabled}>
        {!only && <div className="roll-options" role="group" aria-label="Wildcard mode" inert={!enabled}>
          {['Fixed','Lever','On run'].map((option,i)=><button key={option} aria-pressed={mode===option}
            title={i && !pool ? 'Choose a group or preset first' : ['Keep this text','Roll only when the wireless lever is pulled','Pick a random card for each execution'][i]}
            disabled={i>0 && !pool} onClick={()=>setMode(option)}>{option}</button>)}
        </div>}
      </ChainText>
    </div>
    {open && !hidden && <Library field={start} fields={lock && open==='browse' ? [lock.field] : fields}
      items={lock && open==='browse' ? lock.items : items} close={()=>setOpen(undefined)}
      values={preset ? {[preset.field]:preset.value} : {}} paused={{}} choose={clear}
      builder={{draft:wildcard?last?.text || '':text, adding:open==='add', group, folders:catalog?.folders, select}}/>}
  </>
}
