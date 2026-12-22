import { app, BrowserWindow, dialog, ipcMain, safeStorage, shell } from 'electron'
import { existsSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import type { Vault } from '../core/session'
import { Session } from '../core/session'
import type { Progress } from '../core/types'

const here = import.meta.dirname

function vault(dir: string): Vault {
  const file = (key: string) => join(dir, `${key}.secret`)
  return {
    read: (key) => (existsSync(file(key)) ? safeStorage.decryptString(readFileSync(file(key))) : null),
    write(key, value) {
      if (!safeStorage.isEncryptionAvailable()) throw new Error('This computer has no keychain available to protect your Google sign-in')
      writeFileSync(file(key), safeStorage.encryptString(value), { mode: 0o600 })
    },
    delete: (key) => rmSync(file(key), { force: true }),
  }
}

function start() {
  const dir = app.getPath('userData')
  let window: BrowserWindow | null = null
  let pending = false
  let lastProgress: Progress | null = null

  const send = (channel: string, value?: unknown) => {
    if (window && !window.isDestroyed()) window.webContents.send(channel, value)
  }
  const session = new Session(dir, vault(dir), {
    progress: (p) => send('progress', (lastProgress = p)),
    // Model downloads report many lines a second, so group the refreshes.
    changed() {
      if (pending) return
      pending = true
      setTimeout(() => {
        pending = false
        send('changed')
      }, 150)
    },
  })

  /** Asks once per remote server before any file name or content can be sent to it. */
  async function withConsent<T>(work: () => T) {
    const host = session.remoteHostNeedingConsent()
    if (host) {
      const answer = await dialog.showMessageBox(window!, {
        type: 'warning',
        buttons: ['Cancel', 'Send my files to this server'],
        defaultId: 0,
        cancelId: 0,
        message: `${host} is not on this computer`,
        detail: 'File names, folder names and the start of each file\'s text will be sent to it. Its owner\'s privacy terms apply, and you may be charged.',
      })
      if (answer.response !== 1) return null
      session.allowHost(host)
    }
    return work()
  }

  const actions: Record<string, (...args: never[]) => unknown> = {
    state: () => ({ ...session.state(), progress: lastProgress }),
    connectDemo: () => session.connectDemo(),
    async chooseCredentials() {
      const picked = await dialog.showOpenDialog(window!, { properties: ['openFile'], filters: [{ name: 'OAuth client JSON', extensions: ['json'] }] })
      if (picked.canceled) return
      if (statSync(picked.filePaths[0]).size > 100_000) throw new Error('That file is too large to be an OAuth client file')
      session.importCredentials(readFileSync(picked.filePaths[0], 'utf8'))
    },
    connectGoogle: () => session.connectGoogle((url) => void shell.openExternal(url)),
    disconnect: () => session.disconnect(),
    scan: () => session.scan(),
    setLocked: (id: string, locked: boolean) => session.setLocked(id, locked),
    updateSettings: (change: object) => session.updateSettings(change),
    setApiKey: (key: string) => session.setApiKey(key),
    startModel: () => withConsent(() => session.startModel()),
    stopModel: () => session.stopModel(),
    suggestFolders: () => withConsent(() => session.suggestFolders()),
    setFolders: (paths: string[]) => session.setFolders(paths),
    plan: () => withConsent(() => session.plan()),
    clearPlan: () => session.clearPlan(),
    updateProposal: (id: string, change: object) => session.updateProposal(id, change),
    cancel: () => session.cancel(),
    async apply() {
      const count = session.state().proposals.filter((p) => p.selected && p.status === 'proposed').length
      const demo = session.state().account?.demo
      const answer = await dialog.showMessageBox(window!, {
        type: 'question',
        buttons: ['Cancel', 'Apply'],
        defaultId: 0,
        cancelId: 0,
        message: `Apply ${count} change${count === 1 ? '' : 's'} to ${demo ? 'the demo Drive' : 'your Google Drive'}?`,
        detail: 'Files are renamed and moved, never deleted. You can undo this from the app.',
      })
      return answer.response === 1 ? session.apply() : null
    },
    undo: () => session.undo(),
  }

  const devUrl = !app.isPackaged ? process.env.ELECTRON_RENDERER_URL : undefined
  const page = join(here, '../renderer/index.html')

  ipcMain.handle('call', async (event, name: string, args: unknown[]) => {
    const url = event.senderFrame?.url ?? ''
    const ours = devUrl ? url.startsWith(devUrl) : url === pathToFileURL(page).href
    if (!ours || !Object.hasOwn(actions, name)) throw new Error('Not allowed')
    return (actions[name] as (...a: unknown[]) => unknown)(...args)
  })

  const createWindow = () => {
    window = new BrowserWindow({
      width: 1100,
      height: 800,
      minWidth: 760,
      minHeight: 560,
      title: 'Drive Organiser',
      // On macOS the window controls sit inside the app's own sidebar.
      ...(process.platform === 'darwin' ? { titleBarStyle: 'hiddenInset' as const, trafficLightPosition: { x: 16, y: 18 } } : {}),
      webPreferences: { preload: join(here, '../preload/index.cjs'), contextIsolation: true, sandbox: true, nodeIntegration: false },
    })
    window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    window.webContents.on('will-navigate', (e) => e.preventDefault())
    if (devUrl) void window.loadURL(devUrl)
    else void window.loadFile(page)
  }

  createWindow()
  app.on('activate', () => BrowserWindow.getAllWindows().length === 0 && createWindow())
  app.on('second-instance', () => {
    if (window?.isMinimized()) window.restore()
    window?.focus()
  })
  app.on('will-quit', () => session.dispose())
}

// Two copies would overwrite each other's undo history.
if (!app.requestSingleInstanceLock()) app.quit()
else {
  app.on('window-all-closed', () => process.platform !== 'darwin' && app.quit())
  void app.whenReady().then(start)
}
