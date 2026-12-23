import { ArrowLeft, ArrowRight, Download, Files, GitFork, ShieldCheck } from 'lucide-react'
import { validName } from './copies'
import type { planGraph } from './graph'
import type { Destination } from './host'

type Props = {
  plan: ReturnType<typeof planGraph>
  name: string
  setName: (text:string) => void
  busy: boolean
  back: () => void
  save: (to:Destination) => void
}

function endpoint(path:string) {
  return path.replace(/:-10$/, ' · input').replace(/:-20$/, ' · output')
}

export function Review({plan,name,setName,busy,back,save}: Props) {
  const paths = plan.rows.flatMap(row => row.paths.flatMap(id => plan.renames[id]
    ? [{id, next:plan.renames[id], name:row.name}] : []))
  const locked = busy || !validName(name)
  return <>
    <div className="review-title">
      <button className="ghost" onClick={back} disabled={busy}><ArrowLeft size={16}/> Edit</button>
      <strong>Review changes</strong>
      <span className="count">{paths.length} {paths.length === 1 ? 'path' : 'paths'}</span>
    </div>
    <div className="scroll review">
      {paths.map(({id,next,name}) => <div key={id} className="change">
        <span className="cut" title={name}>{name}</span>
        <span className="mono">{id}</span><ArrowRight size={14}/><b className="mono">{next}</b>
      </div>)}
      <div className="subtitle cap"><GitFork size={15}/> Connections · {plan.wires.length}</div>
      {plan.wires.map((w,i) => <div className="wire" key={i}>
        <span title={w.label}>{w.label}</span>
        <div className="mono"><span>{endpoint(w.from)} → {endpoint(w.to)}</span><ArrowRight size={14}/>
          <b>{endpoint(w.nextFrom)} → {endpoint(w.nextTo)}</b>
        </div>
      </div>)}
    </div>
    <div className="destination">
      <label>Copy name <input value={name} onChange={e => setName(e.target.value)} disabled={busy}
        autoComplete="off" aria-invalid={!validName(name)} maxLength={96}/></label>
      <div className="hint"><ShieldCheck size={14}/> Original stays open. Last backup kept in this browser.</div>
      <div className="actions">
        <button className="neutral" onClick={()=>save('api')} disabled={locked}
          title="Download the executable .api.json file to use in other apps"><Download size={16}/> Export API</button>
        <button className="primary" onClick={()=>save('workflow')} disabled={locked}
          title="Add a separate .json copy to ComfyUI Workflows"><Files size={16}/> Save workflow copy</button>
      </div>
    </div>
  </>
}
