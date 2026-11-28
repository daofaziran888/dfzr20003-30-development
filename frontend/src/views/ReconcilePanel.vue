<template>
  <section class="reconcile-panel" :data-mode="mode" data-testid="reconcile-panel">
    <div class="panel-head">
      <h3>经费分项对账</h3>
      <div class="reconcile-actions">
        <label class="cycle-select">
          <span>评估周期</span>
          <select v-model.number="selectedCycleId" data-testid="cycle-select" @change="loadCycle">
            <option v-for="cycle in cycles" :key="cycle.id" :value="cycle.id">
              {{ cycle.acceptance_no }} · {{ cycle.subject }}
            </option>
          </select>
        </label>
        <button class="btn" data-testid="export-receipts" type="button" @click="exportReceipts">
          导出原季实际票据
        </button>
        <button
          v-if="mode === 'grant'"
          class="btn primary"
          data-testid="build-batch"
          type="button"
          :disabled="building || !canBuild"
          @click="onBuildBatch"
        >
          {{ building ? '生成中…' : '合并生成评审对账批次' }}
        </button>
      </div>
    </div>

    <div v-if="cycle" class="reconcile-meta">
      <span class="tag" data-testid="cycle-acceptance">受理号 {{ cycle.acceptance_no }}</span>
      <span class="tag">费用季度 {{ cycle.expense_quarter }}</span>
      <span class="tag" data-testid="cycle-status">评估状态 {{ cycle.status }}</span>
      <span v-if="cycle.source_quarter" class="tag warn">承接 {{ cycle.source_quarter }} 补审</span>
    </div>

    <p v-if="message" class="reconcile-message" data-testid="reconcile-message">{{ message }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="reconcile-error">{{ errorMessage }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">实付合计（元）</span>
        <strong class="stat-value" data-testid="summary-actual">{{ money(summary.actual_total) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">承诺分栏（元）</span>
        <strong class="stat-value" data-testid="summary-commitment">{{ money(summary.commitment_total) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待补票据金额（元）</span>
        <strong class="stat-value" data-testid="summary-pending">{{ money(summary.pending_total) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">本季票据张数</span>
        <strong class="stat-value" data-testid="summary-count">{{ summary.receipt_count }}</strong>
      </article>
    </div>

    <table class="data-table">
      <thead>
        <tr>
          <th>票据编号</th>
          <th>费用项目</th>
          <th>款项性质</th>
          <th>金额（元）</th>
          <th>支付确认</th>
          <th>票据状态</th>
          <th>计入批次</th>
          <th>可否入账</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="receipt in receipts"
          :key="receipt.receipt_no"
          :data-testid="`receipt-${receipt.receipt_no}`"
        >
          <td>{{ receipt.receipt_no }}</td>
          <td>{{ receipt.item }}</td>
          <td :data-nature="receipt.nature">{{ receipt.nature }}</td>
          <td>{{ money(receipt.amount) }}</td>
          <td>{{ receipt.payment_confirmed ? '已确认' : '未确认' }}</td>
          <td>{{ receipt.receipt_status }}</td>
          <td>{{ receipt.计入批次 || '未入批次' }}</td>
          <td>
            <span v-if="receipt.可入账" class="ok-text">可入账</span>
            <span v-else class="muted-text">{{ receipt.不可入账原因 }}</span>
          </td>
        </tr>
        <tr v-if="!receipts.length">
          <td colspan="8" class="empty-state">该评估周期暂无费用票据</td>
        </tr>
      </tbody>
    </table>

    <h4 class="sub-title">评审对账批次</h4>
    <table class="data-table">
      <thead>
        <tr>
          <th>批次编号</th>
          <th>类型</th>
          <th>状态</th>
          <th>实付合计</th>
          <th>承诺分栏</th>
          <th>票据张数</th>
          <th>生成时间</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="batch in batches" :key="batch.batch_no" :data-testid="`batch-${batch.batch_no}`">
          <td>{{ batch.batch_no }}</td>
          <td>{{ batch.kind }}</td>
          <td>{{ batch.status }}</td>
          <td>{{ money(batch.actual_total) }}</td>
          <td>{{ money(batch.commitment_total) }}</td>
          <td>{{ batch.receipt_count }}</td>
          <td>{{ batch.created_at }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`download-batch-${batch.batch_no}`" @click="downloadBatch(batch.batch_no)">
              导出批次
            </button>
            <button class="link" type="button" :data-testid="`recalc-batch-${batch.batch_no}`" @click="onRecalculate(batch.batch_no)">
              明细复算
            </button>
            <button
              v-if="mode === 'evaluation' && batch.status === '待签认'"
              class="link"
              type="button"
              :data-testid="`sign-batch-${batch.batch_no}`"
              @click="openSign(batch.batch_no)"
            >
              签认
            </button>
          </td>
        </tr>
        <tr v-if="!batches.length">
          <td colspan="8" class="empty-state">尚无评审对账批次，先在资助经费侧合并生成</td>
        </tr>
      </tbody>
    </table>

    <div v-if="recalcResult" class="recalc-box" data-testid="recalc-result">
      <strong>{{ recalcResult.batch_no }} 明细复算：</strong>
      <span v-if="recalcResult.consistent" class="ok-text">合计一致</span>
      <span v-else class="error-text">合计不一致</span>
      <span>
        实付 {{ money(recalcResult.stored.actual_total) }}（复算 {{ money(recalcResult.recomputed.actual_total) }}）·
        承诺 {{ money(recalcResult.stored.commitment_total) }}（复算 {{ money(recalcResult.recomputed.commitment_total) }}）·
        票据 {{ recalcResult.line_count }} 张
      </span>
    </div>

    <div v-if="supplements.length" class="supplement-box">
      <h4 class="sub-title">待补事项</h4>
      <ul>
        <li v-for="item in supplements" :key="item.id" :data-testid="`supplement-${item.id}`">
          <span class="tag">{{ item.status }}</span>
          {{ item.kind }} · {{ item.receipt_no || '未指定票据' }} · {{ money(item.amount) }} 元
          <span class="muted-text">{{ item.reason }}</span>
          <span v-if="item.resolved_batch_no" class="muted-text">（已补入 {{ item.resolved_batch_no }}）</span>
        </li>
      </ul>
    </div>

    <div v-if="signTarget" class="modal-backdrop" data-testid="sign-modal">
      <div class="modal">
        <h3>签认评审对账批次 {{ signTarget }}</h3>
        <p class="page-desc">
          实付合计 {{ money(signDetailTotals.actual_total) }} 元；承诺分栏
          {{ money(signDetailTotals.commitment_total) }} 元，不计入实付。
        </p>
        <label class="create-field">
          <span>签认人</span>
          <input v-model="signForm.signed_by" data-testid="sign-by" required />
        </label>
        <label class="create-field">
          <span>签认说明</span>
          <input v-model="signForm.note" data-testid="sign-note" />
        </label>

        <h4 class="sub-title">补票请求</h4>
        <label v-for="item in supplementCandidates" :key="item.key" class="create-field">
          <span>
            <input v-model="item.checked" type="checkbox" :data-testid="`supplement-check-${item.key}`" />
            {{ item.label }}
          </span>
          <input v-model="item.reason" :data-testid="`supplement-reason-${item.key}`" placeholder="补审原因" />
        </label>

        <div class="page-actions">
          <button class="btn" type="button" @click="signTarget = ''">取消</button>
          <button class="btn primary" data-testid="submit-sign" type="button" :disabled="signing" @click="submitSign">
            {{ signing ? '签认中…' : '确认签认' }}
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import {
  buildBatch,
  downloadUrl,
  loadBatchDetail,
  loadCycleReceipts,
  listCycles,
  listSupplements,
  recalculateBatch,
  signBatch,
} from '@/api/reconcile-service'
import type {
  BatchLine,
  EvaluationCycle,
  FeeReceipt,
  ReconcileBatch,
  ReceiptSummary,
  SupplementRequest,
} from '@/api/reconcile-service'

const props = defineProps<{ mode: 'grant' | 'evaluation'; moduleKey: string }>()

const cycles = ref<EvaluationCycle[]>([])
const selectedCycleId = ref<number | null>(null)
const cycle = ref<EvaluationCycle | null>(null)
const receipts = ref<FeeReceipt[]>([])
const batches = ref<ReconcileBatch[]>([])
const supplements = ref<SupplementRequest[]>([])
const summary = ref<ReceiptSummary>({
  receipt_count: 0,
  actual_total: 0,
  commitment_total: 0,
  pending_total: 0,
  eligible_total: 0,
  unbatched_receipt_nos: [],
})
const message = ref('')
const errorMessage = ref('')
const building = ref(false)
const recalcResult = ref<Awaited<ReturnType<typeof recalculateBatch>> | null>(null)

const signTarget = ref('')
const signing = ref(false)
const signDetailTotals = ref({ actual_total: 0, commitment_total: 0, pending_total: 0 })
const signForm = ref({ signed_by: '', note: '' })
const supplementCandidates = ref<
  { key: string; label: string; receipt_no: string; kind: string; reason: string; amount: number; checked: boolean }[]
>([])

const canBuild = computed(() =>
  Boolean(cycle.value) && summary.value.unbatched_receipt_nos.length > 0,
)

function money(value: number | undefined): string {
  return Number(value || 0).toFixed(2)
}

async function loadCycles() {
  cycles.value = await listCycles()
  if (!selectedCycleId.value && cycles.value.length) {
    selectedCycleId.value = cycles.value[0].id
  }
  await loadCycle()
}

async function loadCycle() {
  if (!selectedCycleId.value) return
  errorMessage.value = ''
  try {
    const payload = await loadCycleReceipts(selectedCycleId.value)
    cycle.value = payload.cycle
    receipts.value = payload.receipts
    summary.value = payload.summary
    batches.value = payload.batches
    supplements.value = payload.supplements
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '对账数据读取失败'
  }
}

async function refreshLists() {
  await loadCycle()
  const all = await listSupplements()
  supplements.value = all.filter((item) => item.expense_quarter === cycle.value?.expense_quarter)
}

async function onBuildBatch() {
  if (!cycle.value) return
  building.value = true
  message.value = ''
  errorMessage.value = ''
  try {
    const result = await buildBatch({ cycle_id: cycle.value.id })
    message.value = result.message
    await loadCycle()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '生成批次失败'
  } finally {
    building.value = false
  }
}

function exportReceipts() {
  if (!cycle.value) return
  downloadUrl(`/api/reconcile/cycles/${cycle.value.id}/export`, `receipts-${cycle.value.expense_quarter}.csv`)
}

function downloadBatch(batchNo: string) {
  downloadUrl(`/api/reconcile/batches/${batchNo}/export`, `${batchNo}.csv`)
}

async function onRecalculate(batchNo: string) {
  errorMessage.value = ''
  try {
    recalcResult.value = await recalculateBatch(batchNo)
    downloadBatch(batchNo)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批次复算失败'
  }
}

async function openSign(batchNo: string) {
  errorMessage.value = ''
  message.value = ''
  try {
    const detail = await loadBatchDetail(batchNo)
    signTarget.value = batchNo
    signDetailTotals.value = detail.totals
    signForm.value = { signed_by: '', note: '' }
    supplementCandidates.value = buildCandidates(detail.batch.lines, detail.supplements)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批次明细读取失败'
  }
}

function buildCandidates(lines: BatchLine[], existing: SupplementRequest[]) {
  const candidates = lines
    .filter((line) => !line.counts_as_actual)
    .map((line) => ({
      key: line.receipt_no,
      receipt_no: line.receipt_no,
      kind: line.receipt_status === '已确认' ? '支付确认补审' : '票据补审',
      label: `${line.receipt_no} · ${line.item} · ${money(line.amount)} 元（${
        line.receipt_status === '已确认' ? '承诺待支付确认' : `票据${line.receipt_status}`
      }）`,
      reason:
        line.receipt_status === '已确认'
          ? `未取得支付确认的承诺款：${line.item}`
          : `票据未收齐（${line.receipt_status}）：${line.item}`,
      amount: line.amount,
      checked: true,
    }))
  for (const item of existing) {
    if (!item.receipt_no || candidates.some((c) => c.receipt_no === item.receipt_no)) continue
    candidates.push({
      key: item.receipt_no,
      receipt_no: item.receipt_no,
      kind: item.kind,
      label: `${item.receipt_no} · ${money(item.amount)} 元（已登记补票请求）`,
      reason: item.reason,
      amount: item.amount,
      checked: true,
    })
  }
  // 该季已登记、但还没并进本批次的票据，例如结账日迟到的补充支付回执。
  const listed = new Set(candidates.map((c) => c.receipt_no))
  for (const receipt of receipts.value) {
    if (listed.has(receipt.receipt_no) || receipt.计入批次) continue
    candidates.push({
      key: `manual-${receipt.receipt_no}`,
      receipt_no: receipt.receipt_no,
      kind: '票据补审',
      label: `${receipt.receipt_no} · ${receipt.item} · ${money(receipt.amount)} 元（未入本批次）`,
      reason: `${receipt.quarter} 票据未并入本批次，申请补审`,
      amount: receipt.amount,
      checked: false,
    })
  }
  return candidates
}

async function submitSign() {
  if (!signTarget.value) return
  signing.value = true
  errorMessage.value = ''
  try {
    const result = await signBatch(signTarget.value, {
      signed_by: signForm.value.signed_by,
      note: signForm.value.note,
      supplement_items: supplementCandidates.value
        .filter((item) => item.checked)
        .map((item) => ({
          receipt_no: item.receipt_no,
          kind: item.kind,
          reason: item.reason,
          amount: item.amount,
        })),
    })
    message.value = result.message
    signTarget.value = ''
    await refreshLists()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签认失败'
  } finally {
    signing.value = false
  }
}

function preferredCycle() {
  if (!cycles.value.length) return
  if (props.mode === 'evaluation') {
    // 优先停在还需要签认或补审的周期，签认后再回看同一批次仍在列表里。
    const pending = ['待签认', '待补审', '筹备中', '补审中']
    const target = cycles.value.find((item) => pending.includes(item.status))
    selectedCycleId.value = (target || cycles.value[0]).id
    return
  }
  selectedCycleId.value = cycles.value[0].id
}

watch(() => props.moduleKey, async () => {
  preferredCycle()
  await loadCycle()
})

onMounted(async () => {
  try {
    await loadCycles()
    preferredCycle()
    if (selectedCycleId.value) await loadCycle()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '对账数据读取失败'
  }
})
</script>

<style scoped>
.reconcile-panel {
  margin-top: 18px;
  padding: 16px;
  border: 1px solid var(--brand);
  border-radius: 8px;
  background: #f7faff;
}
.reconcile-actions { display: flex; gap: 8px; align-items: flex-end; flex-wrap: wrap; }
.cycle-select span { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.cycle-select select { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; }
.reconcile-meta { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.tag { font-size: 12px; padding: 2px 8px; border-radius: 10px; background: #e5edff; color: #1e40af; }
.tag.warn { background: #fef3c7; color: #92400e; }
.reconcile-message { color: #047857; font-size: 13px; }
.sub-title { margin: 16px 0 6px; font-size: 14px; }
.ok-text { color: #047857; }
.muted-text { color: var(--muted); }
.recalc-box { margin-top: 10px; padding: 10px 12px; background: #fff; border: 1px dashed var(--border); border-radius: 6px; font-size: 13px; display: flex; gap: 8px; flex-wrap: wrap; }
.supplement-box ul { margin: 0; padding-left: 18px; font-size: 13px; }
.supplement-box li { margin-bottom: 6px; display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
</style>
