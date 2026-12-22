import { useEffect, useState } from 'react'
import { Section, Title, type Props } from '../ui'

const MLX_MODELS = [
  { id: 'mlx-community/Qwen3.5-4B-4bit', name: 'Qwen3.5 4B', note: 'Quick. Check its suggestions.', size: '3 GB' },
  { id: 'mlx-community/Qwen3.8-27B-4bit', name: 'Qwen3.8 27B', note: 'Larger and slower. Needs 24 GB of memory.', size: '16 GB' },
  { id: 'mlx-community/Qwen3.5-0.8B-4bit', name: 'Qwen3.5 0.8B', note: 'For testing only.', size: '0.7 GB' },
]

export function Model({ state, run, working, go }: Props) {
  const { settings, model } = state
  const [form, setForm] = useState(settings)
  const [key, setKey] = useState('')
  useEffect(() => setForm(settings), [settings.backend, settings.mlxModel, settings.serverUrl, settings.serverModel, settings.namingStyle])
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change })
  const custom = !MLX_MODELS.some((m) => m.id === form.mlxModel)

  const save = async () => {
    if (!(await run('updateSettings', form))) return false
    if (key) {
      if (!(await run('setApiKey', key))) return false
      setKey('')
    }
    return true
  }

  return (
    <>
      <Title title="Model" sub="The model reads the start of each file and suggests a name and a folder.">
        {model.state === 'ready' && <button disabled={working} onClick={() => void run('stopModel')}>Unload</button>}
        <button disabled={working} onClick={async () => { if (await save()) await run('startModel') }}>Save and test</button>
        <button className="primary" disabled={working} onClick={async () => { if (await save()) go(state.account ? 'folders' : 'connect') }}>{state.account ? 'Save and choose folders' : 'Save and connect a Drive'}</button>
      </Title>
      {model.state === 'error' && <div className="banner error" role="alert"><span>{model.detail}</span></div>}

      <Section title="Where it runs" about="Both work the same way. Only the first is guaranteed to keep files on this computer.">
        <div className="options" role="radiogroup" aria-label="Where the model runs">
          <label className="option">
            <input type="radio" name="backend" checked={form.backend === 'mlx'} disabled={!state.mlxAvailable} onChange={() => set({ backend: 'mlx' })} />
            <span><b>MLX on this Mac</b><small>{state.mlxAvailable ? 'Sets itself up and downloads the model.' : 'Needs an Apple Silicon Mac.'}</small></span>
          </label>
          <label className="option">
            <input type="radio" name="backend" checked={form.backend === 'server'} onChange={() => set({ backend: 'server' })} />
            <span><b>OpenAI-compatible endpoint</b><small>Ollama, LM Studio, vLLM or a hosted API. You are asked before anything leaves this computer.</small></span>
          </label>
        </div>
      </Section>

      {form.backend === 'mlx' ? (
        <Section title="MLX model" about="Downloaded from Hugging Face the first time it is used.">
          <div className="options" role="radiogroup" aria-label="MLX model">
            {MLX_MODELS.map((m) => (
              <label className="option" key={m.id}>
                <input type="radio" name="mlx" checked={form.mlxModel === m.id} onChange={() => set({ mlxModel: m.id })} />
                <span><b>{m.name}</b><small>{m.note}</small></span>
                <span className="size">{m.size}</span>
              </label>
            ))}
            <label className="option">
              <input type="radio" name="mlx" checked={custom} onChange={() => set({ mlxModel: '' })} />
              <span><b>Another model</b><small>Any MLX model on Hugging Face.</small></span>
            </label>
          </div>
          {custom && <label className="field">Model ID<input value={form.mlxModel} placeholder="mlx-community/Name" onChange={(e) => set({ mlxModel: e.target.value })} /></label>}
        </Section>
      ) : (
        <Section title="Endpoint" about="The address ends in /v1. Use https for anything that is not on this computer.">
          <label className="field">Base URL<input value={form.serverUrl} placeholder="http://127.0.0.1:11434/v1" onChange={(e) => set({ serverUrl: e.target.value })} /></label>
          <label className="field">Model name<input value={form.serverModel} onChange={(e) => set({ serverModel: e.target.value })} /></label>
          <label className="field">API key
            <input type="password" value={key} placeholder={state.hasApiKey ? 'Saved. Type to replace.' : 'Not needed for local servers'} onChange={(e) => setKey(e.target.value)} />
          </label>
          {state.hasApiKey && <div className="row"><button disabled={working} onClick={() => void run('setApiKey', '')}>Remove saved key</button></div>}
        </Section>
      )}

      <Section title="Naming style" about="Written in plain English. The model follows it when it renames a file.">
        <label className="field">Instructions<textarea rows={4} value={form.namingStyle} onChange={(e) => set({ namingStyle: e.target.value })} /></label>
      </Section>
    </>
  )
}
