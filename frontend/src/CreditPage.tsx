import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api, exportUrl, messageOf, type Credit, type CreditMessage, type Match, type Session } from './api'
import { Empty, Icon, PageHead } from './ui'

const LOOK: Record<Match, string> = {
  Matches: 'good', 'Amounts differ': 'bad', 'Details differ': 'warn', 'Not in GSTR-2B': 'bad', 'Credit not available': 'bad',
  Duplicate: 'warn', 'No GSTR-2B yet': '', 'Check separately': '',
}

type Props = { session: Session; clientId: number; count: number }

/** Invoices against GSTR-2B: how much tax credit is at risk, why, and what to ask the supplier. */
export function CreditPage({ session, clientId, count }: Props) {
  const [credit, setCredit] = useState<Credit | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState<CreditMessage | null>(null)
  const picker = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let current = true
    api.credit(clientId).then((found) => current && setCredit(found), (error) => current && setProblem(messageOf(error)))
    return () => { current = false }
  }, [clientId, count])

  async function add(files: File[] | null) {
    setBusy(true)
    const problems: string[] = []
    try {
      if (!files) setCredit(await api.addSampleStatements(clientId))
      for (const file of files ?? []) {
        try {
          setCredit(await api.addStatement(clientId, file))
        } catch (error) {
          problems.push(`${file.name}: ${messageOf(error)}`)
        }
      }
    } catch (error) {
      problems.push(messageOf(error))
    }
    setProblem(problems.join(' '))
    setBusy(false)
    if (picker.current) picker.current.value = '' // so the same file can be chosen again
  }

  const adding = (
    <>
      <button type="button" disabled={busy} onClick={() => void add(null)}>Use the sample files</button>
      {!session.demo && (
        <>
          <input ref={picker} type="file" hidden multiple accept=".json" aria-label="GSTR-2B files"
            onChange={(event) => void add([...(event.target.files ?? [])])} />
          <button type="button" className="main" disabled={busy} onClick={() => picker.current?.click()}>
            <Icon name="upload" />Add GSTR-2B
          </button>
        </>
      )}
    </>
  )
  const head = (children: ReactNode) => (
    <PageHead title="Tax credit" note="Invoices compared with GSTR-2B, the monthly statement of what suppliers reported.">{children}</PageHead>
  )
  const bad = problem && <p className="notice bad" role="alert">{problem}</p>
  if (!credit) return <>{head(null)}{bad || <p>Loading…</p>}</>
  if (!credit.lines.length && !credit.statements.length) {
    return <>{head(null)}<Empty title="No invoices yet"><p>Add invoices first. Then compare them with GSTR-2B here.</p><a className="button main" href="#/upload">Upload invoices</a></Empty></>
  }
  return (
    <>
      {head(<>{adding}<a className="button" href={exportUrl(clientId)} download><Icon name="download" />Excel</a></>)}
      {bad}
      {!credit.statements.length ? (
        <Empty title="Add GSTR-2B to see the credit at risk">
          <p>{session.demo ? 'The demo has made-up GSTR-2B files that go with the sample invoices.'
            : 'Download it as JSON from the GST portal, one file for each GSTIN and month. It stays on this computer and is not sent to an AI.'}</p>
        </Empty>
      ) : (
        <dl className="figures">
          <div className="first"><dt>Credit at risk</dt><dd>{credit.at_risk}</dd>
            <dd className="soft">{credit.late ? `${credit.late} of it is past the date to claim` : 'Not confirmed by GSTR-2B'}</dd></div>
          <div><dt>Matches GSTR-2B</dt><dd>{credit.matched}</dd><dd className="soft">{credit.unknown === '₹0' ? 'The supplier reported the same tax' : `${credit.unknown} more needs a GSTR-2B file`}</dd></div>
          <div><dt>In GSTR-2B, no bill here</dt><dd>{credit.no_bill_tax}</dd><dd className="soft">Credit you may be missing</dd></div>
          <div><dt>Stopped before payment</dt><dd>{credit.stopped}</dd><dd className="soft">Duplicate bills and overcharged totals</dd></div>
        </dl>
      )}
      <section className="panel" aria-label="Invoices">
        <div className="bar"><h2>Invoices</h2><span className="soft">{credit.statements.length} GSTR-2B {credit.statements.length === 1 ? 'file' : 'files'} added</span></div>
        <div className="table">
          <table className="credit">
            <thead><tr><th>Invoice</th><th>Result</th><th className="number">GST on bill</th><th className="number">In GSTR-2B</th><th className="number">At risk</th><th>What was found</th></tr></thead>
            <tbody>
              {credit.lines.map((line) => (
                <tr key={line.id}>
                  <td><a href={line.status === 'Needs review' ? `#/review/${line.id}` : `#/results/${line.id}`}>{line.filename}</a>
                    <small>{line.supplier_name}</small></td>
                  <td><span className={`tag ${LOOK[line.match]}`}>{line.match}</span></td>
                  <td className="number">{line.tax ?? '–'}</td>
                  <td className="number">{line.reported ?? '–'}</td>
                  <td className="number">{line.at_risk ? <b>{line.at_risk}</b> : '–'}</td>
                  <td className="why">{line.message}
                    {line.claim_by && <small className={line.late ? 'error' : undefined}>Claim by {line.claim_by}{line.late && ' (passed)'}</small>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {credit.messages.length > 0 && (
        <section className="panel" aria-label="Ask suppliers">
          <div className="bar"><h2>Ask suppliers to fix it</h2><span className="soft">Drafts only. You check and send them.</span></div>
          <ul className="asks">
            {credit.messages.map((item) => (
              <li key={item.supplier}>
                <strong>{item.supplier}</strong>
                <span className="soft">{item.at_risk ? `${item.at_risk} at risk` : 'No credit at risk'}</span>
                <button type="button" className="small" onClick={() => setDraft(item)}>Open draft</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {credit.no_bill.length > 0 && (
        <section className="panel" aria-label="In GSTR-2B, no bill here">
          <div className="bar"><h2>In GSTR-2B, no bill here</h2><span className="soft">Find the bill, or check that the purchase is yours.</span></div>
          <div className="table">
            <table>
              <thead><tr><th>Supplier</th><th>GSTIN</th><th>Invoice number</th><th>Date</th><th className="number">GST</th></tr></thead>
              <tbody>
                {credit.no_bill.map((entry) => (
                  <tr key={`${entry.supplier_gstin} ${entry.number} ${entry.date}`}>
                    <td>{entry.supplier_name}</td><td className="code">{entry.supplier_gstin}</td><td className="code">{entry.number}</td>
                    <td>{entry.date}</td><td className="number">{entry.tax}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <p className="soft">“Matches” is not a promise that credit can be claimed. Other GST conditions apply, so ask an accountant. Cess and credit notes are not compared.</p>
      {draft && <Draft item={draft} onClose={() => setDraft(null)} />}
    </>
  )
}

function Draft({ item, onClose }: { item: CreditMessage; onClose: () => void }) {
  const [text, setText] = useState(item.text)
  const [copied, setCopied] = useState('')
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal() }, [])

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied('Copied')
    } catch {
      setCopied('Select the text and copy it')
    }
  }
  return (
    <dialog ref={dialog} className="draft" onClose={onClose} aria-labelledby="draft">
      <form method="dialog">
        <h2 id="draft">Message to {item.supplier}</h2>
        {item.unreviewed > 0 && (
          <p className="notice warn">{item.unreviewed === 1 ? 'One invoice here still needs' : `${item.unreviewed} invoices here still need`} review. Check the values first, in case the AI misread one.</p>
        )}
        <label>Message<textarea rows={16} value={text} onChange={(event) => { setText(event.target.value); setCopied('') }} /></label>
        <div className="row end">
          <span role="status" className="soft">{copied}</span>
          <button>Close</button>
          <button type="button" className="main" onClick={() => void copy()}>Copy</button>
        </div>
      </form>
    </dialog>
  )
}
