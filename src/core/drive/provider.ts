import type { DriveItem } from '../types'

export interface ItemUpdate {
  name?: string
  parentId?: string
}

/** Everything the organiser is allowed to do to a Drive. There is deliberately no permanent delete. */
export interface DriveProvider {
  email(): Promise<string>
  rootId(): Promise<string>
  /** Every non-trashed file and folder the user owns. */
  listOwned(): Promise<DriveItem[]>
  /** IDs of folders that directly contain a .nomodify file, whoever owns it. */
  protectedParents(): Promise<Set<string>>
  get(id: string): Promise<DriveItem | null>
  children(parentId: string): Promise<DriveItem[]>
  createFolder(name: string, parentId: string): Promise<string>
  update(id: string, change: ItemUpdate): Promise<void>
  /** Only used by undo, on an empty folder the organiser itself created. */
  trash(id: string): Promise<void>
  download(id: string): Promise<Uint8Array>
  exportAs(id: string, mimeType: string): Promise<Uint8Array>
}
