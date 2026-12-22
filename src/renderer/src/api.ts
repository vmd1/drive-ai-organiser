import type { AppState, Progress } from '../../core/types'

declare global {
  interface Window {
    organiser: {
      call(name: string, ...args: unknown[]): Promise<unknown>
      on(channel: 'changed' | 'progress', listener: (value: unknown) => void): () => void
    }
  }
}

export type State = AppState & { progress: Progress | null }

export const call = <T = unknown>(name: string, ...args: unknown[]) => window.organiser.call(name, ...args) as Promise<T>
