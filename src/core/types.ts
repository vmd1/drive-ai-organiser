export const FOLDER_MIME = 'application/vnd.google-apps.folder'
export const SHORTCUT_MIME = 'application/vnd.google-apps.shortcut'
export const PROTECT_MARKER = '.nomodify'

export interface DriveItem {
  id: string
  name: string
  mimeType: string
  parentId: string | null
  modifiedTime?: string
  size?: number
  ownedByMe: boolean
  canEdit: boolean
}

export interface FolderInfo {
  id: string
  path: string
  fileCount: number
  /** Has, or sits inside a folder that has, a .nomodify file. */
  protected: boolean
  /** The user chose to leave this folder as it is. */
  locked: boolean
}

export interface Proposal {
  fileId: string
  oldName: string
  oldParentId: string
  oldPath: string
  newName: string
  /** Destination path relative to My Drive, or null to leave the file where it is. */
  folder: string | null
  confidence: number
  reason: string
  selected: boolean
  status: 'proposed' | 'applied' | 'failed' | 'skipped'
  error?: string
}

export interface Location {
  name: string
  parentId: string
}

export interface Operation {
  batch: string
  kind: 'create_folder' | 'update'
  fileId: string
  before?: Location
  after: Location
  status: 'pending' | 'done' | 'failed' | 'undone'
  error?: string
}

export interface Settings {
  backend: 'mlx' | 'server'
  mlxModel: string
  serverUrl: string
  serverModel: string
  namingStyle: string
  /** The remote host the user has agreed to send file contents to. */
  allowedHost: string
}

export interface ModelStatus {
  state: 'stopped' | 'starting' | 'ready' | 'error'
  detail: string
}

export interface ApplyResult {
  done: number
  failed: number
  skipped: number
}

export interface AppState {
  platform: string
  mlxAvailable: boolean
  account: { email: string; demo: boolean } | null
  hasCredentials: boolean
  scannedAt: string | null
  fileCount: number
  folders: FolderInfo[]
  taxonomy: string[]
  proposals: Proposal[]
  undoable: number
  settings: Settings
  hasApiKey: boolean
  model: ModelStatus
}

export interface Progress {
  label: string
  done?: number
  total?: number
}
