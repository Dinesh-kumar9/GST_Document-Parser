import { useEffect, useRef, useState, type DragEvent } from 'react'
import { api, messageOf, type Session } from './api'
import { CheckStrip, Icon, PageHead, StatusTag } from './ui'
import type { Batch } from './useBatch'

export function UploadPage({ session, clientId, batch }: { session: Session; clientId: number; batch: Batch }) {
  const done = batch.items.filter((item) => item.state === 'done' || item.state === 'skipped').length
  return (
    <>
      <PageHead title="Upload invoices" note="Two AI models read each invoice separately. Then 13 GST checks look for errors." />
      {session.demo
        ? <Samples batch={batch} onRead={(names) => void batch.run(clientId, names.map((name) => ({ name })))} />
        : <Files session={session} batch={batch}
            onRead={(files) => void batch.run(clientId, files.map((file) => ({ name: file.name, file })))} />}
      {batch.items.length > 0 && (
        <section className="panel" aria-label="Progress">
          <div className="bar">
            <p role="status"><strong>{batch.running ? `Reading ${done + 1} of ${batch.items.length}` : `Finished ${done} of ${batch.items.length}`}</strong></p>
            {batch.running && (
              <button type="button" className="small" disabled={batch.stopping} onClick={batch.stop}>
                {batch.stopping ? 'Stopping after this one' : 'Stop after this one'}
              </button>
            )}
          </div>
          <progress max={batch.items.length} value={done} aria-label="Invoices finished" />
          <ul className="batch">
            {batch.items.map((item, index) => (
              <li key={index} className={item.state}>
                <strong>{item.name}</strong>
                <span className="text">{item.text}</span>
                {item.outcomes && <CheckStrip outcomes={item.outcomes} />}
                <span className="end">{item.status && <StatusTag status={item.status} />}</span>
                <span className="end">{item.id && item.status === 'Needs review' && <a href={`#/review/${item.id}`}>Review</a>}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

function Samples({ batch, onRead }: { batch: Batch; onRead: (names: string[]) => void }) {
  const [names, setNames] = useState<string[]>([])
  const [chosen, setChosen] = useState(new Set<string>())
  const [problem, setProblem] = useState('')
  useEffect(() => {
    api.samples().then((list) => { setNames(list); setChosen(new Set(list)) }, (error) => setProblem(messageOf(error)))
  }, [])

  function toggle(name: string) {
    const next = new Set(chosen)
    if (!next.delete(name)) next.add(name)
    setChosen(next)
  }
  const all = chosen.size === names.length
  return (
    <section className="panel" aria-label="Sample invoices">
      <div className="bar">
        <h2>Sample invoices</h2>
        <button type="button" className="link" onClick={() => setChosen(new Set(all ? [] : names))}>{all ? 'Clear all' : 'Choose all'}</button>
      </div>
      {problem && <p className="notice bad" role="alert">{problem}</p>}
      <div className="samples">
        {names.map((name) => (
          <label key={name} className="tick"><input type="checkbox" checked={chosen.has(name)} onChange={() => toggle(name)} />{name}</label>
        ))}
      </div>
      <div className="bar foot">
        <span className="soft">{chosen.size} of {names.length} chosen</span>
        <button type="button" className="main" disabled={!chosen.size || batch.running}
          onClick={() => onRead(names.filter((name) => chosen.has(name)))}>Read and check</button>
      </div>
    </section>
  )
}

function Files({ session, batch, onRead }: { session: Session; batch: Batch; onRead: (files: File[]) => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [madeUp, setMadeUp] = useState(false)
  const [over, setOver] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const tooMany = files.length > session.max_files

  function add(list: FileList | null) {
    if (list) setFiles((old) => [...old, ...list])
    if (picker.current) picker.current.value = '' // so the same file can be chosen again
  }
  function drop(event: DragEvent) {
    event.preventDefault()
    setOver(false)
    add(event.dataTransfer.files)
  }
  return (
    <section className="panel" aria-label="Files">
      <label className={over ? 'drop over' : 'drop'} onDragOver={(event) => { event.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)} onDrop={drop}>
        <Icon name="upload" />
        <strong>Drop invoices here, or choose files</strong>
        <span>PDF, JPG or PNG, up to {session.max_file_bytes / 1024 / 1024} MB each and {session.max_files} at a time</span>
        <input ref={picker} type="file" multiple accept=".pdf,.jpg,.jpeg,.png" onChange={(event) => add(event.target.files)} />
      </label>
      {files.length > 0 && (
        <ul className="files">
          {files.map((file, index) => (
            <li key={index}><span>{file.name}</span>
              <button type="button" className="link" aria-label={`Remove ${file.name}`}
                onClick={() => setFiles(files.filter((_, i) => i !== index))}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      {tooMany && <p className="notice bad" role="alert">Choose at most {session.max_files} files.</p>}
      <div className="bar foot">
        <label className="tick">
          <input type="checkbox" checked={madeUp} onChange={(event) => setMadeUp(event.target.checked)} />
          These are made-up invoices. They hold no real customer’s details.
        </label>
        <button type="button" className="main" disabled={!files.length || !madeUp || tooMany || batch.running}
          onClick={() => { onRead(files); setFiles([]) }}>Read and check</button>
      </div>
    </section>
  )
}
