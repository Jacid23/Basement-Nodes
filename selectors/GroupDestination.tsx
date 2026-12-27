import { useId, useMemo } from 'react'

type Props = {
  folders?: string[]
  groups?: string[]
  group: string
  defaultGroup?: string
  disabled?: boolean
  change(value:string): void
}

export function GroupDestination({folders, groups, group, defaultGroup='', disabled, change}:Props) {
  const id = useId()
  const paths = useMemo(()=>[...(folders || [])].sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})),[folders])
  const folder = paths.includes(group) ? group : ''
  const choices = groups?.filter(g=>!paths.includes(g))
  return <>
    {!!paths.length && <label className="group-destination">Folder
      <select aria-label="Thumbnail folder" name={folder ? 'group' : undefined} title={folder || 'Custom group'}
        disabled={disabled} value={folder} onChange={e=>change(e.currentTarget.value || defaultGroup)}>
        <option value="">Custom group</option>
        {paths.map(path=><option key={path} value={path}>{path}</option>)}
      </select>
    </label>}
    {!folder && <label>Group
      <input name="group" type="text" list={choices?.length ? id : undefined} placeholder={defaultGroup || 'General'}
        maxLength={80} disabled={disabled} value={group} onChange={e=>change(e.currentTarget.value)}/>
      {!!choices?.length && <datalist id={id}>{choices.map(g=><option value={g} key={g}/>)}</datalist>}
    </label>}
  </>
}
