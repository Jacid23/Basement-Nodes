// Edit only comment segments. Blob slices keep the original encoded image stream intact.
type Bytes = Uint8Array<ArrayBuffer>
type Card = {version:1; field:string; label:string; group:string; text:string}
type Comment = {text:string; card?:Card}
type Metadata = Comment & {write(text:string):Blob}
type Span = {start:number; end:number}

const encoder = new TextEncoder()
const utf8 = new TextDecoder('utf-8', {fatal:true})
const maxMetadata = 1024 * 1024
const view = (b: Bytes) => new DataView(b.buffer, b.byteOffset, b.byteLength)
const ascii = (b: Bytes) => String.fromCharCode(...b)
function check(ok:unknown, message='Invalid or truncated image.'): asserts ok {
  if (!ok) throw Error(message)
}

class Reader {
  private offset = 0
  private buffer: Bytes = new Uint8Array(0)
  constructor(readonly file: Blob) {}
  async get(start:number, length:number) {
    check(length >= 0 && start >= 0 && start + length <= this.file.size)
    if (start < this.offset || start + length > this.offset + this.buffer.length) {
      this.offset = start
      this.buffer = new Uint8Array(await this.file.slice(start, start + Math.max(8192, length)).arrayBuffer())
      check(this.buffer.length >= length)
    }
    return this.buffer.subarray(start - this.offset, start - this.offset + length)
  }
}

function latin1(bytes:Bytes) {
  let text = ''
  for (let i=0; i<bytes.length; i+=8192) text += ascii(bytes.subarray(i, i+8192))
  return text
}

function crc32(bytes:Bytes) {
  let crc = -1
  for (const b of bytes) {
    crc ^= b
    for (let i=0; i<8; i++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0)
  }
  return (crc ^ -1) >>> 0
}

function itxt(key:string, text:string) {
  const data = encoder.encode('iTXt'+key+'\0\0\0\0\0'+text)
  const chunk = new Uint8Array(data.length + 8)
  view(chunk).setUint32(0, data.length - 4)
  chunk.set(data, 4)
  view(chunk).setUint32(data.length + 4, crc32(data))
  return chunk
}

async function inflate(data:Bytes) {
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate')).getReader()
  const parts:Bytes[] = []
  let size = 0
  try {
    for (;;) {
      const {done,value} = await stream.read()
      if (done) break
      size += value.length
      check(size<=maxMetadata,'Compressed PNG comment is too large.')
      parts.push(value)
    }
  } finally { await stream.cancel().catch(()=>{}) }
  return new Uint8Array(await new Blob(parts).arrayBuffer())
}

async function pngText(kind:string, bytes:Bytes) {
  if (kind === 'tEXt') return latin1(bytes)
  if (kind === 'zTXt') {
    check(bytes[0] === 0)
    return latin1(await inflate(bytes.subarray(1)))
  }
  check((bytes[0]===0 || bytes[0]===1) && bytes[1]===0)
  const language = bytes.indexOf(0,2)
  const translated = bytes.indexOf(0,language+1)
  check(language >= 0 && translated >= 0)
  const text = bytes.subarray(translated+1)
  return utf8.decode(bytes[0] ? await inflate(text) : text)
}

function parseCard(raw:string): Card {
  const error = 'Invalid BasementPrompt metadata.'
  check(raw.length<=65536, error)
  let item
  try { item = JSON.parse(raw) } catch { throw Error(error) }
  check(item?.version===1 && ['field','label','group','text'].every(k =>
    typeof item[k]==='string' && item[k].trim() && !item[k].includes('\0')), error)
  return item
}

async function png(r:Reader): Promise<Metadata> {
  const {file} = r
  const entries = new Map<string,{span:Span; text:string}>()
  let start = 8, image = false
  for (;;) {
    const header = await r.get(start,8)
    const size = view(header).getUint32(0)
    const kind = ascii(header.subarray(4))
    const end = start+12+size
    check(end<=file.size && /^[a-zA-Z]{4}$/.test(kind) && (start===8)===(kind==='IHDR'))
    if (kind==='IHDR' || kind==='IEND') {
      check(size===(kind==='IHDR' ? 13 : 0))
      const data = await r.get(start+4,size+8)
      check(crc32(data.subarray(0,-4))===view(data).getUint32(size+4))
      if (kind==='IEND') {
        check(image && end===file.size)
        break
      }
      check(view(data).getUint32(4) && view(data).getUint32(8))
    }
    if (kind==='IDAT' && size>0) image = true
    if (kind==='iTXt' || kind==='tEXt' || kind==='zTXt') {
      const prefix = await r.get(start+8,Math.min(size,80))
      const zero = prefix.indexOf(0)
      check(zero>0)
      const key = ascii(prefix.subarray(0,zero))
      if (key==='Comment' || key==='Description' || key==='BasementPrompt') {
        check(!entries.has(key),'Multiple PNG '+key+' fields. Choose an unambiguous image.')
        check(size<=maxMetadata,'PNG comment is too large.')
        const data = await r.get(start+4,size+8)
        check(crc32(data.subarray(0,-4))===view(data).getUint32(size+4),'Damaged PNG metadata.')
        const text = await pngText(kind,data.subarray(5+zero,-4))
        entries.set(key,{span:{start,end},text})
      }
    }
    start = end
  }
  const embedded = entries.get('BasementPrompt')
  const card = embedded && parseCard(embedded.text)
  const comment = entries.get('Comment')
  const text = [comment?.text,card?.text,entries.get('Description')?.text].find(value=>value?.trim()) ?? ''
  return {text, card, write(next) {
    // Insert after IHDR so streaming readers see text before IDAT.
    const parts: BlobPart[] = [file.slice(0,33)]
    let cursor = 33
    if (card) {
      check(next.trim(),'A Basement card needs prompt text.')
      const raw = JSON.stringify({...card,text:next})
      check(raw.length<=65536,'Basement prompt is too large.')
      parts.push(itxt('BasementPrompt',raw))
    }
    if (next || entries.has('Description')) parts.push(itxt('Comment',next))
    for (const [key,{span}] of entries) {
      if (key==='Description') continue
      parts.push(file.slice(cursor,span.start))
      cursor = span.end
    }
    parts.push(file.slice(cursor))
    return new Blob(parts,{type:'image/png'})
  }}
}

async function jpeg(r:Reader): Promise<Metadata> {
  const {file} = r
  let text = '', start = 2, frame = false, comment:Span|undefined
  for (;;) {
    check((await r.get(start,1))[0]===0xff)
    while ((await r.get(start+1,1))[0]===0xff) start++
    const header = await r.get(start+1,3)
    const kind = header[0], size = view(header).getUint16(1), end = start+2+size
    check(kind>=0xc0 && !(kind>=0xd0 && kind<=0xd9) && size>=2 && end<=file.size)
    if (kind===0xda) {
      const trailer = await r.get(file.size-2,2)
      check(frame && size>=8 && end<file.size-2 && trailer[0]===0xff && trailer[1]===0xd9)
      break
    }
    if (kind>=0xc0 && kind<=0xcf && ![0xc4,0xc8,0xcc].includes(kind)) frame = true
    if (kind===0xfe) {
      check(!comment,'Multiple JPEG comments. Choose an unambiguous image.')
      const bytes = await r.get(start+4,size-2)
      try { text = utf8.decode(bytes) } catch { text = latin1(bytes) }
      check(!text.includes('\0'),'Binary JPEG comments cannot be edited safely.')
      comment = {start,end}
    }
    start = end
  }
  return {text, write(next) {
    const bytes = encoder.encode(next)
    check(bytes.length<=65533,'JPEG comments cannot exceed 65,533 bytes.')
    const marker = new Uint8Array([0xff,0xfe,0,0])
    view(marker).setUint16(2,2+bytes.length)
    const span = comment ?? {start,end:start}
    return new Blob([file.slice(0,span.start), ...(next ? [marker,bytes] : []), file.slice(span.end)],
                    {type:'image/jpeg'})
  }}
}

// TIFF, big endian. The only IFD0 entry points to an Exif IFD with one UserComment.
// Restrict replacement to this standalone tag. Repacking unrelated EXIF can break
// vendor offsets, embedded previews and camera-specific data.
function userComment(text:string) {
  const data = new Uint8Array(54+text.length*2)
  data.set([0x4d,0x4d,0,42,0,0,0,8,
            0,1,0x87,0x69,0,4,0,0,0,1,0,0,0,26,0,0,0,0,
            0,1,0x92,0x86,0,7,0,0,0,0,0,0,0,44,0,0,0,0])
  const dv = view(data)
  dv.setUint32(32,data.length-44)
  data.set(encoder.encode('UNICODE\0'),44)
  dv.setUint16(52,0xfeff)
  for (let i=0; i<text.length; i++) dv.setUint16(54+i*2,text.charCodeAt(i))
  return data
}

function readUserComment(data:Bytes) {
  const error = 'WebP contains other EXIF metadata.'
  check(data.length>=54 && data.length%2===0,error)
  const header = userComment('')
  view(header).setUint32(32,data.length-44)
  check(header.every((b,i)=>b===data[i]),error)
  return new TextDecoder('utf-16be',{fatal:true}).decode(data.subarray(52))
}

function riffChunk(name:string, data:Bytes) {
  const chunk = new Uint8Array(8+data.length+(data.length%2))
  chunk.set(encoder.encode(name))
  view(chunk).setUint32(4,data.length,true)
  chunk.set(data,8)
  return chunk
}

async function webp(r:Reader): Promise<Metadata> {
  const {file} = r
  check(view(await r.get(4,4)).getUint32(0,true)===file.size-8)
  const ext = new Uint8Array(10)
  let extended = false, image = false, exif:Span|undefined, text = '', afterImage = 0
  for (let start=12; start<file.size;) {
    const header = await r.get(start,8)
    const kind = ascii(header.subarray(0,4))
    const size = view(header).getUint32(4,true)
    const end = start+8+size+(size%2)
    check(end<=file.size)
    if (kind==='VP8X') {
      check(start===12 && size===10)
      ext.set(await r.get(start+8,10))
      extended = true
    }
    check(kind!=='ANIM' && kind!=='ANMF' && !(ext[0]&2),'Choose a still WebP image.')
    if (kind==='VP8 ' || kind==='VP8L') {
      check(!image && (extended || start===12))
      const lossless = kind==='VP8L'
      check(size >= (lossless ? 5 : 10))
      const data = await r.get(start+8,lossless ? 5 : 10)
      const dv = view(data)
      let w:number, h:number
      if (lossless) {
        check(data[0]===0x2f && data[4]<32)
        const bits = dv.getUint32(1,true)
        w = (bits&0x3fff)+1
        h = ((bits>>>14)&0x3fff)+1
        if (!extended && (bits&0x10000000)) ext[0] |= 16
      } else {
        check(!(data[0]&1) && data[3]===0x9d && data[4]===1 && data[5]===0x2a)
        w = dv.getUint16(6,true)&0x3fff
        h = dv.getUint16(8,true)&0x3fff
      }
      check(w && h)
      if (!extended) {
        view(ext).setUint16(4,w-1,true)
        view(ext).setUint16(7,h-1,true)
      }
      image = true
      afterImage = end
    } else if (kind==='EXIF') {
      check(extended && image && !exif && size<=maxMetadata,'Cannot safely edit this WebP EXIF block.')
      text = readUserComment(await r.get(start+8,size))
      exif = {start,end}
    }
    start = end
  }
  check(image && Boolean(ext[0]&8)===Boolean(exif))
  return {text,write(next) {
    if (!next && !exif) return file
    const start = exif?.start ?? afterImage
    const end = exif?.end ?? start
    const metadata = next ? riffChunk('EXIF',userComment(next)) : new Uint8Array()
    ext[0] = next ? ext[0]|8 : ext[0]&~8
    const size = file.size-8 + (extended?0:18) + metadata.length - (end-start)
    check(size<=0xffffffff,'WebP file is too large.')
    const head = encoder.encode('RIFF\0\0\0\0WEBP')
    view(head).setUint32(4,size,true)
    return new Blob([head, riffChunk('VP8X',ext),file.slice(extended?30:12,start),metadata,file.slice(end)],
                    {type:'image/webp'})
  }}
}

async function metadata(file:Blob):Promise<Metadata> {
  const r = new Reader(file)
  const header = await r.get(0,12)
  if (ascii(header.subarray(0,8))==='\x89PNG\r\n\x1a\n') return png(r)
  if (header[0]===0xff && header[1]===0xd8) return jpeg(r)
  if (ascii(header.subarray(0,4))==='RIFF' && ascii(header.subarray(8,12))==='WEBP') return webp(r)
  throw Error('Choose a PNG, JPEG or static WebP image.')
}

export async function readComment(file:Blob):Promise<Comment> {
  const {text,card} = await metadata(file)
  return card ? {text,card} : {text}
}

export async function writeComment(file:Blob,text:string):Promise<Blob> {
  check(text.length<=65536 && !text.includes('\0'),'Use plain text up to 65,536 characters.')
  return (await metadata(file)).write(text)
}
