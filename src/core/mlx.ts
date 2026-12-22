import { execFile, spawn, type ChildProcess } from 'node:child_process'
import { existsSync } from 'node:fs'
import { createServer } from 'node:net'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { promisify } from 'node:util'

const run = promisify(execFile)
export const MLX_LM_VERSION = '0.32.2'
export const mlxSupported = () => process.platform === 'darwin' && process.arch === 'arm64'

/** Apps started from the Finder get a bare PATH, so look in the usual places by name. */
async function findPython(): Promise<string> {
  const dirs = ['/opt/homebrew/bin', '/usr/local/bin', join(homedir(), '.local/bin'), '/Library/Frameworks/Python.framework/Versions/Current/bin', '/usr/bin']
  for (const version of ['3.13', '3.12', '3.11', '3.10', '3.14']) {
    for (const dir of dirs) {
      const path = join(dir, `python${version}`)
      if (existsSync(path)) return path
    }
  }
  throw new Error('MLX needs Python 3.10 or newer. Install it with "brew install python@3.13", then try again.')
}

const freePort = () =>
  new Promise<number>((resolve) => {
    const server = createServer().listen(0, '127.0.0.1', () => {
      const { port } = server.address() as { port: number }
      server.close(() => resolve(port))
    })
  })

/** Runs mlx_lm.server from a private virtual environment kept in the app's data folder. */
export class MlxRuntime {
  private child: ChildProcess | null = null
  url = ''

  constructor(private dir: string, private log: (line: string) => void) {}

  private async install(): Promise<string> {
    const venv = join(this.dir, 'mlx-venv')
    const python = join(venv, 'bin', 'python')
    const installed = () => run(python, ['-c', 'import mlx_lm; print(mlx_lm.__version__)']).then((r) => r.stdout.trim()).catch(() => '')
    if ((await installed()) === MLX_LM_VERSION) return venv
    this.log('Setting up MLX (first run only)…')
    await run(await findPython(), ['-m', 'venv', '--clear', venv])
    await run(python, ['-m', 'pip', 'install', '--disable-pip-version-check', `mlx-lm==${MLX_LM_VERSION}`], { maxBuffer: 20e6, timeout: 15 * 60_000 })
    return venv
  }

  async start(model: string) {
    this.stop()
    if (!mlxSupported()) throw new Error('MLX only runs on Apple Silicon Macs. Use a local model server instead.')
    if (!/^[\w.-]+\/[\w.-]+$/.test(model)) throw new Error('Model must look like "mlx-community/Name"')
    const venv = await this.install()
    const port = await freePort()
    this.log(`Loading ${model}. The first time, this downloads the model.`)
    const child = spawn(join(venv, 'bin', 'mlx_lm.server'), [
      '--model', model,
      '--host', '127.0.0.1',
      '--port', String(port),
      // Keeps web pages open in your browser from calling the model.
      '--allowed-origins', 'http://drive-organiser.invalid',
      '--chat-template-args', '{"enable_thinking":false}',
    ])
    this.child = child
    let tail = ''
    let exited = false
    const onData = (chunk: Buffer) => {
      tail = (tail + chunk.toString()).slice(-2000)
      const line = chunk.toString().split(/[\r\n]/).filter(Boolean).at(-1)
      if (line) this.log(line.slice(0, 160))
    }
    child.stdout.on('data', onData)
    child.stderr.on('data', onData)
    child.on('error', (e) => { exited = true; tail += String(e) })
    child.on('exit', () => { exited = true })

    this.url = `http://127.0.0.1:${port}/v1`
    // A download can take a long time, so wait for as long as the process is alive.
    while (!exited && this.child === child) {
      const up = await fetch(`${this.url}/models`, { signal: AbortSignal.timeout(2000) }).then((r) => r.ok).catch(() => false)
      if (up) return this.url
      await new Promise((r) => setTimeout(r, 1000))
    }
    throw new Error(`The MLX server stopped. ${tail.trim().split('\n').slice(-3).join(' ')}`)
  }

  stop() {
    this.child?.kill()
    this.child = null
  }
}
