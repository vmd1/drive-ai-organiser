import { useCallback, useEffect, useState } from 'react'
import type { ApplyResult, Progress } from '../../core/types'
import { call, type State } from './api'
import { Connect } from './screens/Connect'
import { Folders } from './screens/Folders'
import { Model } from './screens/Model'
import { pending, Review } from './screens/Review'
import { Icon, Mark, modelName, plural, type Run, type Step } from './ui'

const QUIET = ['updateProposal', 'updateSettings', 'setFolders', 'setLocked', 'setApiKey']

export function App() {
  const [state, setState] = useState<State | null>(null)
  const [progress, setProgress] = useState<Progress | null>(null)
  const [step, setStep] = useState<Step>('connect')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const refresh = useCallback(async () => {
    const next = await call<State>('state')
    setState(next)
    setProgress(next.progress)
  }, [])

  useEffect(() => {
    void refresh()
    const offChanged = window.organiser.on('changed', () => void refresh())
    const offProgress = window.organiser.on('progress', (p) => setProgress(p as Progress | null))
    return () => {
      offChanged()
      offProgress()
    }
  }, [refresh])

  const run: Run = useCallback(async (name, ...args) => {
    // Quick edits must not flash the whole interface into its busy state.
    const quiet = QUIET.includes(name)
    setError('')
    if (!quiet) {
      setNotice('')
      setBusy(true)
    }
    try {
      const result = await call(name, ...args)
      if ((name === 'apply' || name === 'undo') && result) {
        const r = result as ApplyResult
        setNotice([
          `${name === 'apply' ? 'Applied' : 'Undid'} ${plural(r.done, 'change')}.`,
          r.skipped ? `${r.skipped} skipped.` : '',
          r.failed ? `${r.failed} failed.` : '',
        ].filter(Boolean).join(' '))
      }
      return true
    } catch (e) {
      setError(String(e instanceof Error ? e.message : e).replace(/^Error invoking remote method 'call': (Error: )?/, ''))
      return false
    } finally {
      if (!quiet) setBusy(false)
      await refresh()
    }
  }, [refresh])

  if (!state) return <div className="loading">Loading…</div>

  const { account, settings, model, taxonomy } = state
  const changes = state.proposals.filter(pending).length
  const local = settings.backend === 'mlx' || /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])/.test(settings.serverUrl)
  const nav: { id: Step; label: string; status: string; icon: 'drive' | 'model' | 'folders' | 'review' }[] = [
    { id: 'connect', label: 'Drive', icon: 'drive', status: account ? (account.demo ? 'Demo files' : account.email) : 'Not connected' },
    { id: 'model', label: 'Model', icon: 'model', status: modelName(settings.backend === 'mlx' ? settings.mlxModel : settings.serverModel) },
    { id: 'folders', label: 'Folders', icon: 'folders', status: taxonomy.length ? plural(taxonomy.length, 'destination') : 'None chosen' },
    { id: 'review', label: 'Review', icon: 'review', status: changes ? `${plural(changes, 'change')} waiting` : 'Nothing waiting' },
  ]
  const props = { state, run, working: busy || progress !== null, go: setStep }

  return (
    <div className={`frame ${state.platform}`}>
      <aside>
        <div className="brand"><Mark />Drive Organiser</div>
        <nav>
          {nav.map((item) => (
            <button key={item.id} className="step" aria-current={step === item.id ? 'page' : undefined} disabled={(item.id === 'folders' || item.id === 'review') && !account} onClick={() => setStep(item.id)}>
              <Icon name={item.icon} />
              <span>{item.label}<small>{item.status}</small></span>
            </button>
          ))}
        </nav>
        <p className="privacy">{local ? 'The model runs on this computer. File text is not sent anywhere else.' : `File names and text go to ${new URL(settings.serverUrl).host}.`}</p>
      </aside>

      <header>
        {progress ? (
          <div className="progress" role="status">
            <span>{progress.label}</span>
            {progress.total ? <span className="count">{(progress.done ?? 0) + 1} of {progress.total}</span> : null}
            {progress.total ? <progress value={progress.done} max={progress.total} /> : <progress />}
            <button onClick={() => void call('cancel')}>Stop</button>
          </div>
        ) : (
          <p className={`model-state ${model.state}`} role="status">
            <i />
            {model.state === 'ready' ? `${modelName(model.detail)} loaded` : model.state === 'starting' ? model.detail : model.state === 'error' ? 'Model failed to load' : 'Model loads when needed'}
          </p>
        )}
      </header>

      <main>
        {error && <div className="banner error" role="alert"><span>{error}</span><button className="text" onClick={() => setError('')}>Dismiss</button></div>}
        {notice && <div className="banner" role="status"><span>{notice}</span><button className="text" onClick={() => setNotice('')}>Dismiss</button></div>}
        {step === 'connect' && <Connect {...props} />}
        {step === 'model' && <Model {...props} />}
        {step === 'folders' && <Folders {...props} />}
        {step === 'review' && <Review {...props} />}
      </main>
    </div>
  )
}
