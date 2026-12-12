import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, it } from 'vitest'
import { Session, type Vault } from '../src/core/session'

// Real model, demo Drive. Run with: MLX_E2E=1 npm test  (Apple Silicon; downloads the default model)
it.runIf(process.env.MLX_E2E)('organises the demo Drive with a local MLX model', async () => {
  const vault: Vault = { read: () => null, write() {}, delete() {} }
  const session = new Session(process.env.MLX_E2E_DIR ?? mkdtempSync(join(tmpdir(), 'org-')), vault, { progress() {}, changed() {} })
  try {
    await session.connectDemo()
    await session.scan()
    let t = Date.now()
    await session.startModel()
    console.log('model ready in', (Date.now() - t) / 1000, 's')
    t = Date.now()
    await session.suggestFolders()
    console.log('folders', session.state().taxonomy)
    await session.plan()
    console.log('planned in', (Date.now() - t) / 1000, 's')
    for (const p of session.state().proposals) {
      console.log(`${p.selected ? '[x]' : '[ ]'} ${p.oldPath}/${p.oldName} -> ${p.folder ?? '(stay)'}/${p.newName} ${p.confidence} ${p.error ?? ''}`)
    }
    expect(session.state().proposals.filter((p) => p.status === 'failed')).toHaveLength(0)
    const result = await session.apply()
    console.log('apply', result, 'undo', await session.undo())
    expect(result.failed).toBe(0)
  } finally {
    session.dispose()
  }
}, 30 * 60_000)
