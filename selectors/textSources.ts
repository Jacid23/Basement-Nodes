// Only reproduce deterministic text nodes. Unknown and computed sources can
// supply their actual output through the builder's execution UI message.
type Read = (name:string)=>unknown

function format(template:string,read:Read) {
  // Simple named fields and escaped braces cover Comfy's Format Text defaults.
  // Leave Python format specs and conversions for the actual node.
  let missing=false
  const text=template.replace(/\{\{|\}\}|\{([a-z])\}|[{}]/g,(token,key)=>{
    if (token==='{{' || token==='}}') return token[0]
    const v=key ? read('values.'+key) : undefined
    if (typeof v==='string' || typeof v==='number') return String(v)
    missing=true
    return ''
  })
  return missing?undefined:text
}

export function textSource(kind:string, read:Read):string|undefined {
  function text(name:string) {
    const v=read(name)
    return typeof v==='string'?v:undefined
  }
  switch(kind) {
    case 'JsonExtractString': {
      const json=text('json_string'), key=text('key')
      if (json===undefined || key===undefined) return
      // Match Comfy's plain string lookups. Embedded JSON and Python's
      // string conversion of compound values still need a run.
      try {
        const map=JSON.parse(json)
        if (!map || typeof map!=='object' || Array.isArray(map)) return
        if (!Object.hasOwn(map,key) || map[key]===null) return ''
        return typeof map[key]==='string'?map[key]:undefined
      } catch { return }
    }
    case 'PreviewAny':
      return text('source')
    case 'StringTrim': {
      const s=text('string'), mode=text('mode')
      if (mode==='Left') return s?.trimStart()
      if (mode==='Right') return s?.trimEnd()
      if (mode==='Both') return s?.trim()
      return
    }
    case 'StringReplace': {
      const s=text('string'), find=text('find'), replacement=text('replace')
      if (s!==undefined && find && replacement!==undefined) return s.split(find).join(replacement)
      return
    }
    case 'StringSubstring': {
      const s=text('string'), start=read('start'), end=read('end')
      if (s!==undefined && typeof start==='number' && typeof end==='number') {
        return Array.from(s).slice(start,end).join('')
      }
      return
    }
    case 'PrimitiveString':
    case 'PrimitiveStringMultiline':
    case 'PrimitiveNode':
    case 'String':
    case 'String Literal':
      return text('value') ?? text('string')
    case 'StringConstant':
    case 'StringConstantMultiline': {
      const s=text('string')
      return read('strip_newlines')===true ? s?.replaceAll('\n','').trim() : s
    }
    case 'Text Multiline': {
      const s=text('text')
      return s?.replace(/\n$/,'').split('\n').filter(line=>!line.trimStart().startsWith('#')).join('\n')
    }
    case 'Text Multiline (Code Compatible)':
    case 'Text String':
    case 'TextInput':
    case 'Text Input':
      return text('text')
    case 'StringConcatenate': {
      const a=text('string_a'), b=text('string_b'), sep=text('delimiter')
      if (a!==undefined && b!==undefined && sep!==undefined) return a+sep+b
      return
    }
    case 'StringFormat': {
      const template=text('f_string')
      return template===undefined?undefined:format(template,read)
    }
    case 'ImpactStringSelector': {
      const s=text('strings'), split=read('multiline'), index=read('select')
      if (s===undefined || typeof split!=='boolean' || typeof index!=='number' ||
          !Number.isSafeInteger(index) || index<0) return
      const choices=split?s.split(/\n(?=#)/).map(line=>line.trim().replace(/^#/,'')):s.split('\n')
      return choices[index%choices.length]
    }
    default:
      return
  }
}
