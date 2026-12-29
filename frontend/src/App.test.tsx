import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { withField } from './fields'

// A small stand-in for the backend.
type Row = { id: number; filename: string; status: string; reasons: string[] }
let rows: Row[]
let sent: { path: string; body: any }[]
let demo: boolean
let failUpload: { code: number; detail: string } | null

const invoice = { supplier_name: 'Asha', supplier_gstin: 'WRONG', cgst: null, single_invoice: true, lines: [{ description: 'Paper', gst_rate: '18%' }] }
const summary = (row: Row) => ({ ...row, supplier_name: 'Asha', invoice_number: '1', invoice_date: '1/1/26', invoice_total: '10', outcomes: ['fail'] })
const detail = (row: Row) => ({
  ...summary(row), readable: true, invoice, page_count: 1, audit: [], ai_calls: [],
  checks: [{ id: 'C2', name: 'GSTIN format', outcome: 'fail', message: 'Bad GSTIN.', fields: ['supplier_gstin'] }],
  suggestions: [{ field: 'supplier_gstin', label: 'Supplier GSTIN', value: 'RIGHT', reason: 'Clear in the close-up.' }],
})

const credit = {
  statements: [{ gstin: 'G', period: '2026-11', count: 1 }], at_risk: '₹1,800', late: null, matched: '₹0', unknown: '₹0',
  no_bill_tax: '₹0', stopped: '₹0', no_bill: [],
  lines: [{
    id: 1, filename: 'a.pdf', status: 'Needs review', supplier_name: 'Asha', invoice_number: '1', match: 'Not in GSTR-2B',
    message: 'The supplier has not reported it.', tax: '₹1,800', reported: null, at_risk: '₹1,800', claim_by: '30 Nov 2027', late: false,
  }],
  messages: [{ supplier: 'Asha', at_risk: '₹1,800', text: 'Dear Asha, <b>please</b> report it.', unreviewed: 1 }],
}

function answer(path: string, body: any): [number, unknown] {
  const id = Number(path.split('/')[3])
  const row = rows.find((item) => item.id === id)
  if (path === '/api/session') return [200, { demo, demo_source: 'Prepared.', max_files: 2, max_file_bytes: 10485760 }]
  if (path === '/api/clients') return [200, [{ id: 1, name: 'Demo Traders', gstins: [] }]]
  if (path === '/api/samples') return [200, ['one.pdf', 'two.pdf']]
  if (path === '/api/clients/1/invoices' && !body) return [200, rows.map(summary)]
  if (path === '/api/clients/1/credit') return [200, { ...credit, statements: [] }]
  if (path === '/api/clients/1/statements/samples') return [201, credit]
  if (path === '/api/clients/1/statements') return [422, { detail: 'This is not a GSTR-2B JSON file.' }]
  if (path.startsWith('/api/clients/1/')) {
    if (failUpload) return [failUpload.code, { detail: failUpload.detail }]
    rows.push({ id: rows.length + 1, filename: `added-${rows.length}`, status: 'Needs review', reasons: ['Tax looks wrong.'] })
    return [201, summary(rows.at(-1)!)]
  }
  if (path.endsWith('/check')) return [200, []]
  if (path.endsWith('/approve')) { row!.status = 'Corrected and approved'; return [200, { status: row!.status }] }
  if (path.endsWith('/reject')) { row!.status = 'Rejected'; return [200, { status: row!.status }] }
  return [200, detail(row!)]
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true } // the test browser has no dialogs
  rows = [{ id: 1, filename: 'a.pdf', status: 'Needs review', reasons: ['Bad GSTIN.'] }, { id: 2, filename: 'b.pdf', status: 'Needs review', reasons: ['<b>x</b>'] }]
  sent = []
  demo = true
  failUpload = null
  localStorage.clear()
  window.location.hash = ''
  vi.stubGlobal('fetch', async (path: string, options?: RequestInit) => {
    const body = typeof options?.body === 'string' ? JSON.parse(options.body) : options?.body
    if (options) sent.push({ path, body })
    const [code, data] = answer(path, body)
    return new Response(JSON.stringify(data), { status: code })
  })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

async function open(page: 'Upload' | 'Review' | 'Results' | 'Tax credit') {
  const user = userEvent.setup()
  render(<App />)
  await user.click(await screen.findByRole('link', { name: new RegExp(`^${page}`) }))
  return user
}

test('correcting a value sends the change, and the next invoice opens', async () => {
  const user = await open('Review')
  const box = (await screen.findByLabelText(/GSTIN · check this/)) as HTMLInputElement
  expect(box.value).toBe('WRONG')
  await user.click(screen.getByRole('button', { name: 'Use this value' }))
  expect(box.value).toBe('RIGHT')
  await user.click(screen.getByRole('button', { name: 'Check these values' }))
  await screen.findByText(/Every check passes/)
  await user.click(screen.getByRole('button', { name: 'Approve with changes' }))
  await screen.findByText('a.pdf: Corrected and approved')
  expect(sent.at(-1)!.path).toBe('/api/invoices/1/approve')
  expect(sent.at(-1)!.body).toEqual({ person: 'Demo reviewer', invoice: { ...invoice, supplier_gstin: 'RIGHT' } })
  await waitFor(() => expect(screen.getByRole('heading', { name: 'Needs review (1)' })).toBeTruthy())
  await screen.findByAltText('Page 1 of b.pdf')
})

test('a problem leads to its field', async () => {
  const user = await open('Review')
  await user.click(await screen.findByRole('button', { name: 'Go to field' }))
  expect(document.activeElement).toBe(screen.getByLabelText(/GSTIN · check this/))
})

test('changes are kept when you look at another invoice', async () => {
  const user = await open('Review')
  await user.type(await screen.findByLabelText('CGST'), '9')
  await user.click(screen.getByRole('link', { name: /b\.pdf/ }))
  await screen.findByAltText('Page 1 of b.pdf')
  expect((screen.getByLabelText('CGST') as HTMLInputElement).value).toBe('')
  await user.click(screen.getByRole('link', { name: /a\.pdf.*unsaved/ }))
  await screen.findByAltText('Page 1 of a.pdf')
  expect((screen.getByLabelText('CGST') as HTMLInputElement).value).toBe('9')
})

test('a decision needs a name', async () => {
  const user = await open('Review')
  await user.clear(screen.getByLabelText('Your name'))
  await user.click(await screen.findByRole('button', { name: 'Reject' }))
  await screen.findByText(/Enter your name/)
  expect(sent).toEqual([])
})

test('invoice text is shown as text, never as HTML', async () => {
  const user = await open('Review')
  await user.click(await screen.findByRole('link', { name: /b\.pdf/ }))
  await screen.findByText('<b>x</b>')
})

test('samples are read one by one', async () => {
  rows = []
  const user = await open('Upload')
  await user.click(await screen.findByLabelText('two.pdf'))
  await user.click(screen.getByRole('button', { name: 'Read and check' }))
  await screen.findByText('Finished 1 of 1')
  expect(sent.map((item) => item.path)).toEqual(['/api/clients/1/samples/one.pdf'])
})

test('a free limit stops the files after it', async () => {
  failUpload = { code: 429, detail: 'The free limit has been reached.' }
  const user = await open('Upload')
  await user.click(await screen.findByRole('button', { name: 'Read and check' }))
  await screen.findByText('Not added, because reading stopped.')
  expect(sent.length).toBe(1)
})

test('live files need the made-up tick and a limited number', async () => {
  demo = false
  const user = await open('Upload')
  const file = (name: string) => new File(['x'], name, { type: 'application/pdf' })
  const button = screen.getByRole('button', { name: 'Read and check' }) as HTMLButtonElement
  await user.upload(screen.getByLabelText(/Drop invoices here/), [file('1.pdf'), file('2.pdf'), file('3.pdf')])
  await user.click(screen.getByLabelText(/made-up invoices/))
  expect(button.disabled).toBe(true)
  await user.click(screen.getByRole('button', { name: 'Remove 3.pdf' }))
  expect(button.disabled).toBe(false)
  await user.click(button)
  await screen.findByText('Finished 2 of 2')
  expect((sent[0]!.body as FormData).get('made_up')).toBe('true')
})

test('results can be filtered by status', async () => {
  rows[1]!.status = 'Passed'
  const user = await open('Results')
  await user.click(await screen.findByRole('button', { name: 'Passed 1' }))
  const table = screen.getByRole('table')
  expect(within(table).queryByText('a.pdf')).toBeNull()
  within(table).getByText('b.pdf')
  await user.type(screen.getByLabelText('Search invoices'), 'zzz')
  await screen.findByText('No invoices match.')
})

test('tax credit shows the amount at risk and a draft for the supplier', async () => {
  const user = await open('Tax credit')
  await screen.findByRole('heading', { name: 'Add GSTR-2B to see the credit at risk' })
  await user.click(screen.getByRole('button', { name: 'Use the sample files' }))
  await screen.findByText('Credit at risk')
  expect(screen.getAllByText('₹1,800').length).toBe(3)
  await user.click(screen.getByRole('button', { name: 'Open draft' }))
  const message = screen.getByLabelText('Message') as HTMLTextAreaElement
  expect(message.value).toBe('Dear Asha, <b>please</b> report it.')
  screen.getByText(/One invoice here still needs review/)
  expect(sent.length).toBe(1) // opening a draft sends nothing
})

test('a wrong GSTR-2B file is explained', async () => {
  demo = false
  const user = await open('Tax credit')
  await user.upload(await screen.findByLabelText('GSTR-2B files'), new File(['x'], 'x.json', { type: 'application/json' }))
  await screen.findByText('x.json: This is not a GSTR-2B JSON file.')
})

test('withField changes one line and ignores unknown names', () => {
  const start = { a: '1', lines: [{ x: '1' }, { x: '2' }] }
  expect(withField(start, 'lines[1].x', '3').lines).toEqual([{ x: '1' }, { x: '3' }])
  expect(withField(start, 'lines[5].x', '3')).toBe(start)
  expect(withField(start, 'status', 'Passed')).toBe(start)
})
