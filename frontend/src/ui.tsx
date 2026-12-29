// Small pieces that every page uses.

import type { ReactNode } from 'react'
import type { Outcome, Status } from './api'

const ICONS = {
  upload: 'M12 16V4m0 0L7 9m5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3',
  review: 'M9 4h6v3H9zM9 5H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1h-3M9 14l2 2 4-4',
  results: 'M4 5h16v14H4zM4 10h16M10 10v9',
  credit: 'M7 5h10M7 9h10M7 5h3a4 4 0 0 1 0 8H7l7 6',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  download: 'M12 4v12m0 0 5-5m-5 5-5-5M4 20h16',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
  back: 'M15 5l-7 7 7 7',
  next: 'M9 5l7 7-7 7',
  close: 'M6 6l12 12M18 6 6 18',
}

export function Icon({ name }: { name: keyof typeof ICONS }) {
  return <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[name]} /></svg>
}

const LOOK: Record<Status, string> = {
  Passed: 'good', 'Needs review': 'warn', Approved: 'decided', 'Corrected and approved': 'decided', Rejected: 'bad',
}

export function StatusTag({ status }: { status: Status }) {
  return <span className={`tag ${LOOK[status]}`}>{status}</span>
}

const WORDS: [Outcome, string][] = [
  ['pass', 'passed'], ['fail', 'failed'], ['cannot check', 'could not be checked'], ['not applicable', 'not applicable'],
]

export function describe(outcomes: Outcome[]): string {
  if (!outcomes.length) return 'Not checked'
  return WORDS.map(([outcome, word]) => [outcomes.filter((item) => item === outcome).length, word] as const)
    .filter(([count]) => count).map(([count, word]) => `${count} ${word}`).join(', ')
}

/** The 13 checks as 13 marks, always in the same order, so the same problem is always in the same place. */
export function CheckStrip({ outcomes }: { outcomes: Outcome[] }) {
  if (!outcomes.length) return <span className="soft">Not checked</span>
  const words = `Checks: ${describe(outcomes)}`
  return (
    <span className="strip" role="img" aria-label={words} title={words}>
      {outcomes.map((outcome, index) => <i key={index} className={outcome.replace(' ', '-')} />)}
    </span>
  )
}

export function PageHead({ title, note, children }: { title: string; note?: string; children?: ReactNode }) {
  return (
    <header className="head">
      <div><h1 tabIndex={-1}>{title}</h1>{note && <p>{note}</p>}</div>
      <div className="row">{children}</div>
    </header>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return <div className="empty"><h2>{title}</h2>{children}</div>
}
