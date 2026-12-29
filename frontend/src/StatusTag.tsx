import type { Status } from './api'

const LOOK: Record<Status, [string, string]> = {
  Passed: ['✓', 'good'], 'Needs review': ['!', 'warn'], Approved: ['✓', 'decided'],
  'Corrected and approved': ['✎', 'decided'], Rejected: ['✕', 'bad'],
}

export function StatusTag({ status }: { status: Status }) {
  const [icon, look] = LOOK[status]
  return <span className={`tag ${look}`}><span aria-hidden="true">{icon}</span> {status}</span>
}
