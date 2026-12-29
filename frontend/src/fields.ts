// Which fields the review form shows, and how to reach one by name, such as "lines[0].gst_rate".

import type { Check, Invoice, Line } from './api'

export const GROUPS: { title: string; fields: [string, string][] }[] = [
  { title: 'Supplier', fields: [['supplier_name', 'Name'], ['supplier_gstin', 'GSTIN'], ['supplier_state', 'State']] },
  { title: 'Buyer', fields: [['buyer_name', 'Name'], ['buyer_gstin', 'GSTIN'], ['buyer_state', 'State']] },
  {
    title: 'Invoice',
    fields: [['invoice_number', 'Number'], ['invoice_date', 'Date'], ['place_of_supply', 'Place of supply']],
  },
  {
    title: 'Amounts',
    fields: [
      ['total_taxable_value', 'Total taxable value'], ['cgst', 'CGST'], ['sgst', 'SGST'], ['igst', 'IGST'],
      ['cess', 'Cess'], ['other_charges', 'Other charges'], ['round_off', 'Round off'], ['invoice_total', 'Invoice total'],
    ],
  },
]
export const YES_NO: [string, string][] = [
  ['reverse_charge', 'Reverse charge'], ['handwritten', 'Handwritten'],
  ['export_or_sez', 'Export or SEZ'], ['single_invoice', 'One single invoice'],
]
export const LINE_FIELDS: [string, string][] = [
  ['description', 'Description'], ['hsn_code', 'HSN/SAC'], ['quantity', 'Quantity'], ['unit', 'Unit'], ['price', 'Price'],
  ['discount', 'Discount'], ['taxable_value', 'Taxable value'], ['gst_rate', 'GST rate'], ['tax_amount', 'Tax amount'],
]
export const CODES = new Set(['supplier_gstin', 'buyer_gstin', 'invoice_number', 'hsn_code'])

export const emptyLine = (): Line => Object.fromEntries(LINE_FIELDS.map(([name]) => [name, null]))

/** Return a copy with one value changed. An unknown name changes nothing. */
export function withField(invoice: Invoice, name: string, value: string | boolean | null): Invoice {
  const match = /^lines\[(\d+)\]\.(\w+)$/.exec(name)
  if (!match) return name in invoice && name !== 'lines' ? { ...invoice, [name]: value } : invoice
  const index = Number(match[1])
  if (!invoice.lines[index]) return invoice
  const text = typeof value === 'boolean' ? null : value
  return { ...invoice, lines: invoice.lines.map((line, i) => (i === index ? { ...line, [match[2]!]: text } : line)) }
}

export const isProblem = (check: Check) => check.outcome === 'fail' || check.outcome === 'cannot check'

export const markedFields = (checks: Check[]) => new Set(checks.filter(isProblem).flatMap((check) => check.fields))
