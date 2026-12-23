import { api } from '../../scripts/api.js'

export const names = {
  framing:'Framing', camera_angle:'Camera angle', composition:'Composition', lighting:'Lighting', location:'Scene',
}
export const controls = Object.keys(names) as Field[]
export type Field = keyof typeof names
export type Selection = Partial<Record<Field, string>>
export type Snapshot = Partial<Record<Field, {value: string; text: string}>>
export type Item = {field: Field | 'theme'; value: string; label: string; group: string; text: string; thumb: string; folder?:string}
export type Catalog = {items: Item[]; skipped?:number; warnings?:string[]}
export type Picks = {
  fields: Field[]; values: Selection; paused: Selection; saved: Snapshot
  choose(field: Field, value: string, pause?: boolean): void
}
type Subscriber = (data: Catalog) => void
const subscribers = new Set<Subscriber>()
let pending: Promise<Catalog> | undefined

export function subscribe(fn: Subscriber) {
  subscribers.add(fn)
  return () => { subscribers.delete(fn) }
}

export function refresh() {
  return pending ??= api.fetchApi('/basement/visual-catalog').then(async response => {
    if (!response.ok) throw Error('Library unavailable')
    const result: Catalog = await response.json()
    if (!Array.isArray(result.items)) throw Error('Invalid library response')
    subscribers.forEach(fn => fn(result))
    return result
  }).finally(() => { pending = undefined })
}

export async function update(action: 'import'|'archive'|'restore', data: FormData | Record<string,string>) {
  const multipart = data instanceof FormData
  const response = await api.fetchApi('/basement/scene-cards/' + action, {
    method:'POST',
    headers:{'X-Basement-Scene':'1', ...(!multipart && {'Content-Type':'application/json'})},
    body: multipart ? data : JSON.stringify(data),
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok || !result.ok) throw Error(result.error || 'Could not update the library.')
  if (pending) await pending.catch(() => {})
  await refresh()
  return result as {token?:string}
}
