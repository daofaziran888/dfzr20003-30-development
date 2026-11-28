import { fetchJson, request } from './client'

export type EvaluationCycle = {
  id: number
  acceptance_no: string
  quarter: string
  expense_quarter: string
  subject: string
  evaluation_id: number | null
  status: string
  source_quarter: string | null
  source_cycle_id?: number | null
  note: string
  signed_at?: string | null
  signed_by?: string | null
  pending_request_ids?: number[]
  batch_count: number
  latest_batch_no: string | null
  batched_actual_total: number
  receipt_actual_total: number
  receipt_commitment_total: number
  unbatched_receipt_nos: string[]
}

export type FeeReceipt = {
  id: number
  receipt_no: string
  quarter: string
  item: string
  nature: string
  amount: number
  payment_confirmed: boolean
  receipt_status: string
  payment_date: string
  registered_at: string
  note: string
  batch_no: string | null
  计入批次: string
  已计实付: boolean
  可入账: boolean
  不可入账原因: string
}

export type ReceiptSummary = {
  receipt_count: number
  actual_total: number
  commitment_total: number
  pending_total: number
  eligible_total: number
  unbatched_receipt_nos: string[]
}

export type ReconcileBatch = {
  batch_no: string
  quarter: string
  acceptance_no: string
  evaluation_id: number | null
  cycle_id: number
  kind: string
  status: string
  created_at: string
  created_by: string
  parent_batch_no: string | null
  actual_total: number
  commitment_total: number
  pending_total: number
  receipt_count: number
  receipt_nos: string[]
  signed_at: string | null
  signed_by: string | null
  supplement_count: number
  note?: string
}

export type BatchLine = {
  receipt_no: string
  item: string
  nature: string
  counts_as_actual: boolean
  amount: number
  payment_confirmed: boolean
  payment_date: string
  receipt_status: string
  note: string
}

export type BatchDetail = {
  ok: boolean
  batch: ReconcileBatch & { lines: BatchLine[]; supplement_request_ids: number[] }
  totals: { actual_total: number; commitment_total: number; pending_total: number }
  supplements: SupplementRequest[]
}

export type SupplementRequest = {
  id: number
  batch_no: string
  cycle_id: number
  source_cycle_id: number
  expense_quarter: string
  receipt_no: string | null
  kind: string
  reason: string
  amount: number
  status: string
  created_at: string
  resolved_batch_no: string | null
  resolved_at: string | null
}

export type CycleReceipts = {
  ok: boolean
  cycle: EvaluationCycle
  quarter: string
  receipts: FeeReceipt[]
  summary: ReceiptSummary
  batches: ReconcileBatch[]
  supplements: SupplementRequest[]
}

type ListResponse<T> = { items: T[] }

export async function listCycles(): Promise<EvaluationCycle[]> {
  return (await fetchJson<ListResponse<EvaluationCycle>>('/api/reconcile/cycles')).items
}

export async function loadCycleReceipts(cycleId: number): Promise<CycleReceipts> {
  return await fetchJson<CycleReceipts>(`/api/reconcile/cycles/${cycleId}/receipts`)
}

export async function listBatches(): Promise<ReconcileBatch[]> {
  return (await fetchJson<ListResponse<ReconcileBatch>>('/api/reconcile/batches')).items
}

export async function listSupplements(): Promise<SupplementRequest[]> {
  return (await fetchJson<ListResponse<SupplementRequest>>('/api/reconcile/supplements')).items
}

export async function loadBatchDetail(batchNo: string): Promise<BatchDetail> {
  return await fetchJson<BatchDetail>(`/api/reconcile/batches/${batchNo}`)
}

export async function recalculateBatch(batchNo: string) {
  return await fetchJson<{
    ok: boolean
    batch_no: string
    line_count: number
    stored: Record<string, number>
    recomputed: Record<string, number>
    consistent: boolean
    actual_receipt_nos: string[]
    receipt_nos: string[]
  }>(`/api/reconcile/batches/${batchNo}/recalculate`)
}

export async function buildBatch(payload: {
  cycle_id: number
  kind?: string
  receipt_nos?: string[]
}): Promise<{ ok: boolean; message: string; batch: ReconcileBatch }> {
  const response = await request('/api/reconcile/batches', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  const body = await response.json()
  if (!response.ok) throw new Error(body.detail || body.message || '生成对账批次失败')
  return body
}

export async function signBatch(
  batchNo: string,
  payload: {
    signed_by: string
    note?: string
    supplement_items?: { receipt_no?: string | null; kind?: string; reason: string; amount?: number }[]
  },
): Promise<{
  ok: boolean
  message: string
  batch: ReconcileBatch
  supplement_requests: SupplementRequest[]
  followup_cycle: EvaluationCycle | null
}> {
  const response = await request(`/api/reconcile/batches/${batchNo}/sign`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  const body = await response.json()
  if (!response.ok) throw new Error(body.detail || body.message || '签认失败')
  return body
}

export async function confirmPayment(receiptNo: string) {
  const response = await request(
    `/api/reconcile/receipts/${receiptNo}/payment-confirmation`,
    { method: 'POST' },
  )
  const body = await response.json()
  if (!response.ok) throw new Error(body.detail || body.message || '支付确认失败')
  return body
}

export function downloadUrl(path: string, filename: string): void {
  const anchor = document.createElement('a')
  anchor.href = path
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
}
