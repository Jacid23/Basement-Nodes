// @vitest-environment node
import { expect, it } from 'vitest'
import { crc32, deflateSync } from 'node:zlib'
import { readComment, writeComment } from '../selectors/imageComments'

// Tiny solid-color images. All the checks below operate on encoded bytes.
const decode = b64 => Buffer.from(b64,'base64')
const png = decode('iVBORw0KGgoAAAANSUhEUgAAAAUAAAAECAIAAADJUWIXAAAAFElEQVR4nGMMm7GGAQkwIXOI4AMAZDYBohHrZwgAAAAASUVORK5CYII=')
const jpeg = decode('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAEAAUDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAP/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFAEBAAAAAAAAAAAAAAAAAAAABf/EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/ALgEwD//2Q==')
const vp8l = decode('UklGRh4AAABXRUJQVlA4TBEAAAAvBMAAAAdQzFqVtf+BiOh/AAA=')
const vp8 = decode('UklGRjYAAABXRUJQVlA4ICoAAACwAQCdASoFAAQAAUAmJaACdLoABGaAAP6k1+KAUjhzv/yDHkp6Gs1wAAA=')
const vp8x = decode('UklGRm4AAABXRUJQVlA4WAoAAAAEAAAABAAAAwAAVlA4ICoAAACwAQCdASoFAAQAAUAmJaACdLoABGaAAP6k1+KAUjhzv/yDHkp6Gs1wAABYTVAgHgAAADx4OnhtcG1ldGE+RXhhbXBsZTwveDp4bXBtZXRhPg==')
const bytes = async blob => Buffer.from(await blob.arrayBuffer())
const chunk = (type, ...parts) => {
  const body = Buffer.concat([Buffer.from(type), ...parts.map(p=>Buffer.isBuffer(p) ? p : Buffer.from(p))])
  const data = Buffer.alloc(body.length+8)
  data.writeUInt32BE(body.length-4)
  body.copy(data,4)
  data.writeUInt32BE(crc32(body),data.length-4)
  return data
}
const tagged = (...chunks) => new Blob([png.subarray(0,33),...chunks,png.subarray(33)])
const itxt = (key,text) => chunk('iTXt',key+'\0\0\0\0\0'+text)

it.each([['PNG',png],['JPEG',jpeg],['VP8',vp8],['VP8L',vp8l],['VP8X',vp8x]])(
  'round trips Unicode %s comments without re-encoding image data', async (name,original) => {
    const input = new Blob([original])
    expect(await readComment(input)).toEqual({text:''})
    const text = 'Sunrise · café\n夕暮れ 🌒'
    const saved = await writeComment(input,text)
    expect(await readComment(saved)).toEqual({text})
    const edited = await writeComment(saved,'Short')
    expect(await readComment(edited)).toEqual({text:'Short'})
    const empty = await writeComment(edited,'')
    expect(await readComment(empty)).toEqual({text:''})
    const cleared = await bytes(empty)
    if (name==='VP8' || name==='VP8L') {
      expect(cleared.subarray(30)).toEqual(original.subarray(12))
      expect(cleared.readUIntLE(24,3)).toBe(4)
      expect(cleared.readUIntLE(27,3)).toBe(3)
    } else expect(cleared).toEqual(original)
    expect(await bytes(input)).toEqual(original)
  }
)

it('synchronizes a card with Comment and preserves unrelated metadata', async () => {
  const card = {version:1,field:'custom',group:'Wardrobe',label:'Hat',text:'A cap',extra:42}
  const workflow = itxt('workflow','{"private":"untouched"}')
  const file = tagged(itxt('BasementPrompt',JSON.stringify(card)),workflow)
  expect(await readComment(file)).toEqual({text:card.text,card})
  await expect(writeComment(file,' ')).rejects.toThrow(/prompt text/)
  const saved = await writeComment(file,'A beret')
  expect(await readComment(saved)).toEqual({text:'A beret',card:{...card,text:'A beret'}})
  const data = await bytes(saved)
  expect(data.includes(itxt('Comment','A beret'))).toBe(true)
  expect(data.includes(workflow)).toBe(true)
  expect(data.includes(png.subarray(33))).toBe(true)
  expect(data.includes(Buffer.from('A cap'))).toBe(false)
})

it('supports Latin-1, compressed text and Description fallback',async () => {
  const desc = chunk('tEXt',Buffer.from('Description\0café','latin1'))
  expect((await readComment(tagged(desc))).text).toBe('café')
  expect((await readComment(tagged(desc,chunk('tEXt','Comment\0  ')))).text).toBe('café')
  const compressed = chunk('zTXt','Comment\0\0',deflateSync(Buffer.from('été','latin1')))
  const input = tagged(desc,compressed)
  expect((await readComment(input)).text).toBe('été')
  expect((await bytes(await writeComment(input,'New'))).includes(desc)).toBe(true)
  const unicode = chunk('iTXt','Comment\0\x01\0fr\0Note\0',deflateSync('夕暮れ'))
  expect((await readComment(tagged(unicode))).text).toBe('夕暮れ')
})

it('preserves unknown WebP EXIF by declining to replace it',async () => {
  const data = decode('UklGRmQAAABXRUJQVlA4WAoAAAAIAAAABAAAAwAAVlA4ICoAAACwAQCdASoFAAQAAUAmJaACdLoABGaAAP6k1+KAUjhzv/yDHkp6Gs1wAABFWElGFAAAAEV4aWYAAE1NACoAAAAIAAAAAAAA')
  const file = new Blob([data])
  await expect(writeComment(file,'test')).rejects.toThrow(/EXIF/)
  expect(await bytes(file)).toEqual(data)
})

it('declines malformed and ambiguous comments', async () => {
  const broken = itxt('Comment','test')
  broken[broken.length-1]^=1
  const field = itxt('Comment','test')
  for (const image of [tagged(broken),tagged(field,field),tagged(itxt('BasementPrompt','{}')),
    ...[png,jpeg,vp8].map(data=>new Blob([data.subarray(0,-3)])), new Blob(['unsupported data'])]) {
    await expect(readComment(image)).rejects.toThrow()
    await expect(writeComment(image,'test')).rejects.toThrow()
  }
  await expect(writeComment(new Blob([jpeg]),'💡'.repeat(17000))).rejects.toThrow(/65,533/)
})

it('skips large encoded pixel chunks while reading the header',async () => {
  const image = new Blob([png.subarray(0,33),itxt('Comment','text'),chunk('IDAT',Buffer.alloc(2**21)),png.subarray(-12)])
  let read = 0
  const sliced = {size:image.size, slice(a,b) {const part=image.slice(a,b); read+=part.size; return part}}
  expect(await readComment(sliced)).toEqual({text:'text'})
  expect(read).toBeLessThan(16384)
})
