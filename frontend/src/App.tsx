import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, messageOf, type Client, type Invoice, type Session, type Summary } from './api'
import { ResultsPage } from './ResultsPage'
import { ReviewPage } from './ReviewPage'
import { UploadPage } from './UploadPage'
import { useBatch } from './useBatch'

const PAGES = ['upload', 'review', 'results'] as const
type Page = (typeof PAGES)[number]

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
        setAddingClient(!list.length)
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
    return <main className="page">{error ? <p className="notice bad" role="alert">{error}</p> : <p>Loading…</p>}</main>
  }
  return (
    <>
      <header className="top">
        <h1><img src="/icon.svg" alt="" width="26" height="26" />GST Document Checker</h1>
        <nav aria-label="Pages">
          {PAGES.map((page) => (
            <a key={page} href={`#/${page}`} aria-current={address.page === page ? 'page' : undefined}>
              {page[0]!.toUpperCase() + page.slice(1)}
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
          <button type="button" className="quiet" aria-expanded={addingClient}
            onClick={() => setAddingClient(!addingClient)}>{addingClient ? 'Close' : 'Add client'}</button>
          <label>Your name
            <input value={person} maxLength={100} placeholder="Needed to decide" onChange={(event) => rename(event.target.value)} />
          </label>
        </div>
      </header>
      <p className={session.demo ? 'banner' : 'banner live'}>
        {session.demo
          ? `Demo mode: sample invoices only, and no live AI. ${session.demo_source} Your changes are deleted when the demo ends.`
          : 'Use made-up invoices only. Free AI services may use what you send them.'}
      </p>
      <main className="page">
        {error && <p className="notice bad" role="alert">{error}</p>}
        {addingClient && (
          <AddClient onAdded={(client) => {
            setClients([...clients, client].sort((a, b) => a.name.localeCompare(b.name)))
            setAddingClient(false)
            if (!batch.running) chooseClient(client.id)
          }} />
        )}
        {clientId === null ? <p>Add a client to begin.</p>
          : address.page === 'upload' ? <UploadPage session={session} clientId={clientId} batch={batch} />
          : address.page === 'review' ? (
            <ReviewPage demo={session.demo} waiting={waiting} chosen={address.id} person={person}
              drafts={drafts} setDrafts={setDrafts} refresh={refresh} />
          ) : <ResultsPage clientId={clientId} invoices={invoices} chosen={address.id} person={person} refresh={refresh} />}
      </main>
      <footer>
        “Passed” is not tax advice. This app cannot tell whether a GSTIN is active, whether the right rate or HSN code was
        used, or whether tax credit can be claimed.{' '}
        <a href="https://services.gst.gov.in/services/searchtp" target="_blank" rel="noreferrer">Look up a GSTIN on the GST portal</a>
      </footer>
    </>
  )
}

function AddClient({ onAdded }: { onAdded: (client: Client) => void }) {
  const [name, setName] = useState('')
  const [gstins, setGstins] = useState('')
  const [problem, setProblem] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    try {
      onAdded(await api.addClient(name, gstins.split('\n')))
    } catch (error) {
      setProblem(messageOf(error))
    }
  }
  return (
    <form className="card add-client" onSubmit={submit}>
      <h2>Add a client</h2>
      <label>Client name<input required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} /></label>
      <label>GSTINs, one on each line
        <textarea required rows={3} className="code" value={gstins} onChange={(event) => setGstins(event.target.value)} />
      </label>
      {problem && <p className="notice bad" role="alert">{problem}</p>}
      <button className="main">Save client</button>
    </form>
  )
}
