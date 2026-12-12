import { useEffect, useState } from 'react'
import type { Proposal } from '../../../core/types'
import { plural, Title, type Props, type Run } from '../ui'

const changes = (p: Proposal) => p.folder !== null || p.newName !== p.oldName
export const pending = (p: Proposal) => p.selected && p.status === 'proposed'
const problem = (p: Proposal) => p.status === 'failed' || p.status === 'skipped'

type View = 'changes' | 'all' | 'problems'
const PAGE = 300

export function Review({ state, run, working, go }: Props) {
  const [view, setView] = useState<View>('changes')
  const [folder, setFolder] = useState<string | null>(null)
  const [limit, setLimit] = useState(PAGE)

  const { proposals } = state
  const views: Record<View, Proposal[]> = {
    changes: proposals.filter((p) => changes(p) || p.status !== 'proposed'),
    all: proposals,
    problems: proposals.filter(problem),
  }
  // Where the ticked files are going, which is the quickest way to spot a wrong plan.
  const landing = new Map<string, number>()
  for (const p of proposals) if (pending(p) && p.folder) landing.set(p.folder, (landing.get(p.folder) ?? 0) + 1)
  const busiest = Math.max(1, ...landing.values())
  const active = folder && landing.has(folder) ? folder : null

  const shown = views[view].filter((p) => !active || p.folder === active)
  const ready = proposals.filter(pending).length
  const renames = proposals.filter((p) => pending(p) && p.newName !== p.oldName).length
  const moves = proposals.filter((p) => pending(p) && p.folder !== null).length
  const looked = Math.min(state.fileCount, proposals.filter((p) => p.status !== 'failed').length)
  const remaining = state.fileCount - looked

  const sub = proposals.length === 0
    ? working ? 'Reading your files…' : 'No plan yet.'
    : ready
      ? `${plural(renames, 'rename')} and ${plural(moves, 'move')} ticked. ${looked} of ${state.fileCount} files read.`
      : `Nothing ticked. ${looked} of ${state.fileCount} files read.`

  return (
    <>
      <Title title="Review" sub={sub}>
        {state.undoable > 0 && <button disabled={working} onClick={() => void run('undo')}>Undo last apply</button>}
        {proposals.length > 0 && <button disabled={working} onClick={() => void run('clearPlan')}>Start over</button>}
        {remaining > 0 && state.taxonomy.length > 0 && (
          <button className={ready ? '' : 'primary'} disabled={working} onClick={() => void run('plan')}>{proposals.length ? `Plan the other ${remaining}` : 'Plan changes'}</button>
        )}
        {ready > 0 && <button className="primary" disabled={working || !ready} onClick={() => void run('apply')}>Apply {plural(ready, 'change')}</button>}
      </Title>

      {proposals.length === 0 ? (
        <div className="empty big">
          {working ? 'Suggestions appear here one at a time.' : state.taxonomy.length ? 'Press Plan changes and each suggestion will appear here as the model reads your files.' : <>Choose destination folders first. <button className="text" onClick={() => go('folders')}>Go to Folders</button></>}
        </div>
      ) : (
        <>
          <div className="tabs" role="tablist">
            {(['changes', 'all', 'problems'] as View[]).map((v) => (
              <button key={v} role="tab" aria-selected={view === v} onClick={() => { setView(v); setLimit(PAGE) }}>
                {v === 'changes' ? 'Changes' : v === 'all' ? 'All files' : 'Problems'} <span>{views[v].length}</span>
              </button>
            ))}
          </div>
          <div className="review">
            <div>
              {shown.length === 0 ? <p className="empty">{view === 'problems' ? 'No files failed or were skipped.' : 'No changes to show.'}</p> : (
                <table>
                  <thead><tr><th aria-label="Include"></th><th>Name</th><th>Folder</th></tr></thead>
                  <tbody>
                    {shown.slice(0, limit).map((p) => <Row key={p.fileId} p={p} folders={state.taxonomy} run={run} working={working} />)}
                  </tbody>
                </table>
              )}
              {shown.length > limit && <div className="row"><button onClick={() => setLimit(limit + PAGE)}>Show more ({shown.length - limit} hidden, still included in Apply)</button></div>}
            </div>
            <aside className="landing">
              <h2>Where files will go</h2>
              {landing.size === 0 ? <p className="note">No moves are ticked.</p> : (
                <ul>
                  {[...landing].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([path, n]) => (
                    <li key={path}>
                      <button aria-pressed={active === path} onClick={() => setFolder(active === path ? null : path)}>
                        <span>{path}</span><span>{n}</span>
                        <i style={{ width: `${(n / busiest) * 100}%` }} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {active && <button className="text" onClick={() => setFolder(null)}>Show every folder</button>}
            </aside>
          </div>
        </>
      )}
    </>
  )
}

function Row({ p, folders, run, working }: { p: Proposal; folders: string[]; run: Run; working: boolean }) {
  const [name, setName] = useState(p.newName)
  useEffect(() => setName(p.newName), [p.newName])
  const done = p.status === 'applied' || p.status === 'skipped'
  const locked = working || done
  const renamed = p.newName !== p.oldName
  const update = (change: object) => void run('updateProposal', p.fileId, change)

  return (
    <tr className={p.status === 'proposed' && !p.selected && changes(p) ? 'off' : ''}>
      <td><input type="checkbox" aria-label={`Include ${p.oldName}`} checked={p.selected} disabled={locked || !changes(p)} onChange={(e) => update({ selected: e.target.checked })} /></td>
      <td>
        <input className="name" aria-label={`New name for ${p.oldName}`} value={name} title={name} disabled={locked} spellCheck={false} onChange={(e) => setName(e.target.value)} onBlur={() => name !== p.newName && update({ newName: name })} onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
        <small>
          {p.status === 'applied' && <b className="pill good">Applied</b>}
          {p.status === 'skipped' && <b className="pill warn">Skipped</b>}
          {p.status === 'failed' && <b className="pill bad">Failed</b>}
          {p.status === 'proposed' && changes(p) && p.confidence < 0.6 && <b className="pill warn">Unsure</b>}
          {p.error ?? (renamed ? <>was <s>{p.oldName}</s></> : 'Name unchanged')}
          {!p.error && p.reason && <span> · {p.reason}</span>}
        </small>
      </td>
      <td>
        <select aria-label={`Folder for ${p.oldName}`} value={p.folder ?? ''} disabled={locked} onChange={(e) => update({ folder: e.target.value || null })}>
          <option value="">Stays put</option>
          {folders.map((f) => <option key={f}>{f}</option>)}
        </select>
        <small>{p.folder ? 'from ' : 'in '}{p.oldPath || 'My Drive'}</small>
      </td>
    </tr>
  )
}
