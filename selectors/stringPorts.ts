export type StringPort = {name:string; type?:string; label?:string; link?:number|null; widget?:object}
type PortNode = {
  inputs?:StringPort[]
  outputs?:{name:string; label?:string}[]
  addInput?(name:string,type:string,options?:object):unknown
  removeInput?(index:number):void
  size:number[]
  setSize(size:number[]):void
  setDirtyCanvas(bg:boolean,fg:boolean):void
}

export function portNumber(name:string) {
  if (name==='string_in') return 1
  const n = /^string_in_([2-9]|[1-9]\d+)$/.exec(name)
  return n ? Number(n[1]) : 0
}

export function stringPorts(node:{inputs?:StringPort[]}) {
  return (node.inputs || []).map((input,index)=>({input,index,n:portNumber(input.name)}))
    .filter(p=>p.n).sort((a,b)=>a.n-b.n)
}

// Keep holes in the middle usable for insertions. Only remove empty trailing
// ports so a disconnect cannot reorder wires or change a saved target slot.
export function syncStringPorts(node:PortNode) {
  const output = node.outputs?.find(o=>o.name==='string_out')
  if (output) output.label='String Out'
  // Some saved builders retained an obsolete, empty prompt socket. Let
  // LiteGraph shift the later links, leaving any still-wired input alone.
  if (node.inputs?.some(i=>i.name==='string_in')) {
    const stale=node.inputs.findIndex(i=>i.name==='prompt' && i.type==='STRING' && !i.widget && i.link==null)
    if (stale>=0) node.removeInput?.(stale)
  }
  const ports=stringPorts(node)
  if (!ports.length) return
  const last=ports.reduce((n,p)=>p.input.link!=null?p.n:n,0)
  const oldHeight=node.size[1]
  const width=node.size[0]
  let changed=false
  for (const {input,index,n} of [...ports].sort((a,b)=>b.index-a.index)) {
    if (n>last+1 && input.link==null && node.removeInput) {
      node.removeInput(index)
      changed=true
    } else input.label=n===1?'String In':'String In '+n
  }
  if (last && !ports.some(p=>p.n===last+1) && node.addInput) {
    node.addInput('string_in_'+(last+1),'STRING',{label:'String In '+(last+1),shape:7})
    changed=true
  }
  if (changed) {
    const height=Math.max(oldHeight, 446 + (stringPorts(node).length-1)*22)
    node.setSize([Math.max(width,node.size[0]),Math.max(height,node.size[1])])
    node.setDirtyCanvas(true,true)
  }
}
