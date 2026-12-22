import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('organiser', {
  call: (name: string, ...args: unknown[]) => ipcRenderer.invoke('call', name, args),
  on(channel: 'changed' | 'progress', listener: (value: unknown) => void) {
    const wrapped = (_: unknown, value: unknown) => listener(value)
    ipcRenderer.on(channel, wrapped)
    return () => ipcRenderer.removeListener(channel, wrapped)
  },
})
