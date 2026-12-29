import { useEffect, useRef, useState } from 'react'
import { api, messageOf, pageUrl, type Check, type Detail, type Invoice, type Summary } from './api'
import { goTo } from './App'
import { CODES, emptyLine, GROUPS, isProblem, LINE_FIELDS, markedFields, withField, YES_NO } from './fields'

type Drafts = Record<number, Invoice>
type Props = {
  demo: boolean
  waiting: Summary[]
  chosen: number | null
  person: string
  drafts: Drafts
  setDrafts: (change: (old: Drafts) => Drafts) => void
  refresh: () => Promise<void>
}

export function ReviewPage({ demo, waiting, chosen, person, drafts, setDrafts, refresh }: Props) {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [message, setMessage] = useState('')
  const [problem, setProblem] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  const id = (waiting.find((item) => item.id === chosen) ?? waiting[0])?.id ?? null

  useEffect(() => {
    let current = true
    setProblem('')
    if (id !== null) {
      api.invoice(id).then((found) => current && setDetail(found), (error) => current && setProblem(messageOf(error)))
    }
    return () => { current = false }
  }, [id])

  async function decided(text: string) {
    const place = waiting.findIndex((item) => item.id === id)
    const next = waiting[place + 1] ?? waiting[place - 1]
    setMessage(text)
    setDrafts((old) => Object.fromEntries(Object.entries(old).filter(([key]) => Number(key) !== id)))
    goTo('review', next?.id)
    await refresh()
    heading.current?.focus()
  }

  return (
    <>
      <h2 ref={heading} tabIndex={-1}>Needs review ({waiting.length})</h2>
      <div role="status">{message && <p className="notice good">{message}</p>}</div>
      {problem && <p className="notice bad" role="alert">{problem}</p>}
      {id === null ? <p>Nothing needs review. <a href="#/results">See the results</a></p> : (
        <div className="review">
          <nav className="queue" aria-label="Invoices to review">
            {waiting.map((item) => (
              <a key={item.id} href={`#/review/${item.id}`} aria-current={item.id === id ? 'true' : undefined}>
                <strong>{item.filename}</strong>
                <span>{drafts[item.id] ? 'Has unsaved changes' : item.supplier_name ?? 'Could not be read'}</span>
              </a>
            ))}
          </nav>
          {detail?.id === id ? (
            <Editor key={id} detail={detail} setDetail={setDetail} demo={demo} person={person} draft={drafts[id]}
              setDraft={(invoice) => setDrafts((old) => ({ ...old, [id]: invoice }))} onDecided={decided} />
          ) : !problem && <p>Loading…</p>}
        </div>
      )}
    </>
  )
}

type EditorProps = {
  detail: Detail
  setDetail: (detail: Detail) => void
  demo: boolean
  person: string
  draft: Invoice | undefined
  setDraft: (invoice: Invoice) => void
  onDecided: (text: string) => Promise<void>
}

function Editor({ detail, setDetail, demo, person, draft, setDraft, onDecided }: EditorProps) {
  const [tried, setTried] = useState<Check[] | null>(null)
  const [busy, setBusy] = useState('')
  const [problem, setProblem] = useState('')
  const [note, setNote] = useState('')
  const invoice = draft ?? detail.invoice
  const marked = markedFields(tried ?? detail.checks)
  const left = tried?.filter(isProblem) ?? []

  function change(next: Invoice) {
    setDraft(next)
    setTried(null) // the last check was for other values
  }

  async function act(name: string, work: () => Promise<void>) {
    setBusy(name)
    setProblem('')
    setNote('')
    try {
      await work()
    } catch (error) {
      setProblem(messageOf(error))
    }
    setBusy('')
  }

  const decide = (name: string, send: () => Promise<{ status: string }>) => act(name, async () => {
    if (!person.trim()) throw new Error('Enter your name at the top first. It is saved in the audit record.')
    const { status } = await send()
    await onDecided(`${detail.filename}: ${status}`)
  })
  const secondLook = () => act('look', async () => {
    const found = await api.secondLook(detail.id)
    setDetail(found)
    if (!found.suggestions.length) setNote('The second look has nothing to suggest.')
  })

  const box = (name: string, label: string, value: string | null) => (
    <label key={name} className={marked.has(name) ? 'marked' : undefined}>
      <span>{label}{marked.has(name) && <b> · check this</b>}</span>
      <input className={CODES.has(name.split('.').pop()!) ? 'code' : undefined} value={value ?? ''}
        onChange={(event) => change(withField(invoice, name, event.target.value || null))} />
    </label>
  )

  return (
    <>
      <Pages detail={detail} />
      <section className="details" aria-label="Details">
        <ul className="problems" aria-label="Problems">{detail.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>

        <div className="look">
          <div className="row between">
            <h3>AI second look</h3>
            <button type="button" className="ai" disabled={demo || !detail.readable || !!busy} onClick={secondLook}>
              {busy === 'look' ? 'Looking…' : 'Get a second look'}
            </button>
          </div>
          <p>{demo ? 'This needs API keys, so it is off in demo mode.' : 'An AI agent looks closer. It can only suggest; you decide.'}</p>
          {detail.suggestions.map((item, index) => (
            <div key={index} className="suggestion">
              <p><strong>{item.label}: {item.value ?? 'not found'}</strong><br />{item.reason}</p>
              <button type="button" className="quiet" onClick={() => change(withField(invoice, item.field, item.value))}>Use this value</button>
            </div>
          ))}
          {note && <p role="status">{note}</p>}
        </div>

        <p className="hint">Change a value only to match what is printed on the invoice.</p>
        {GROUPS.map((group) => (
          <fieldset key={group.title}>
            <legend>{group.title}</legend>
            {group.fields.map(([name, label]) => box(name, label, invoice[name] as string | null))}
          </fieldset>
        ))}
        {invoice.lines.map((line, index) => (
          <fieldset key={index} className="line">
            <legend>Line {index + 1}</legend>
            {LINE_FIELDS.map(([name, label]) => box(`lines[${index}].${name}`, label, line[name] ?? null))}
            <button type="button" className="quiet" onClick={() => change({ ...invoice, lines: invoice.lines.filter((_, i) => i !== index) })}>
              Remove line {index + 1}
            </button>
          </fieldset>
        ))}
        <button type="button" className="quiet" onClick={() => change({ ...invoice, lines: [...invoice.lines, emptyLine()] })}>Add a line</button>
        <fieldset>
          <legend>About the invoice</legend>
          {YES_NO.map(([name, label]) => (
            <label key={name} className={marked.has(name) ? 'marked' : undefined}>
              <span>{label}</span>
              <select value={String(invoice[name])}
                onChange={({ target }) => change(withField(invoice, name, target.value === 'null' ? null : target.value === 'true'))}>
                <option value="true">Yes</option><option value="false">No</option><option value="null">Not clear</option>
              </select>
            </label>
          ))}
        </fieldset>

        <div className="decide">
          <div role="status">
            {tried && (left.length
              ? <ul className="problems">{left.map((check) => <li key={check.id}><strong>{check.name}:</strong> {check.message}</li>)}</ul>
              : <p className="notice good">Every check passes with these values. Approve to save them.</p>)}
          </div>
          {problem && <p className="notice bad" role="alert">{problem}</p>}
          <div className="row">
            <button type="button" className="main" disabled={!!busy}
              onClick={() => decide('approve', () => api.approve(detail.id, person, invoice))}>{draft ? 'Approve with changes' : 'Approve'}</button>
            <button type="button" disabled={!!busy}
              onClick={() => act('check', async () => setTried(await api.check(detail.id, invoice)))}>Check these values</button>
            <button type="button" className="danger" disabled={!!busy}
              onClick={() => decide('reject', () => api.reject(detail.id, person))}>Reject</button>
          </div>
        </div>
      </section>
    </>
  )
}

function Pages({ detail }: { detail: Detail }) {
  const [zoom, setZoom] = useState(100)
  return (
    <section className="paper" aria-label="Invoice">
      <div className="row">
        <button type="button" className="quiet" disabled={zoom <= 100} onClick={() => setZoom(zoom - 50)} aria-label="Zoom out">−</button>
        <span>{zoom}%</span>
        <button type="button" className="quiet" disabled={zoom >= 300} onClick={() => setZoom(zoom + 50)} aria-label="Zoom in">+</button>
      </div>
      <div className="sheets" tabIndex={0}>
        {Array.from({ length: detail.page_count }, (_, index) => (
          <img key={index} src={pageUrl(detail.id, index + 1)} alt={`Page ${index + 1} of ${detail.filename}`} style={{ width: `${zoom}%` }} />
        ))}
      </div>
    </section>
  )
}
