import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent } from 'react'
import { ChevronLeft, ChevronRight, Eye, Zap } from 'lucide-react'
import { app } from '../../scripts/app.js'
import { api } from '../../scripts/api.js'
import { concealed, eligible, hiddenBuilders, ranges, reveal, roll, type RollGraph, type Slot } from './rolls'
import type { Catalog, Item } from './catalog'

type Host = {graph?:RollGraph;mode?:number}
const empty:Slot[] = []
const capacity = 5

function SymbolFace({card, covered, wide}:{card?:Item;covered:boolean;wide:boolean}) {
  const src = !covered && card && api.apiURL('/basement/visual-thumbnail/'+card.thumb)
  return <div className="face">
    {wide && src && <span className="backdrop" style={{backgroundImage:`url("${src}")`}}/>}
    {src ? <img alt="" decoding="async" draggable={false} src={src}/> : <i>{covered?'?':'7'}</i>}
  </div>
}

function Reel({slot, spinning, index, count}:{slot?:Slot;spinning:boolean;index:number;count:number}) {
  const covered = !!slot && concealed.has(slot.entry.node)
  const label = covered ? 'Blind' : slot?.item?.label || slot?.range.name
  const pool = slot?.range.items || []
  const strip = useMemo(()=>{
    if (!spinning) return []
    const start = slot?.item ? pool.indexOf(slot.item) : index
    return Array.from({length:6},(_,i)=>covered || !pool.length ? undefined : pool[(start+i+1)%pool.length])
  },[slot,spinning,covered,index])
  // The last reel always settles before the 1.42 second queue deadline.
  const timing = count<2 ? 1 : index/(count-1)
  return <div className="reel" style={{'--duration':(.84+.5*timing)+'s'} as CSSProperties}>
    <div className="drum" aria-hidden>
      <SymbolFace card={slot?.item} covered={covered} wide={count<3}/>
      {strip.map((card,i)=><SymbolFace key={i} card={card} covered={covered} wide={count<3}/>)}
    </div>
    {label && <b title={label}>{label}</b>}
  </div>
}

function ReelBank({slots, spinning}:{slots:Slot[];spinning:boolean}) {
  const [page,setPage] = useState(0)
  const pages = Math.ceil(slots.length/capacity)
  const current = Math.min(page, Math.max(0,pages-1))
  const start = current*capacity
  const visible = slots.slice(start,start+capacity)
  const count = visible.length || 3
  function arrow(next:boolean) {
    if (pages<2) return <span/>
    const direction = next ? 'Next' : 'Previous'
    return <button type="button" disabled={spinning} aria-label={direction+' reels'}
      title={direction+' reels'} onClick={()=>setPage((current+pages+(next?1:-1))%pages)}>
      {next?<ChevronRight size={19}/>:<ChevronLeft size={19}/>}
    </button>
  }
  return <>
    <div className="marquee">{arrow(false)}<Zap size={15} fill="currentColor"/>Wildcard<Zap size={15} fill="currentColor"/>{arrow(true)}</div>
    <div className="reels" style={{'--count':count} as CSSProperties}>
      {Array.from({length:count},(_,i)=><Reel key={i} slot={visible[i]} spinning={spinning} index={i} count={count}/>)}
    </div>
    {pages>1 && <small className="bank" aria-live="polite">{start+1}–{start+count} / {slots.length}</small>}
  </>
}

function Handle({inactive, spin}:{inactive:boolean;spin():void}) {
  const drag = useRef<{y:number;span:number;id:number}|undefined>(undefined)
  function move(e:PointerEvent<HTMLButtonElement>) {
    const start = drag.current
    if (!start || start.id!==e.pointerId) return
    const amount = (e.clientY-start.y)/start.span
    e.currentTarget.style.setProperty('--pull',String(Math.max(0,Math.min(1,amount))))
    return amount
  }
  function release(e:PointerEvent<HTMLButtonElement>) {
    const amount = move(e)
    if (amount===undefined) return
    drag.current = undefined
    e.currentTarget.removeAttribute('data-drag')
    e.currentTarget.style.removeProperty('--pull')
    if (e.type==='pointerup' && (Math.abs(amount)<.055 || amount>=.48)) spin()
  }
  return <button className="handle" type="button" aria-label="Pull wildcard lever" disabled={inactive}
    title="Drag down or click to spin" onPointerDown={e=>{
      if (!e.isPrimary || e.button!==0 || inactive) return
      e.currentTarget.setPointerCapture(e.pointerId)
      drag.current={y:e.clientY,span:e.currentTarget.getBoundingClientRect().height*.64,id:e.pointerId}
      e.currentTarget.dataset.drag=''
    }} onPointerMove={move} onPointerUp={release} onPointerCancel={release} onLostPointerCapture={release}
    onClick={e=>{if (!e.detail) spin()}}>
    <span className="track"/><span className="shaft"/><span className="knob"/><span className="pull-word">Pull</span>
  </button>
}

export function WildcardLever({node,catalog}:{node:Host;catalog?:Catalog}) {
  const choices = useMemo(()=>ranges(catalog?.items || []),[catalog])
  const [slots,setSlots] = useState(empty)
  const [spin,setSpin] = useState<Slot[]>()
  const [blind,setBlind] = useState(false)
  const [queue,setQueue] = useState(false)
  const [hidden,setHidden] = useState(0)
  const [message,say] = useState('')
  const timer = useRef<number|undefined>(undefined)
  const running = useRef(false)

  function sync() {
    const next = eligible(node.graph,choices)
    setSlots(old=>old.length===next.length && old.every((s,i)=>
      s.entry===next[i].entry && s.range===next[i].range && s.item===next[i].item) ? old : next)
    setHidden(hiddenBuilders(node.graph).length)
  }
  useEffect(()=>{
    sync()
    const interval = setInterval(sync,240)
    return ()=>clearInterval(interval)
  },[node,choices])
  useEffect(()=>()=>{ clearTimeout(timer.current); running.current=false },[])
  function pull() {
    const graph = node.graph
    if (running.current || !graph || node.mode) return
    const picks = roll(graph,choices,blind)
    if (!picks.length) return
    running.current = true
    setSpin(picks)
    say('')
    const duration = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 1420
    timer.current = window.setTimeout(async ()=>{
      setSpin(undefined)
      sync()
      const active = eligible(node.graph,choices)
      const unchanged = node.graph===graph && graph===app.canvas.graph && !node.mode &&
        picks.length===active.length && picks.every((p,i)=>active[i].entry===p.entry && active[i].item===p.item)
      if (queue && unchanged) {
        try {
          const result = await app.queuePrompt(0,1)
          say(result===false?'Queue failed':'Sent to queue')
        } catch {say('Queue failed')}
      } else say(queue?'Graph changed · skipped run':picks.length+' rolled')
      running.current = false
    },duration)
  }
  const active = spin || slots
  return <div className="wild">
    <div className="cabinet" data-spinning={!!spin} data-ready={!!active.length}>
      <div className="machine">
        <ReelBank key={active.length} slots={active} spinning={!!spin}/>
        <div className="meter" role="status">
          <b>{String(active.length).padStart(2,'0')} armed</b>
          {!active.length ? (hidden ? 'Paused' : 'Set a builder to Lever') : spin ? 'Rolling…' : message || 'Ready'}
          {!!hidden && !spin && <button className="reveal" onClick={()=>{reveal(node.graph); sync();say('Revealed')}}>
            <Eye size={13}/>Reveal</button>}
        </div>
      </div>
      <Handle inactive={!!spin || !active.length} spin={pull}/>
    </div>
    <div className="lever-options">
      <label title="Queue this workflow once the reels stop"><input type="checkbox" disabled={!!spin}
        checked={queue} onChange={e=>setQueue(e.currentTarget.checked)}/>Run after spin</label>
      <label title="Hide the chosen cards until Reveal. Exports and external text previews still contain the prompt.">
        <input type="checkbox" disabled={!!spin} checked={blind} onChange={e=>setBlind(e.currentTarget.checked)}/>Blind spin</label>
    </div>
  </div>
}
