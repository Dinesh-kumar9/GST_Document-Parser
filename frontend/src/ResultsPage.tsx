import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { api, exportUrl, messageOf, type Detail, type Outcome, type Status, type Summary } from './api'
import { goTo } from './App'
import { StatusTag } from './StatusTag'

const STATUSES: Status[] = ['Passed', 'Needs review', 'Approved', 'Corrected and approved', 'Rejected']
const OUTCOMES: Record<Outcome, [string, string]> = {
  pass: ['✓ Pass', 'good'], fail: ['✕ Fail', 'bad'], 'cannot check': ['? Cannot check', 'warn'], 'not applicable': ['– Not applicable', ''],
}

type Props = { clientId: number; invoices: Summary[]; chosen: number | null; person: string; refresh: () => Promise<void> }

export function ResultsPage({ clientId, invoices, chosen, person, refresh }: Props) {
  const [only, setOnly] = useState<Status | null>(null)
  if (!invoices.length) {
    return <><h2>Results</h2><p>No invoices yet. <a href="#/upload">Upload some</a></p></>
  }
  const shown = invoices.filter((item) => !only || item.status === only)
  const selected = invoices.find((item) => item.id === chosen)
  return (
    <>
      <div className="row between">
        <h2>Results</h2>
        <a className="button main" href={exportUrl(clientId)} download>Download Excel file</a>
      </div>
      <div className="counts" role="group" aria-label="Show only one status">
        {STATUSES.map((status) => (
          <button key={status} type="button" aria-pressed={only === status} onClick={() => setOnly(only === status ? null : status)}>
            <strong>{invoices.filter((item) => item.status === status).length}</strong>{status}
          </button>
        ))}
      </div>
      <div className={selected ? 'results open' : 'results'}>
        <div className="scroll">
          <table>
            <thead><tr><th>File</th><th>Status</th><th>Supplier</th><th>Invoice number</th><th>Date</th><th className="number">Total</th></tr></thead>
            <tbody>
              {shown.map((item) => (
                <tr key={item.id} className={item.id === chosen ? 'chosen' : undefined}>
                  <td><a href={`#/results/${item.id}`}>{item.filename}</a></td>
                  <td><StatusTag status={item.status} /></td>
                  <td>{item.supplier_name}</td>
                  <td className="code">{item.invoice_number}</td>
                  <td>{item.invoice_date}</td>
                  <td className="number">{item.invoice_total}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!shown.length && <p>No invoices have this status.</p>}
        </div>
        {selected && <InvoiceDetail key={selected.id} item={selected} person={person} refresh={refresh} />}
      </div>
    </>
  )
}

const TABS = ['Checks', 'Audit record', 'AI calls'] as const

function InvoiceDetail({ item, person, refresh }: { item: Summary; person: string; refresh: () => Promise<void> }) {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [tab, setTab] = useState<(typeof TABS)[number]>('Checks')
  const [problem, setProblem] = useState('')
  const load = useCallback(() => api.invoice(item.id).then(setDetail, (error) => setProblem(messageOf(error))), [item.id])
  useEffect(() => { void load() }, [load, item.status])

  async function reopen() {
    if (!person.trim()) return setProblem('Enter your name at the top first. It is saved in the audit record.')
    try {
      await api.reopen(item.id, person)
      await refresh()
      goTo('review', item.id)
    } catch (error) {
      setProblem(messageOf(error))
    }
  }
  return (
    <aside className="card" aria-label={`Details of ${item.filename}`}>
      <div className="row between"><h3>{item.filename}</h3><a href="#/results">Close</a></div>
      <div className="row between">
        <StatusTag status={item.status} />
        {item.status === 'Needs review'
          ? <a href={`#/review/${item.id}`}>Review</a>
          : <button type="button" className="quiet" onClick={reopen}>Send back to review</button>}
      </div>
      {problem && <p className="notice bad" role="alert">{problem}</p>}
      {item.reasons.length > 0 && <><h4>Reasons when checked</h4><ul>{item.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></>}
      <div className="tabs" role="group" aria-label="What to show">
        {TABS.map((name) => <button key={name} type="button" aria-pressed={tab === name} onClick={() => setTab(name)}>{name}</button>)}
      </div>
      {!detail ? !problem && <p>Loading…</p> : tab === 'Checks' ? (
        <List empty="The AI could not read this invoice, so no checks were run.">
          {detail.checks.map((check) => (
            <li key={check.id}>
              <div className="row between"><strong>{check.name}</strong><span className={`tag ${OUTCOMES[check.outcome][1]}`}>{OUTCOMES[check.outcome][0]}</span></div>
              {check.message}
            </li>
          ))}
        </List>
      ) : tab === 'Audit record' ? (
        <List empty="Nothing yet.">
          {detail.audit.map((entry, index) => (
            <li key={index}>
              <strong>{entry.person}: {entry.action}</strong>
              {entry.field && <div>{entry.field}: <del>{entry.old_value ?? 'empty'}</del> → <ins>{entry.new_value ?? 'empty'}</ins></div>}
              <small>{new Date(entry.created_at).toLocaleString()}{entry.model && ` · ${entry.model}`}</small>
            </li>
          ))}
        </List>
      ) : (
        <List empty="No AI calls.">
          {detail.ai_calls.map((ai, index) => (
            <li key={index}>
              <strong>{ai.model}</strong> · {ai.purpose === 'agent' ? 'second look' : ai.purpose}
              <div>{ai.seconds} s · {ai.input_tokens} tokens in, {ai.output_tokens} out
                {ai.cost_rupees !== null && ` · ₹${ai.cost_rupees} on a paid plan`}</div>
              {ai.error && <div className="error">{ai.error}</div>}
            </li>
          ))}
        </List>
      )}
    </aside>
  )
}

function List({ children, empty }: { children: ReactNode[]; empty: string }) {
  return children.length ? <ul className="entries">{children}</ul> : <p>{empty}</p>
}
