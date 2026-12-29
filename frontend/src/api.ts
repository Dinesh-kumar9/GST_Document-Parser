// Every call to the backend, and the shape of what it sends back.

export type Status = 'Passed' | 'Needs review' | 'Approved' | 'Corrected and approved' | 'Rejected'
export type Outcome = 'pass' | 'fail' | 'not applicable' | 'cannot check'
export type Value = string | boolean | null
export type Line = Record<string, string | null>
export type Invoice = Record<string, Value | Line[]> & { lines: Line[] }

export interface Session {
  demo: boolean
  demo_source: string | null
  max_files: number
  max_file_bytes: number
}
export interface Client { id: number; name: string; gstins: string[] }
export interface Summary {
  id: number
  filename: string
  status: Status
  reasons: string[]
  supplier_name: string | null
  invoice_number: string | null
  invoice_date: string | null
  invoice_total: string | null
  outcomes: Outcome[] // one for each of the 13 checks; empty if the invoice could not be read
}
export interface Check { id: string; name: string; outcome: Outcome; message: string; fields: string[] }
export interface Suggestion { field: string; label: string; value: string | null; reason: string }
export interface AuditItem {
  created_at: string
  person: string
  action: string
  field: string | null
  old_value: string | null
  new_value: string | null
  model: string | null
}
export interface AiCall {
  purpose: string
  model: string
  prompt_version: string
  seconds: number
  input_tokens: number
  output_tokens: number
  cost_rupees: number | null
  error: string | null
}
export interface Detail extends Summary {
  readable: boolean
  invoice: Invoice
  page_count: number
  checks: Check[]
  suggestions: Suggestion[]
  audit: AuditItem[]
  ai_calls: AiCall[]
}

export type Match = 'Matches' | 'Amounts differ' | 'Details differ' | 'Not in GSTR-2B' | 'Credit not available'
  | 'Duplicate' | 'No GSTR-2B yet' | 'Check separately'
export interface CreditLine {
  id: number
  filename: string
  status: Status
  supplier_name: string | null
  invoice_number: string | null
  match: Match
  message: string
  tax: string | null
  reported: string | null
  at_risk: string | null
  claim_by: string | null
  late: boolean
}
export interface CreditMessage { supplier: string; at_risk: string | null; text: string; unreviewed: number }
export interface Credit { // amounts are ready to show, such as "₹1,080.50"
  statements: { gstin: string; period: string; count: number }[]
  at_risk: string
  late: string | null
  matched: string
  unknown: string
  no_bill_tax: string
  stopped: string
  lines: CreditLine[]
  no_bill: { supplier_name: string; supplier_gstin: string; number: string; date: string; tax: string }[]
  messages: CreditMessage[]
}

export class ApiError extends Error {
  constructor(readonly code: number, message: string) {
    super(message)
  }
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData
  let response: Response
  try {
    response = await fetch(`/api${path}`, body === undefined ? undefined : {
      method: 'POST',
      headers: isForm ? undefined : { 'Content-Type': 'application/json' },
      body: isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'The server cannot be reached. Check that the backend is running.')
  }
  const answer = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = answer?.detail
    throw new ApiError(response.status, typeof detail === 'string' ? detail : `The request did not work (${response.status}).`)
  }
  return answer as T
}

function uploadForm(file: File, madeUp = false): FormData {
  const form = new FormData()
  form.append('file', file)
  if (madeUp) form.append('made_up', 'true')
  return form
}

export const api = {
  session: () => call<Session>('/session'),
  clients: () => call<Client[]>('/clients'),
  addClient: (name: string, gstins: string[]) => call<Client>('/clients', { name, gstins }),
  samples: () => call<string[]>('/samples'),
  addSample: (client: number, name: string) =>
    call<Summary>(`/clients/${client}/samples/${encodeURIComponent(name)}`, {}),
  upload: (client: number, file: File) => call<Summary>(`/clients/${client}/invoices`, uploadForm(file, true)),
  invoices: (client: number) => call<Summary[]>(`/clients/${client}/invoices`),
  credit: (client: number) => call<Credit>(`/clients/${client}/credit`),
  addStatement: (client: number, file: File) => call<Credit>(`/clients/${client}/statements`, uploadForm(file)),
  addSampleStatements: (client: number) => call<Credit>(`/clients/${client}/statements/samples`, {}),
  invoice: (id: number) => call<Detail>(`/invoices/${id}`),
  check: (id: number, invoice: Invoice) => call<Check[]>(`/invoices/${id}/check`, invoice),
  approve: (id: number, person: string, invoice: Invoice) =>
    call<{ status: Status }>(`/invoices/${id}/approve`, { person, invoice }),
  reject: (id: number, person: string) => call<{ status: Status }>(`/invoices/${id}/reject`, { person }),
  reopen: (id: number, person: string) => call<{ status: Status }>(`/invoices/${id}/reopen`, { person }),
  secondLook: (id: number) => call<Detail>(`/invoices/${id}/second-look`, {}),
}

export const pageUrl = (id: number, page: number) => `/api/invoices/${id}/pages/${page}`
export const exportUrl = (client: number) => `/api/clients/${client}/export`

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}
