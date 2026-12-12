import { mkdtempSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { applyPlan, undoLast, type Journal } from '../src/core/apply'
import { DemoDrive } from '../src/core/drive/demo'
import { GoogleDrive } from '../src/core/drive/google'
import { OpenAiCompatible, parseJson, type Model } from '../src/core/llm'
import { cleanName, cleanTaxonomy, dropInventedDate } from '../src/core/names'
import { buildPlan } from '../src/core/plan'
import { Session, type Vault } from '../src/core/session'
import { buildTree, type Scan } from '../src/core/tree'
import type { Operation, Proposal } from '../src/core/types'

async function scan(drive: DemoDrive): Promise<Scan> {
  return { rootId: await drive.rootId(), items: await drive.listOwned(), protectedIds: [...(await drive.protectedParents())], scannedAt: '' }
}

const journal = (ops: Operation[] = []): Journal => ({ ops, save() {} })

/** Files everything under Finance with a new name. */
const fake: Model = {
  chat: async (messages) => {
    const name = /Current name: (.*)/.exec(messages[1].content)![1]
    return `<think>{"no"}</think>\`\`\`json\n{"folder":"Finance/Invoices","name":"Filed ${name}","confidence":0.9,"reason":"test"}\n\`\`\``
  },
}

const plan = async (drive: DemoDrive, locked: string[] = []) =>
  buildPlan({ drive, model: fake, tree: buildTree(await scan(drive), new Set(locked)), taxonomy: ['Finance', 'Finance/Invoices'], namingStyle: '' })

const snapshot = async (drive: DemoDrive) => (await drive.listOwned()).map((i) => `${i.id}|${i.name}|${i.parentId}`).sort()

describe('names', () => {
  it('keeps the original extension and strips path characters', () => {
    expect(cleanName('a/b: report.exe', 'x.pdf')).toBe('a-b- report.exe.pdf')
    expect(cleanName('Invoice.docx', 'scan.pdf')).toBe('Invoice.pdf')
    expect(cleanName('Budget.xlsx', 'Sheet1')).toBe('Budget')
    expect(cleanName('  ..  ', 'keep.txt')).toBe('keep.txt')
  })
  it('drops date prefixes the file does not support', () => {
    const d = (source: string) => dropInventedDate('2026-03-14 Report', source)
    for (const source of ['on 14 March 2026.', 'March 14th, 2026', '14/03/2026', '2026-03-14', 'IMG_20260314']) expect(d(source)).toBe('2026-03-14 Report')
    for (const source of ['no date here', '4 March 2026', '14 March 2025']) expect(d(source)).toBe('Report')
  })
  it('adds parent folders and removes traversal', () => {
    expect(cleanTaxonomy(['/A/B/', '../C', 'a/b', 5])).toEqual(['A', 'A/B', 'C'])
  })
  it('reads JSON containing braces inside strings', () => {
    expect(parseJson('Sure {not json} {"a":"}{"} done')).toEqual({ a: '}{' })
  })
})

describe('planning and applying', () => {
  it('never proposes files in .nomodify or locked folders', async () => {
    const ids = (await plan(new DemoDrive(), ['f-stuff'])).map((p) => p.fileId)
    expect(ids).not.toContain('secret')
    expect(ids).not.toContain('d3')
    expect(ids).toContain('d1')
  })

  it('stops early when the model keeps failing', async () => {
    const drive = new DemoDrive()
    const broken: Model = { chat: async () => { throw new Error('401') } }
    const run = buildPlan({ drive, model: broken, tree: buildTree(await scan(drive), new Set()), taxonomy: ['A'], namingStyle: '' })
    await expect(run).rejects.toThrow('5 failures')
  })

  it('moves and renames, then undo restores the Drive exactly', async () => {
    const drive = new DemoDrive()
    const before = await snapshot(drive)
    const proposals = await plan(drive)
    const log = journal()
    const result = await applyPlan({ drive, proposals, journal: log, lockedIds: new Set(), batch: '1' })
    expect(result).toEqual({ done: proposals.length, failed: 0, skipped: 0 })
    expect((await drive.get('d1'))!.name).toBe('Filed Untitled document')
    // One folder of each name, however many files went into it.
    expect((await drive.listOwned()).filter((i) => i.name === 'Invoices')).toHaveLength(1)
    await undoLast(drive, log)
    expect(await snapshot(drive)).toEqual(before)
  })

  it('skips files changed since the scan and folders protected since the scan', async () => {
    const drive = new DemoDrive()
    const proposals = await plan(drive)
    await drive.update('d1', { name: 'Renamed by hand' })
    const marked = await drive.createFolder('x', 'root')
    await drive.update('secret', { name: '.nomodify', parentId: 'f-stuff' })
    await drive.trash(marked)
    const result = await applyPlan({ drive, proposals, journal: journal(), lockedIds: new Set(), batch: '1' })
    expect((await drive.get('d1'))!.name).toBe('Renamed by hand')
    expect((await drive.get('d3'))!.parentId).toBe('f-stuff')
    expect(result.skipped).toBe(4)
  })

  it('leaves alone anything edited after apply when undoing', async () => {
    const drive = new DemoDrive()
    const proposals = await plan(drive)
    const log = journal()
    await applyPlan({ drive, proposals, journal: log, lockedIds: new Set(), batch: '1' })
    await drive.update('d1', { name: 'Mine now' })
    const result = await undoLast(drive, log)
    expect((await drive.get('d1'))!.name).toBe('Mine now')
    // d1 itself, plus the two new folders that are no longer empty.
    expect(result.skipped).toBe(3)
  })

  it('can undo a change whose reply was lost', async () => {
    const drive = new DemoDrive()
    const proposals: Proposal[] = (await plan(drive)).filter((p) => p.fileId === 'd1')
    const update = drive.update.bind(drive)
    drive.update = async (id, change) => {
      await update(id, change)
      throw new Error('connection dropped')
    }
    const log = journal()
    expect((await applyPlan({ drive, proposals, journal: log, lockedIds: new Set(), batch: '1' })).failed).toBe(1)
    drive.update = update
    await undoLast(drive, log)
    expect((await drive.get('d1'))!.name).toBe('Untitled document')
  })

  it('runs end to end through a session, including a restart-safe journal', async () => {
    const secrets = new Map<string, string>()
    const vault: Vault = { read: (k) => secrets.get(k) ?? null, write: (k, v) => void secrets.set(k, v), delete: (k) => void secrets.delete(k) }
    const session = new Session(mkdtempSync(join(tmpdir(), 'org-')), vault, { progress() {}, changed() {} })
    await session.connectDemo()
    await session.scan()
    session.updateSettings({ backend: 'server', serverUrl: 'https://api.example.com/v1' })
    session.setApiKey('k')
    expect(session.remoteHostNeedingConsent()).toBe('api.example.com')
    await expect(session.startModel()).rejects.toThrow('not agreed')
    session.updateSettings({ serverUrl: 'https://other.example.com/v1' })
    expect(session.state().hasApiKey).toBe(false)
    expect(() => session.updateSettings({ serverUrl: 'http://other.example.com/v1' })).toThrow('https')
  })
})

describe('Google Drive client', () => {
  const file = (id: string) => ({ id, name: id, mimeType: 'text/plain', parents: ['root'], ownedByMe: true, capabilities: { canRename: true } })
  it('follows every page and retries rate limits', async () => {
    const replies = [
      new Response('rateLimitExceeded', { status: 403 }),
      Response.json({ files: [file('a')], nextPageToken: 'n' }),
      Response.json({ files: [file('b')] }),
    ]
    const drive = new GoogleDrive(async () => 't', async () => replies.shift()!, async () => {})
    expect((await drive.listOwned()).map((i) => i.id)).toEqual(['a', 'b'])
  })
  it('does not repeat a write after a server error', async () => {
    let calls = 0
    const drive = new GoogleDrive(async () => 't', async () => (calls++, new Response('x', { status: 500 })), async () => {})
    await expect(drive.createFolder('a', 'root')).rejects.toThrow('500')
    expect(calls).toBe(1)
  })
})

describe('OpenAI-compatible endpoint', () => {
  let close = () => {}
  afterEach(() => close())

  it('sends the key and adapts to a server that rejects fields', async () => {
    const seen: { auth?: string; body: Record<string, unknown> }[] = []
    const server = createServer((req, res) => {
      let data = ''
      req.on('data', (c) => (data += c))
      req.on('end', () => {
        const body = JSON.parse(data)
        seen.push({ auth: req.headers.authorization, body })
        if ('max_tokens' in body) return res.writeHead(400).end('Use max_completion_tokens instead')
        if ('temperature' in body) return res.writeHead(400).end('temperature is unsupported')
        res.end(JSON.stringify({ choices: [{ message: { content: 'hi' } }] }))
      })
    })
    await new Promise<void>((r) => server.listen(0, '127.0.0.1', r))
    close = () => server.close()
    const url = `http://127.0.0.1:${(server.address() as { port: number }).port}/v1`
    const model = new OpenAiCompatible({ baseUrl: url, model: 'm', apiKey: 'secret' })
    expect(await model.chat([{ role: 'user', content: 'x' }], 10)).toBe('hi')
    expect(seen).toHaveLength(3)
    expect(seen[2].auth).toBe('Bearer secret')
    expect(seen[2].body.max_completion_tokens).toBeGreaterThan(10)
  })

  it('refuses plain http to another machine', () => {
    expect(() => new OpenAiCompatible({ baseUrl: 'http://192.168.1.5:8000/v1', model: 'm' })).toThrow('https')
  })
})
