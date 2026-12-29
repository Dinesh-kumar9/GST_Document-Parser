import { useEffect, useState } from 'react'
import { api, messageOf, pageUrl, type Check, type Detail, type Invoice, type Summary } from './api'
import { goTo } from './App'
import { CODES, emptyLine, GROUPS, isProblem, LINE_FIELDS, markedFields, withField, YES_NO } from './fields'
import { CheckStrip, describe, Empty, Icon, PageHead } from './ui'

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
  const place = Math.max(0, waiting.findIndex((item) => item.id === chosen))
  const id = waiting[place]?.id ?? null

  useEffect(() => {
    let current = true
    setProblem('')
    if (id !== null) {
      api.invoice(id).then((found) => current && setDetail(found), (error) => current && setProblem(messageOf(error)))
    }
    return () => { current = false }
  }, [id])

  async function decided(text: string) {
    const next = waiting[place + 1] ?? waiting[place - 1]
    setMessage(text)
    setDrafts((old) => Object.fromEntries(Object.entries(old).filter(([key]) => Number(key) !== id)))
    goTo('review', next?.id)
    await refresh()
    document.querySelector('h1')?.focus()
  }

  return (
    <>
      <PageHead title={`Needs review (${waiting.length})`}>
        {waiting.length > 1 && id !== null && (
          <>
            <span className="soft">{place + 1} of {waiting.length}</span>
            <button type="button" className="square" aria-label="Previous invoice" disabled={place === 0}
              onClick={() => goTo('review', waiting[place - 1]?.id)}><Icon name="back" /></button>
            <button type="button" className="square" aria-label="Next invoice" disabled={place === waiting.length - 1}
              onClick={() => goTo('review', waiting[place + 1]?.id)}><Icon name="next" /></button>
          </>
        )}
      </PageHead>
      <div role="status">{message && <p className="notice good">{message}</p>}</div>
      {problem && <p className="notice bad" role="alert">{problem}</p>}
      {id === null ? (
        <Empty title="All clear"><p>Nothing needs review.</p><a className="button" href="#/results">See the results</a></Empty>
      ) : (
        <div className="desk">
          <nav className="queue" aria-label="Invoices to review">
            {waiting.map((item) => (
              <a key={item.id} href={`#/review/${item.id}`} aria-current={item.id === id ? 'true' : undefined}>
                <strong>{item.filename}</strong>
                <span>{drafts[item.id] ? 'Has unsaved changes' : item.supplier_name ?? 'Could not be read'}</span>
                <CheckStrip outcomes={item.outcomes} />
              </a>
            ))}
          </nav>
          {detail?.id === id ? (
            <Editor key={id} detail={detail} setDetail={setDetail} demo={demo} person={person} draft={drafts[id]}
              setDraft={(invoice) => setDrafts((old) => ({ ...old, [id]: invoice }))} onDecided={decided} />
          ) : !problem && <p className="soft">Loading…</p>}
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
      <input id={fieldId(name)} className={CODES.has(name.split('.').pop()!) ? 'code' : undefined} value={value ?? ''}
        onChange={(event) => change(withField(invoice, name, event.target.value || null))} />
    </label>
  )

  const checks = tried ?? detail.checks
  const unusual = invoice.reverse_charge === true || invoice.handwritten !== false
    || invoice.export_or_sez !== false || invoice.single_invoice !== true

  return (
    <>
      <Pages detail={detail} />
      <section className="details" aria-label="Details">
        <div className="scroll">
          <div className="summary">
            <CheckStrip outcomes={checks.map((check) => check.outcome)} />
            <span className="soft">{describe(checks.map((check) => check.outcome))}</span>
          </div>
          <ul className="problems" aria-label="Problems">
            {detail.reasons.map((reason) => {
              const field = detail.checks.find((check) => check.message === reason)?.fields[0]
              return (
                <li key={reason}>{reason}
                  {field && <button type="button" className="link" onClick={() => show(field)}>Go to field</button>}
                </li>
              )
            })}
          </ul>

          <div className="look">
            <div className="bar">
              <h2>AI second look</h2>
              <button type="button" className="small" disabled={demo || !detail.readable || !!busy} onClick={secondLook}>
                {busy === 'look' ? 'Looking…' : 'Get a second look'}
              </button>
            </div>
            <p className="soft">{demo ? 'This needs API keys, so it is off in demo mode.' : 'An AI agent looks closer. It can only suggest; you decide.'}</p>
            {detail.suggestions.map((item, index) => (
              <div key={index} className="suggestion">
                <p><strong>{item.label}: {item.value ?? 'not found'}</strong><br />{item.reason}</p>
                <button type="button" className="small" onClick={() => change(withField(invoice, item.field, item.value))}>Use this value</button>
              </div>
            ))}
            {note && <p role="status">{note}</p>}
          </div>

          <p className="soft">Change a value only to match what is printed on the invoice.</p>
          {GROUPS.map((group) => (
            <fieldset key={group.title}>
              <legend>{group.title}</legend>
              {group.fields.map(([name, label]) => box(name, label, invoice[name] as string | null))}
            </fieldset>
          ))}
          {invoice.lines.map((line, index) => (
            <details key={index} open={[...marked].some((name) => name.startsWith(`lines[${index}]`))}>
              <summary><strong>Line {index + 1}</strong> <span>{line.description ?? 'No description'}</span> <b>{line.taxable_value}</b></summary>
              <fieldset>
                {LINE_FIELDS.map(([name, label]) => box(`lines[${index}].${name}`, label, line[name] ?? null))}
                <button type="button" className="link" onClick={() => change({ ...invoice, lines: invoice.lines.filter((_, i) => i !== index) })}>
                  Remove line {index + 1}
                </button>
              </fieldset>
            </details>
          ))}
          <button type="button" className="link" onClick={() => change({ ...invoice, lines: [...invoice.lines, emptyLine()] })}><Icon name="plus" />Add a line</button>
          <details open={unusual}>
            <summary><strong>Other details</strong> <span>Reverse charge, handwriting, export</span></summary>
            <fieldset>
              {YES_NO.map(([name, label]) => (
                <label key={name}>
                  <span>{label}</span>
                  <select value={String(invoice[name])}
                    onChange={({ target }) => change(withField(invoice, name, target.value === 'null' ? null : target.value === 'true'))}>
                    <option value="true">Yes</option><option value="false">No</option><option value="null">Not clear</option>
                  </select>
                </label>
              ))}
            </fieldset>
          </details>
        </div>

        <div className="decide">
          <div role="status">
            {tried && (left.length
              ? <ul className="problems">{left.map((check) => <li key={check.id}><span><strong>{check.name}:</strong> {check.message}</span></li>)}</ul>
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

const fieldId = (name: string) => `field-${name}`

/** Move to a field, opening its section first. */
function show(name: string) {
  const input = document.getElementById(fieldId(name))
  const section = input?.closest('details')
  if (section) section.open = true
  input?.focus()
}

function Pages({ detail }: { detail: Detail }) {
  const [zoom, setZoom] = useState(100)
  return (
    <section className="paper" aria-label="Invoice">
      <div className="bar">
        <strong>{detail.filename}</strong>
        <div className="row">
          <button type="button" className="square" disabled={zoom <= 100} onClick={() => setZoom(zoom - 50)} aria-label="Zoom out"><Icon name="minus" /></button>
          <span className="zoom">{zoom}%</span>
          <button type="button" className="square" disabled={zoom >= 300} onClick={() => setZoom(zoom + 50)} aria-label="Zoom in"><Icon name="plus" /></button>
        </div>
      </div>
      <div className="sheets" tabIndex={0}>
        {Array.from({ length: detail.page_count }, (_, index) => (
          <img key={index} src={pageUrl(detail.id, index + 1)} alt={`Page ${index + 1} of ${detail.filename}`} style={{ width: `${zoom}%` }} />
        ))}
      </div>
    </section>
  )
}
