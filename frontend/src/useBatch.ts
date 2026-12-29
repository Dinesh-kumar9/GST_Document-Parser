import { useRef, useState } from 'react'
import { api, ApiError, messageOf, type Outcome, type Status } from './api'

export type BatchFile = { name: string; file?: File } // no file means a sample
export type Item = { name: string; state: 'waiting' | 'reading' | 'done' | 'skipped'; status?: Status; id?: number; outcomes?: Outcome[]; text: string }

/** Reads files one at a time, so a free limit can stop the rest. It keeps going if you change page. */
export function useBatch(refresh: () => Promise<void>) {
  const [items, setItems] = useState<Item[]>([])
  const [running, setRunning] = useState(false)
  const [stopping, setStopping] = useState(false)
  const stop = useRef(false)

  async function run(clientId: number, files: BatchFile[]) {
    const update = (index: number, change: Partial<Item>) =>
      setItems((old) => old.map((item, i) => (i === index ? { ...item, ...change } : item)))
    stop.current = false
    setStopping(false)
    setRunning(true)
    setItems(files.map(({ name }) => ({ name, state: 'waiting', text: 'Waiting' })))
    let reason = ''
    for (const [index, { name, file }] of files.entries()) {
      if (stop.current || reason) {
        update(index, { state: 'skipped', text: reason ? 'Not added, because reading stopped.' : 'Not added. You stopped.' })
        continue
      }
      update(index, { state: 'reading', text: 'Two AI models are reading it…' })
      try {
        const added = await (file ? api.upload(clientId, file) : api.addSample(clientId, name))
        update(index, {
          state: 'done', status: added.status, id: added.id, outcomes: added.outcomes, text: added.reasons.join(' ') || 'No problems were found.',
        })
        await refresh()
      } catch (error) {
        update(index, { state: 'skipped', text: `Not added. ${messageOf(error)}` })
        // These would stop every other file too: no connection, session over, free limit, or a bad API key.
        if (!(error instanceof ApiError) || [0, 410, 429, 503].includes(error.code)) reason = messageOf(error)
      }
    }
    setRunning(false)
  }
  return {
    items, running, stopping, run,
    stop: () => { stop.current = true; setStopping(true) },
    clear: () => setItems([]),
  }
}
export type Batch = ReturnType<typeof useBatch>
