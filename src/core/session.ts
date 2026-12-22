import { createHash, randomUUID } from 'node:crypto'
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { applyPlan, lastBatch, undoLast } from './apply'
import { parseCredentials, signIn, tokenSource, type Tokens } from './drive/auth'
import { DemoDrive } from './drive/demo'
import { GoogleDrive } from './drive/google'
import type { DriveProvider } from './drive/provider'
import { checkUrl, isLocalUrl, OpenAiCompatible, type Model } from './llm'
import { MlxRuntime, mlxSupported } from './mlx'
import { cleanName, cleanTaxonomy } from './names'
import { buildPlan, suggestTaxonomy } from './plan'
import { buildTree, type Scan, type Tree } from './tree'
import type { AppState, ApplyResult, ModelStatus, Operation, Progress, Proposal, Settings } from './types'

/** Where secrets live. The app encrypts them with the operating system's keychain. */
export interface Vault {
  read(key: string): string | null
  write(key: string, value: string): void
  delete(key: string): void
}

export interface Events {
  progress(p: Progress | null): void
  changed(): void
}

interface Workspace {
  scan: Scan | null
  locked: string[]
  taxonomy: string[]
  proposals: Proposal[]
  journal: Operation[]
}

const emptyWorkspace = (): Workspace => ({ scan: null, locked: [], taxonomy: [], proposals: [], journal: [] })

const defaults = (): Settings => ({
  backend: mlxSupported() ? 'mlx' : 'server',
  mlxModel: 'mlx-community/Qwen3.5-4B-4bit',
  serverUrl: 'http://127.0.0.1:11434/v1',
  serverModel: 'qwen3.5:4b',
  allowedHost: '',
  namingStyle: 'Short descriptive title in plain words. Start with YYYY-MM-DD only for invoices, receipts, letters and meeting notes, using the date written in the file.',
})

function readJson<T>(path: string, fallback: T): T {
  try {
    return JSON.parse(readFileSync(path, 'utf8')) as T
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return fallback
    throw new Error(`${path} is damaged. Move it aside and restart.`)
  }
}

function writeJson(path: string, value: unknown) {
  writeFileSync(`${path}.tmp`, JSON.stringify(value), { mode: 0o600 })
  renameSync(`${path}.tmp`, path)
}

/** Everything the app can do, independent of Electron. */
export class Session {
  private drive: DriveProvider | null = null
  private account: AppState['account'] = null
  private ws = emptyWorkspace()
  private wsPath = ''
  private settings: Settings
  private mlx: MlxRuntime
  private model: ModelStatus = { state: 'stopped', detail: '' }
  private llm: Model | null = null
  private abort: AbortController | null = null
  private busy = false

  constructor(private dir: string, private vault: Vault, private events: Events) {
    mkdirSync(dir, { recursive: true })
    this.settings = { ...defaults(), ...readJson(join(dir, 'settings.json'), {}) }
    this.mlx = new MlxRuntime(dir, (line) => {
      // Server logs are progress while loading; afterwards they must not replace the model's name.
      if (this.model.state === 'starting') this.setModel('starting', line)
    })
  }

  state(): AppState {
    const tree = this.tree()
    return {
      platform: process.platform,
      mlxAvailable: mlxSupported(),
      account: this.account,
      hasCredentials: this.vault.read('credentials') !== null,
      scannedAt: this.ws.scan?.scannedAt ?? null,
      fileCount: tree?.files.length ?? 0,
      folders: tree?.folders ?? [],
      taxonomy: this.ws.taxonomy,
      proposals: this.ws.proposals,
      undoable: lastBatch(this.ws.journal).filter((o) => o.kind === 'update').length || lastBatch(this.ws.journal).length,
      settings: this.settings,
      hasApiKey: this.vault.read('api-key') !== null,
      model: this.model,
    }
  }

  private tree(): Tree | null {
    return this.ws.scan ? buildTree(this.ws.scan, new Set(this.ws.locked)) : null
  }

  private save() {
    if (this.wsPath) writeJson(this.wsPath, this.ws)
    this.events.changed()
  }

  private requireDrive() {
    if (!this.drive) throw new Error('Connect to Google Drive first')
    return this.drive
  }

  private async exclusive<T>(work: (signal: AbortSignal) => Promise<T>): Promise<T> {
    if (this.busy) throw new Error('Something else is still running')
    this.busy = true
    this.abort = new AbortController()
    try {
      return await work(this.abort.signal)
    } finally {
      this.busy = false
      this.events.progress(null)
      this.events.changed()
    }
  }

  cancel() {
    this.abort?.abort()
    // Also ends a model download that a planning run is waiting on.
    if (this.model.state === 'starting') this.stopModel()
  }

  private open(drive: DriveProvider, email: string, demo: boolean) {
    const key = demo ? 'demo' : createHash('sha256').update(email).digest('hex').slice(0, 16)
    this.wsPath = join(this.dir, `workspace-${key}.json`)
    if (demo) rmSync(this.wsPath, { force: true })
    this.ws = readJson(this.wsPath, emptyWorkspace())
    this.drive = drive
    this.account = { email, demo }
    this.events.changed()
  }

  connectDemo() {
    return this.exclusive(async () => this.open(new DemoDrive(), 'demo', true))
  }

  importCredentials(json: string) {
    this.vault.write('credentials', JSON.stringify(parseCredentials(json)))
    this.vault.delete('tokens')
    this.events.changed()
  }

  connectGoogle(openBrowser: (url: string) => void) {
    return this.exclusive(async () => {
      const stored = this.vault.read('credentials')
      if (!stored) throw new Error('Add your OAuth client file first')
      const client = JSON.parse(stored)
      let tokens = JSON.parse(this.vault.read('tokens') ?? 'null') as Tokens | null
      const save = (t: Tokens) => this.vault.write('tokens', JSON.stringify(t))
      const connect = async (t: Tokens) => {
        const drive = new GoogleDrive(tokenSource(client, t, save))
        this.open(drive, await drive.email(), false)
      }
      if (tokens) {
        try {
          return await connect(tokens)
        } catch {
          this.vault.delete('tokens') // Expired or revoked: sign in again.
        }
      }
      this.events.progress({ label: 'Waiting for you to sign in using your browser…' })
      tokens = await signIn(client, openBrowser)
      save(tokens)
      await connect(tokens)
    })
  }

  disconnect() {
    if (this.busy) throw new Error('Something else is still running')
    if (this.account && !this.account.demo) this.vault.delete('tokens')
    this.drive = null
    this.account = null
    this.ws = emptyWorkspace()
    this.wsPath = ''
    this.events.changed()
  }

  private async rescan() {
    const drive = this.requireDrive()
    this.events.progress({ label: 'Reading your Drive…' })
    const [rootId, items, markers] = await Promise.all([drive.rootId(), drive.listOwned(), drive.protectedParents()])
    this.ws.scan = { rootId, items, protectedIds: [...markers], scannedAt: new Date().toISOString() }
    // Keep only proposals that still describe the file as it is now.
    const files = new Map(this.tree()!.files.map((f) => [f.item.id, f.item]))
    this.ws.proposals = this.ws.proposals.filter((p) => {
      const item = files.get(p.fileId)
      return p.status === 'proposed' && item?.name === p.oldName && item.parentId === p.oldParentId
    })
    this.save()
  }

  scan() {
    return this.exclusive(() => this.rescan())
  }

  setLocked(folderId: string, locked: boolean) {
    if (this.busy) throw new Error('Something else is still running')
    this.ws.locked = locked ? [...new Set([...this.ws.locked, folderId])] : this.ws.locked.filter((id) => id !== folderId)
    const movable = new Set(this.tree()?.files.map((f) => f.item.id))
    this.ws.proposals = this.ws.proposals.filter((p) => movable.has(p.fileId))
    this.save()
  }

  updateSettings(change: Partial<Settings>) {
    const modelChanged = (['backend', 'mlxModel', 'serverUrl', 'serverModel'] as const)
      .some((k) => change[k] !== undefined && change[k] !== this.settings[k])
    if (modelChanged && this.busy) throw new Error('Stop the current task before changing the model')
    const next = { ...this.settings, ...change, allowedHost: this.settings.allowedHost }
    if (next.serverUrl !== this.settings.serverUrl) {
      checkUrl(next.serverUrl)
      // A key belongs to one server and must never be sent to another.
      if (new URL(next.serverUrl).host !== new URL(this.settings.serverUrl).host) this.vault.delete('api-key')
    }
    this.settings = next
    writeJson(join(this.dir, 'settings.json'), this.settings)
    if (modelChanged) this.stopModel()
    this.events.changed()
  }

  setApiKey(key: string) {
    if (this.busy) throw new Error('Stop the current task before changing the model')
    if (key.trim()) this.vault.write('api-key', key.trim())
    else this.vault.delete('api-key')
    this.stopModel()
  }

  /** The host that needs the user's agreement before anything is sent to it, if any. */
  remoteHostNeedingConsent(): string | null {
    const s = this.settings
    if (s.backend !== 'server' || isLocalUrl(s.serverUrl)) return null
    const { host } = new URL(s.serverUrl)
    return host === s.allowedHost ? null : host
  }

  allowHost(host: string) {
    this.settings = { ...this.settings, allowedHost: host }
    writeJson(join(this.dir, 'settings.json'), this.settings)
  }

  private setModel(state: ModelStatus['state'], detail: string) {
    this.model = { state, detail }
    this.events.changed()
  }

  async startModel() {
    if (this.model.state === 'starting') throw new Error('The model is already starting')
    const s = this.settings
    this.setModel('starting', 'Starting…')
    try {
      if (s.backend === 'mlx') {
        const url = await this.mlx.start(s.mlxModel)
        this.llm = new OpenAiCompatible({ baseUrl: url, model: s.mlxModel })
      } else {
        if (this.remoteHostNeedingConsent()) throw new Error('You have not agreed to send file contents to this server')
        this.llm = new OpenAiCompatible({
          baseUrl: s.serverUrl,
          model: s.serverModel,
          apiKey: this.vault.read('api-key') ?? undefined,
          // Turns thinking off on local servers, which otherwise spend the whole reply on it.
          extra: isLocalUrl(s.serverUrl) ? { reasoning_effort: 'none' } : {},
        })
      }
      // One tiny request proves the model really loads and answers.
      await this.llm.chat([{ role: 'user', content: 'Say OK' }], 5)
      this.setModel('ready', s.backend === 'mlx' ? s.mlxModel : s.serverModel)
    } catch (error) {
      this.llm = null
      this.mlx.stop()
      const text = error instanceof Error ? error.message : String(error)
      this.setModel('error', text === 'fetch failed' ? `Nothing is answering at ${s.serverUrl}. Check the address, and that the server is running.` : text)
      throw new Error(this.model.detail)
    }
  }

  stopModel() {
    this.mlx.stop()
    this.llm = null
    this.setModel('stopped', '')
  }

  private async requireModel() {
    if (!this.llm) {
      this.events.progress({ label: 'Loading the model (the first time, this downloads it)…' })
      await this.startModel()
    }
    return this.llm!
  }

  suggestFolders() {
    return this.exclusive(async (signal) => {
      const tree = this.tree()
      if (!tree?.files.length) throw new Error('Scan your Drive first; there are no files to organise yet')
      const model = await this.requireModel()
      this.events.progress({ label: 'Designing a folder structure…' })
      this.ws.taxonomy = await suggestTaxonomy(model, tree, signal)
      this.ws.proposals = []
      this.save()
    })
  }

  setFolders(paths: string[]) {
    if (this.busy) throw new Error('Something else is still running')
    const next = cleanTaxonomy(paths)
    if (next.join('\n') !== this.ws.taxonomy.join('\n')) this.ws.proposals = []
    this.ws.taxonomy = next
    this.save()
  }

  plan() {
    return this.exclusive(async (signal) => {
      const drive = this.requireDrive()
      const tree = this.tree()
      if (!tree || !this.ws.taxonomy.length) throw new Error('Scan your Drive and choose folders first')
      const model = await this.requireModel()
      const existing = this.ws.proposals
      const fresh: Proposal[] = []
      const all = () => {
        const seen = new Set(fresh.map((p) => p.fileId))
        return [...fresh, ...existing.filter((p) => !seen.has(p.fileId))]
      }
      const result = await buildPlan({
        drive, model, tree, existing, signal,
        taxonomy: this.ws.taxonomy,
        namingStyle: this.settings.namingStyle,
        onProgress: (p) => this.events.progress(p),
        onProposal: (p) => {
          fresh.push(p)
          this.ws.proposals = all()
          this.save()
        },
      })
      this.ws.proposals = signal.aborted ? all() : result
      this.save()
    })
  }

  clearPlan() {
    if (this.busy) throw new Error('Something else is still running')
    this.ws.proposals = []
    this.save()
  }

  updateProposal(fileId: string, change: { selected?: boolean; newName?: string; folder?: string | null }) {
    if (this.busy) throw new Error('Something else is still running')
    const p = this.ws.proposals.find((x) => x.fileId === fileId)
    if (!p || p.status === 'applied') return
    if (change.newName !== undefined) p.newName = cleanName(change.newName, p.oldName)
    if (change.folder !== undefined) p.folder = change.folder && this.ws.taxonomy.includes(change.folder) ? change.folder : null
    if (change.selected !== undefined) p.selected = change.selected
    else p.selected = p.folder !== null || p.newName !== p.oldName
    p.status = 'proposed'
    p.error = undefined
    this.save()
  }

  private journal() {
    return { ops: this.ws.journal, save: () => this.save() }
  }

  apply(): Promise<ApplyResult> {
    return this.exclusive(async () => {
      const result = await applyPlan({
        drive: this.requireDrive(),
        proposals: this.ws.proposals,
        journal: this.journal(),
        lockedIds: new Set(this.ws.locked),
        batch: randomUUID(),
        onProgress: (p) => this.events.progress(p),
      })
      this.save()
      const shown = this.ws.proposals.filter((p) => p.status !== 'proposed')
      await this.rescan()
      // Leave the outcome of this run on screen.
      const listed = new Set(shown.map((p) => p.fileId))
      this.ws.proposals = [...shown, ...this.ws.proposals.filter((p) => !listed.has(p.fileId))]
      this.save()
      return result
    })
  }

  undo(): Promise<ApplyResult> {
    return this.exclusive(async () => {
      const result = await undoLast(this.requireDrive(), this.journal(), (p) => this.events.progress(p))
      this.ws.proposals = []
      await this.rescan()
      return result
    })
  }

  dispose() {
    this.cancel()
    this.mlx.stop()
  }
}
