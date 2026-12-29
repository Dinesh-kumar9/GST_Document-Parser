import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api, messageOf, type Client, type Invoice, type Session, type Summary } from './api'
import { CreditPage } from './CreditPage'
import { ResultsPage } from './ResultsPage'
import { ReviewPage } from './ReviewPage'
import { Empty, Icon } from './ui'
import { UploadPage } from './UploadPage'
import { useBatch } from './useBatch'

const PAGES = ['upload', 'review', 'results', 'credit'] as const
type Page = (typeof PAGES)[number]
const TITLES: Record<Page, string> = { upload: 'Upload', review: 'Review', results: 'Results', credit: 'Tax credit' }

function readAddress(): { page: Page; id: number | null } {
  const [page, id] = window.location.hash.replace(/^#\//, '').split('/')
  return { page: PAGES.find((name) => name === page) ?? 'upload', id: Number(id) || null }
}

export function goTo(page: Page, id?: number | null) {
  window.location.hash = id ? `/${page}/${id}` : `/${page}`
}

export function App() {
  const [address, setAddress] = useState(readAddress)
  const [session, setSession] = useState<Session | null>(null)
  const [clients, setClients] = useState<Client[]>([])
  const [clientId, setClientId] = useState<number | null>(null)
  const [invoices, setInvoices] = useState<Summary[]>([])
  const [person, setPerson] = useState(() => localStorage.getItem('person') ?? '')
  const [drafts, setDrafts] = useState<Record<number, Invoice>>({}) // unsaved edits, kept while you move around
  const [addingClient, setAddingClient] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const update = () => setAddress(readAddress())
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])

  useEffect(() => {
    let current = true
    api.session()
      .then(async (found) => {
        const list = await api.clients()
        if (!current) return
        setSession(found)
        setClients(list)
        setClientId(list[0]?.id ?? null)
        if (found.demo) setPerson((name) => name || 'Demo reviewer')
      })
      .catch((problem) => current && setError(messageOf(problem)))
    return () => { current = false }
  }, [])

  const refresh = useCallback(async () => {
    if (clientId === null) return
    try {
      setInvoices(await api.invoices(clientId))
      setError('')
    } catch (problem) {
      setError(messageOf(problem))
    }
  }, [clientId])
  useEffect(() => { void refresh() }, [refresh])

  const batch = useBatch(refresh)
  const waiting = invoices.filter((item) => item.status === 'Needs review')

  function rename(name: string) {
    setPerson(name)
    localStorage.setItem('person', name)
  }

  function chooseClient(id: number) {
    setClientId(id)
    setInvoices([])
    batch.clear()
    goTo(address.page)
  }

  if (!session) {
    return <main className="alone">{error ? <p className="notice bad" role="alert">{error}</p> : <p>Loading…</p>}</main>
  }
  return (
    <div className="app">
      <aside className="side">
        <p className="brand"><img src="/icon.svg" alt="" width="30" height="30" /><span>GST Document <br />Checker</span></p>
        <nav aria-label="Pages">
          {PAGES.map((page) => (
            <a key={page} href={`#/${page}`} aria-current={address.page === page ? 'page' : undefined}>
              <Icon name={page} />
              {TITLES[page]}
              {page === 'review' && waiting.length > 0 && <span className="count">{waiting.length}</span>}
            </a>
          ))}
        </nav>
        <div className="who">
          <label>Client
            <select value={clientId ?? ''} disabled={!clients.length || batch.running}
              onChange={(event) => chooseClient(Number(event.target.value))}>
              {!clients.length && <option value="">None yet</option>}
              {clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
            </select>
          </label>
          <button type="button" className="link" onClick={() => setAddingClient(true)}><Icon name="plus" />Add client</button>
          <label>Your name
            <input value={person} maxLength={100} placeholder="Needed to decide" onChange={(event) => rename(event.target.value)} />
          </label>
        </div>
        <Advice className="advice" />
      </aside>
      <main className={address.page}>
        <p className="mode">
          <strong>{session.demo ? 'Demo' : 'Live AI'}</strong>
          {session.demo
            ? `Sample invoices only, and no live AI. ${session.demo_source} Your changes are deleted when the demo ends.`
            : 'Use made-up invoices only. Free AI services may use what you send them.'}
        </p>
        {error && <p className="notice bad" role="alert">{error}</p>}
        {clientId === null ? (
          <Empty title="Add your first client">
            <p>Invoices are checked against the client’s GSTINs, so the app needs those first.</p>
            <button type="button" className="main" onClick={() => setAddingClient(true)}>Add a client</button>
          </Empty>
        ) : address.page === 'upload' ? <UploadPage session={session} clientId={clientId} batch={batch} />
          : address.page === 'review' ? (
            <ReviewPage demo={session.demo} waiting={waiting} chosen={address.id} person={person}
              drafts={drafts} setDrafts={setDrafts} refresh={refresh} />
          ) : address.page === 'credit' ? <CreditPage key={clientId} session={session} clientId={clientId} count={invoices.length} />
          : <ResultsPage clientId={clientId} invoices={invoices} chosen={address.id} person={person} refresh={refresh} />}
        <Advice className="advice-small" />
      </main>
      {addingClient && (
        <AddClient onClose={() => setAddingClient(false)} onAdded={(client) => {
          setClients([...clients, client].sort((a, b) => a.name.localeCompare(b.name)))
          setAddingClient(false)
          if (!batch.running) chooseClient(client.id)
        }} />
      )}
    </div>
  )
}

function Advice({ className }: { className: string }) {
  return (
    <p className={className}>
      “Passed” is not tax advice. It does not show that a GSTIN is active, that the right rate or HSN code was used, or that
      tax credit can be claimed.{' '}
      <a href="https://services.gst.gov.in/services/searchtp" target="_blank" rel="noreferrer">Look up a GSTIN</a>
    </p>
  )
}

function AddClient({ onAdded, onClose }: { onAdded: (client: Client) => void; onClose: () => void }) {
  const [name, setName] = useState('')
  const [gstins, setGstins] = useState('')
  const [problem, setProblem] = useState('')
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal() }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    try {
      onAdded(await api.addClient(name, gstins.split('\n')))
    } catch (error) {
      setProblem(messageOf(error))
    }
  }
  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="add-client">
      <form onSubmit={submit}>
        <h2 id="add-client">Add a client</h2>
        <label>Client name<input required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} /></label>
        <label>GSTINs, one on each line
          <textarea required rows={3} className="code" value={gstins} onChange={(event) => setGstins(event.target.value)} />
        </label>
        {problem && <p className="notice bad" role="alert">{problem}</p>}
        <div className="row end">
          <button type="button" onClick={onClose}>Cancel</button>
          <button className="main">Save client</button>
        </div>
      </form>
    </dialog>
  )
}
