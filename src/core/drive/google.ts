import { FOLDER_MIME, PROTECT_MARKER, type DriveItem } from '../types'
import type { DriveProvider, ItemUpdate } from './provider'

const API = 'https://www.googleapis.com/drive/v3'
const FIELDS = 'id,name,mimeType,parents,modifiedTime,size,ownedByMe,trashed,capabilities(canRename)'

interface RawFile {
  id: string
  name: string
  mimeType: string
  parents?: string[]
  modifiedTime?: string
  size?: string
  ownedByMe?: boolean
  trashed?: boolean
  capabilities?: { canRename?: boolean }
}

const toItem = (f: RawFile): DriveItem => ({
  id: f.id,
  name: f.name,
  mimeType: f.mimeType,
  parentId: f.parents?.[0] ?? null,
  modifiedTime: f.modifiedTime,
  size: f.size ? Number(f.size) : undefined,
  ownedByMe: f.ownedByMe ?? false,
  canEdit: f.capabilities?.canRename ?? false,
})

export class GoogleDrive implements DriveProvider {
  constructor(
    private accessToken: () => Promise<string>,
    private fetcher: typeof fetch = fetch,
    private wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms)),
  ) {}

  private async request(path: string, init: RequestInit = {}): Promise<Response> {
    const idempotent = !init.method || init.method === 'GET'
    for (let attempt = 0; ; attempt++) {
      const res = await this.fetcher(`${API}${path}`, {
        ...init,
        headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${await this.accessToken()}` },
      })
      if (res.ok) return res
      const body = await res.text()
      // A rate-limited request was not carried out, so it is safe to repeat even when it writes.
      const limited = res.status === 429 || (res.status === 403 && /rateLimitExceeded/i.test(body))
      if (attempt < 5 && (limited || (idempotent && res.status >= 500))) {
        await this.wait(2 ** attempt * 1000)
        continue
      }
      throw new Error(`Google Drive ${res.status}: ${body.slice(0, 300)}`)
    }
  }

  private async json<T>(path: string, init?: RequestInit): Promise<T> {
    return (await this.request(path, init)).json() as Promise<T>
  }

  private async list(q: string): Promise<DriveItem[]> {
    const items: DriveItem[] = []
    let pageToken: string | undefined
    do {
      const params = new URLSearchParams({ q, pageSize: '1000', fields: `nextPageToken,files(${FIELDS})` })
      if (pageToken) params.set('pageToken', pageToken)
      const page = await this.json<{ files: RawFile[]; nextPageToken?: string }>(`/files?${params}`)
      items.push(...page.files.map(toItem))
      pageToken = page.nextPageToken
    } while (pageToken)
    return items
  }

  async email() {
    const about = await this.json<{ user: { emailAddress: string } }>('/about?fields=user(emailAddress)')
    return about.user.emailAddress
  }

  async rootId() {
    return (await this.json<{ id: string }>('/files/root?fields=id')).id
  }

  listOwned() {
    return this.list("'me' in owners and trashed=false")
  }

  async protectedParents() {
    const markers = await this.list(`name='${PROTECT_MARKER}' and trashed=false`)
    return new Set(markers.flatMap((m) => (m.parentId ? [m.parentId] : [])))
  }

  async get(id: string) {
    try {
      const raw = await this.json<RawFile>(`/files/${encodeURIComponent(id)}?fields=${encodeURIComponent(FIELDS)}`)
      return raw.trashed ? null : toItem(raw)
    } catch (error) {
      if (String(error).includes('Google Drive 404')) return null
      throw error
    }
  }

  children(parentId: string) {
    return this.list(`'${parentId.replace(/['\\]/g, '\\$&')}' in parents and trashed=false`)
  }

  async createFolder(name: string, parentId: string) {
    const made = await this.json<{ id: string }>('/files?fields=id', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, mimeType: FOLDER_MIME, parents: [parentId] }),
    })
    return made.id
  }

  async update(id: string, change: ItemUpdate) {
    const params = new URLSearchParams({ fields: 'id' })
    if (change.parentId) {
      const current = await this.get(id)
      if (!current) throw new Error('File no longer exists')
      params.set('addParents', change.parentId)
      if (current.parentId) params.set('removeParents', current.parentId)
    }
    // Name and folder go in one call, so a file is never left half-changed.
    await this.request(`/files/${encodeURIComponent(id)}?${params}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(change.name ? { name: change.name } : {}),
    })
  }

  async trash(id: string) {
    await this.request(`/files/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trashed: true }),
    })
  }

  async download(id: string) {
    const res = await this.request(`/files/${encodeURIComponent(id)}?alt=media`)
    return new Uint8Array(await res.arrayBuffer())
  }

  async exportAs(id: string, mimeType: string) {
    const res = await this.request(`/files/${encodeURIComponent(id)}/export?mimeType=${encodeURIComponent(mimeType)}`)
    return new Uint8Array(await res.arrayBuffer())
  }
}
