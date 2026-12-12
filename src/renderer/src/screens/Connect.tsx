import { plural, Section, Title, type Props } from '../ui'

export function Connect({ state, run, working, go }: Props) {
  const { account, scannedAt } = state
  const skipped = state.folders.filter((f) => f.protected || f.locked).length

  if (account) {
    return (
      <>
        <Title title={account.demo ? 'Demo Drive' : 'Your Drive'} sub={account.demo ? 'Made-up files, so you can try everything safely.' : account.email}>
          <button disabled={working} onClick={() => void run('disconnect')}>Disconnect</button>
          <button className={scannedAt ? '' : 'primary'} disabled={working} onClick={() => void run('scan')}>{scannedAt ? 'Scan again' : 'Scan Drive'}</button>
          {scannedAt && <button className="primary" disabled={working} onClick={() => go('model')}>Choose a model</button>}
        </Title>
        {scannedAt && (
          <>
            <dl className="stats">
              <div><dt>Files to organise</dt><dd>{state.fileCount.toLocaleString()}</dd></div>
              <div><dt>Folders today</dt><dd>{state.folders.length.toLocaleString()}</dd></div>
              <div><dt>Folders left alone</dt><dd className={skipped ? '' : 'zero'}>{skipped}</dd></div>
            </dl>
            <p className="note">Scanned {new Date(scannedAt).toLocaleString()}. Only files you own in My Drive are counted.</p>
            {state.folders.length > 0 && (
              <section className="card inventory">
                <h2>Folders in it now</h2>
                <table>
                  <thead><tr><th>Folder</th><th>Files</th></tr></thead>
                  <tbody>
                    {[...state.folders].sort((a, b) => b.fileCount - a.fileCount).slice(0, 8).map((f) => (
                      <tr key={f.id}>
                        <td>{f.path}{(f.protected || f.locked) && <span className="pill warn">Left alone</span>}</td>
                        <td>{f.fileCount.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {state.folders.length > 8 && <p className="note">The 8 fullest of {state.folders.length} folders.</p>}
              </section>
            )}
          </>
        )}
      </>
    )
  }

  return (
    <>
      <Title title="Connect your Drive" sub="Nothing is renamed or moved until you have read the plan and pressed Apply." />
      <Section title="Google Drive" about="Google needs a one-time setup so the app can sign in as you.">
        <ol className="setup">
          <li>In Google Cloud Console, create a project and enable the <b>Google Drive API</b>.</li>
          <li>On the consent screen, add yourself as a test user.</li>
          <li>Create an OAuth client ID of type <b>Desktop app</b> and download its JSON file.</li>
        </ol>
        <div className="row">
          <button disabled={working} onClick={() => void run('chooseCredentials')}>{state.hasCredentials ? 'Replace client file' : 'Choose client file…'}</button>
          <button className="primary" disabled={working || !state.hasCredentials} onClick={async () => { if (await run('connectGoogle')) await run('scan') }}>Sign in with Google</button>
        </div>
        {!state.hasCredentials && <p className="note">Sign-in unlocks once the client file is chosen.</p>}
      </Section>
      <Section title="Try it first" about="A small set of made-up files. Your own Drive is not touched.">
        <p>{plural(8, 'file')} with the usual problems: an untitled document, a scan named by a number, a final FINAL copy, and one folder that is protected.</p>
        <div className="row">
          <button disabled={working} onClick={async () => { if (await run('connectDemo')) await run('scan') }}>Use demo Drive</button>
        </div>
      </Section>
    </>
  )
}
