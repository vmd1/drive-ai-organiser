import { FOLDER_MIME, PROTECT_MARKER, SHORTCUT_MIME, type DriveItem, type FolderInfo } from './types'

export interface Scan {
  rootId: string
  items: DriveItem[]
  protectedIds: string[]
  scannedAt: string
}

export interface Tree {
  folders: FolderInfo[]
  /** Files that may be renamed or moved, with the path of the folder they are in. */
  files: { item: DriveItem; path: string }[]
}

/** Walk down from My Drive. Anything not reachable from there (e.g. inside someone else's folder) is left out. */
export function buildTree(scan: Scan, lockedIds: Set<string>): Tree {
  const byParent = new Map<string, DriveItem[]>()
  for (const item of scan.items) {
    if (!item.parentId) continue
    const siblings = byParent.get(item.parentId)
    if (siblings) siblings.push(item)
    else byParent.set(item.parentId, [item])
  }

  const protectedIds = new Set(scan.protectedIds)
  const tree: Tree = { folders: [], files: [] }
  const seen = new Set<string>()

  const walk = (parentId: string, path: string, isProtected: boolean, isLocked: boolean) => {
    for (const item of byParent.get(parentId) ?? []) {
      if (seen.has(item.id)) continue
      seen.add(item.id)
      if (item.mimeType === FOLDER_MIME) {
        const childPath = path ? `${path}/${item.name}` : item.name
        const childProtected = isProtected || protectedIds.has(item.id)
        const childLocked = isLocked || lockedIds.has(item.id)
        tree.folders.push({
          id: item.id,
          path: childPath,
          fileCount: (byParent.get(item.id) ?? []).filter((c) => c.mimeType !== FOLDER_MIME).length,
          protected: childProtected,
          locked: childLocked,
        })
        walk(item.id, childPath, childProtected, childLocked)
      } else if (!isProtected && !isLocked && item.ownedByMe && item.canEdit && item.mimeType !== SHORTCUT_MIME && item.name !== PROTECT_MARKER) {
        tree.files.push({ item, path })
      }
    }
  }

  walk(scan.rootId, '', protectedIds.has(scan.rootId), false)
  tree.folders.sort((a, b) => a.path.localeCompare(b.path))
  return tree
}
