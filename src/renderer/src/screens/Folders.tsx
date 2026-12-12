import { useEffect, useState } from 'react'
import { plural, Title, type Props } from '../ui'

export function Folders({ state, run, working, go }: Props) {
  const saved = state.taxonomy.join('\n')
  const [text, setText] = useState(saved)
  useEffect(() => setText(saved), [saved])
  const save = () => run('setFolders', text.split('\n'))
  const existing = new Set(state.folders.map((f) => f.path.toLowerCase()))

  return (
    <>
      <Title title="Folders" sub="Files can only be moved into folders on this list.">
        <button disabled={working || !state.fileCount} onClick={() => void run('suggestFolders')}>{saved ? 'Suggest again' : 'Suggest from my files'}</button>
        <button className="primary" disabled={working || !text.trim() || !state.fileCount} onClick={async () => { if (await save()) { go('review'); await run('plan') } }}>Plan changes</button>
      </Title>

      <div className="columns">
        <section className="card">
          <h2>Destinations</h2>
          <textarea className="editor" aria-label="Destination folders, one per line" rows={12} spellCheck={false} value={text} disabled={working} onChange={(e) => setText(e.target.value)} onBlur={() => text !== saved && void save()} placeholder={'Finance\nFinance/Invoices\nSchool'} />
          <p className="note">One folder per line. Use / for a subfolder.</p>
        </section>

        <section className="card">
          <h2>How it will look</h2>
          {state.taxonomy.length === 0 ? <p className="empty">Type folders, or let the model suggest them from your file names.</p> : (
            <ul className="tree">
              {state.taxonomy.map((path) => (
                <li key={path} style={{ paddingLeft: (path.split('/').length - 1) * 20 }}>
                  <span>{path.split('/').at(-1)}</span>
                  <small>{existing.has(path.toLowerCase()) ? 'exists' : 'new'}</small>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="card">
        <h2>Leave alone</h2>
        <p className="note">Files in a ticked folder stay exactly as they are. A folder holding a .nomodify file is always ticked.</p>
        {state.folders.length === 0 ? <p className="empty">Your Drive has no folders.</p> : (
          <ul className="keep">
            {state.folders.map((f) => (
              <li key={f.id}>
                <label className="option">
                  <input type="checkbox" checked={f.locked || f.protected} disabled={f.protected || working} onChange={(e) => void run('setLocked', f.id, e.target.checked)} />
                  <span>{f.path}</span>
                  <span className="size">{f.protected ? '.nomodify' : plural(f.fileCount, 'file')}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}
