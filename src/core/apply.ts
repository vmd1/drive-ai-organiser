import type { DriveProvider } from './drive/provider'
import { FOLDER_MIME, type ApplyResult, type Operation, type Progress, type Proposal } from './types'

export interface Journal {
  ops: Operation[]
  save(): void
}

const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** True if the folder, or anything above it, must not be touched. */
async function offLimits(drive: DriveProvider, folderId: string, blocked: Set<string>, rootId: string) {
  let id: string | null = folderId
  for (let depth = 0; id && depth < 100; depth++) {
    if (blocked.has(id)) return true
    if (id === rootId) return false
    id = (await drive.get(id))?.parentId ?? null
  }
  return true // Cannot trace it back to My Drive, so leave it alone.
}

export interface ApplyOptions {
  drive: DriveProvider
  proposals: Proposal[]
  journal: Journal
  lockedIds: Set<string>
  batch: string
  onProgress?: (p: Progress) => void
}

/** Carry out the ticked proposals. Updates each proposal's status in place. */
export async function applyPlan(o: ApplyOptions): Promise<ApplyResult> {
  const { drive, journal } = o
  const result: ApplyResult = { done: 0, failed: 0, skipped: 0 }
  const rootId = await drive.rootId()
  // Protection is read again now, in case a .nomodify file was added after the scan.
  const blocked = new Set([...(await drive.protectedParents()), ...o.lockedIds])
  const folderIds = new Map<string, string>()

  const ensureFolder = async (path: string) => {
    let parent = rootId
    let soFar = ''
    for (const name of path.split('/')) {
      soFar = soFar ? `${soFar}/${name}` : name
      let id = folderIds.get(soFar.toLowerCase())
      if (!id) {
        const match = (await drive.children(parent)).find(
          (c) => c.mimeType === FOLDER_MIME && c.ownedByMe && c.name.toLowerCase() === name.toLowerCase(),
        )
        if (match) id = match.id
        else {
          id = await drive.createFolder(name, parent)
          journal.ops.push({ batch: o.batch, kind: 'create_folder', fileId: id, after: { name, parentId: parent }, status: 'done' })
          journal.save()
        }
        folderIds.set(soFar.toLowerCase(), id)
      }
      if (blocked.has(id)) throw new Error(`"${soFar}" is protected`)
      parent = id
    }
    return parent
  }

  const chosen = o.proposals.filter((p) => p.selected && p.status === 'proposed')
  for (const [index, p] of chosen.entries()) {
    o.onProgress?.({ label: p.oldName, done: index, total: chosen.length })
    const skip = (why: string) => {
      p.status = 'skipped'
      p.error = why
      result.skipped++
    }
    let op: Operation | undefined
    try {
      const current = await drive.get(p.fileId)
      if (!current || current.name !== p.oldName || current.parentId !== p.oldParentId) {
        skip('Changed since the scan')
        continue
      }
      if (await offLimits(drive, p.oldParentId, blocked, rootId)) {
        skip('In a protected folder')
        continue
      }
      const parentId = p.folder ? await ensureFolder(p.folder) : p.oldParentId
      if (p.folder && (await offLimits(drive, parentId, blocked, rootId))) {
        skip('Destination is protected')
        continue
      }
      if (parentId === p.oldParentId && p.newName === p.oldName) {
        skip('Nothing to change')
        continue
      }
      // Written before the call, so a crash part way through can still be undone.
      op = {
        batch: o.batch, kind: 'update', fileId: p.fileId, status: 'pending',
        before: { name: p.oldName, parentId: p.oldParentId },
        after: { name: p.newName, parentId },
      }
      journal.ops.push(op)
      journal.save()
      await drive.update(p.fileId, {
        name: p.newName !== p.oldName ? p.newName : undefined,
        parentId: parentId !== p.oldParentId ? parentId : undefined,
      })
      op.status = 'done'
      p.status = 'applied'
      result.done++
    } catch (error) {
      // The request may still have reached Drive, so the entry stays pending for undo to check.
      p.status = 'failed'
      p.error = message(error)
      result.failed++
    }
    journal.save()
  }
  return result
}

export function lastBatch(ops: Operation[]): Operation[] {
  const live = ops.filter((o) => o.status === 'done' || o.status === 'pending')
  const batch = live.at(-1)?.batch
  return live.filter((o) => o.batch === batch)
}

/** Reverse the most recent apply, newest change first. Anything you have edited since is left alone. */
export async function undoLast(drive: DriveProvider, journal: Journal, onProgress?: (p: Progress) => void): Promise<ApplyResult> {
  const result: ApplyResult = { done: 0, failed: 0, skipped: 0 }
  const ops = lastBatch(journal.ops).reverse()
  for (const [index, op] of ops.entries()) {
    onProgress?.({ label: op.after.name, done: index, total: ops.length })
    try {
      const current = await drive.get(op.fileId)
      const matches = (l?: { name: string; parentId: string }) => !!l && current?.name === l.name && current.parentId === l.parentId
      if (op.kind === 'create_folder') {
        if (current && matches(op.after) && (await drive.children(op.fileId)).length === 0) {
          await drive.trash(op.fileId)
          result.done++
        } else result.skipped++
      } else if (matches(op.after)) {
        await drive.update(op.fileId, {
          name: op.before!.name !== op.after.name ? op.before!.name : undefined,
          parentId: op.before!.parentId !== op.after.parentId ? op.before!.parentId : undefined,
        })
        result.done++
      } else result.skipped++
      op.status = 'undone'
      op.error = undefined
    } catch (error) {
      op.error = message(error)
      result.failed++
    }
    journal.save()
  }
  return result
}
