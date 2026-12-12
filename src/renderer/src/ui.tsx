import type { ReactNode } from 'react'
import type { State } from './api'

export type Step = 'connect' | 'model' | 'folders' | 'review'
/** Resolves to false if the action failed, so callers can stop instead of moving on. */
export type Run = (name: string, ...args: unknown[]) => Promise<boolean>

export interface Props {
  state: State
  run: Run
  working: boolean
  go: (step: Step) => void
}

export const plural = (n: number, word: string) => `${n.toLocaleString()} ${word}${n === 1 ? '' : 's'}`

export const modelName = (id: string) => id.split('/').at(-1)!.replace(/-(MLX-)?4bit$/i, '')

export function Title({ title, sub, children }: { title: string; sub: ReactNode; children?: ReactNode }) {
  return (
    <div className="title">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      <div className="actions">{children}</div>
    </div>
  )
}

/** A settings row: what it is on the left, its controls on the right. */
export function Section({ title, about, children }: { title: string; about: ReactNode; children: ReactNode }) {
  return (
    <section className="section">
      <div>
        <h2>{title}</h2>
        <p>{about}</p>
      </div>
      <div className="panel">{children}</div>
    </section>
  )
}

const PATHS = {
  drive: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  model: 'M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4',
  folders: 'M5 4v13h5M5 9h5M13 7h7v5h-7zM13 15h7v5h-7z',
  review: 'M4 7l2 2 4-4M4 17l2 2 4-4M13 7h7M13 17h7',
}

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

/** A folder with one file sliding into it. */
export function Mark() {
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
      <path d="M2 7.5A2.5 2.5 0 0 1 4.5 5h6l3 3h10A2.5 2.5 0 0 1 26 10.500V21a2.5 2.5 0 0 1-2.500 2.500h-19A2.500 2.500 0 0 1 2 21z" fill="var(--accent)" />
      <path d="M9 16h9m-3.500-3.500L18 16l-3.500 3.500" fill="none" stroke="var(--surface)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
