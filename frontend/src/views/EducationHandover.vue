<template>
  <section class="handover-page page" data-testid="education-handover-page">
    <header class="page-head">
      <div>
        <h2>宣教发布交接台</h2>
        <p class="page-desc">
          公众宣教资料送对外宣教栏后，可把发布负责人从甲交接给乙；乙凭仍有效的已签发评估继续发布，
          系统按原稿编号核对栏目收件情况，同一稿件本次发布最多生成一份可用回执。
          <RouterLink class="page-link" to="/public_education">返回公众宣教工作台</RouterLink>
          <RouterLink class="page-link" to="/threat_assessment">去威胁评估核对引用</RouterLink>
        </p>
      </div>
      <div class="page-actions">
        <label class="role-field">
          <span>当前办理角色</span>
          <select v-model="role" class="role-select" data-testid="handover-role-picker">
            <option v-for="r in roleOptions" :key="r" :value="r">{{ r }}</option>
          </select>
        </label>
        <button class="btn" type="button" data-testid="board-refresh" @click="reload">刷新交接台</button>
      </div>
    </header>

    <p v-if="notice.text" class="flow-notice" :class="notice.ok ? 'notice-ok' : 'notice-err'"
       role="status" data-testid="flow-notice">{{ notice.text }}</p>
    <p v-if="loadError" class="error-text" role="alert">{{ loadError }}</p>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">交接单总数</span><strong class="stat-value">{{ board?.handovers.length ?? 0 }}</strong></article>
      <article class="stat-card"><span class="stat-label">当前角色可接手</span><strong class="stat-value">{{ board?.incoming.length ?? 0 }}</strong></article>
      <article class="stat-card"><span class="stat-label">可用发布回执</span><strong class="stat-value">{{ usableReceiptCount }}</strong></article>
      <article class="stat-card"><span class="stat-label">栏目已收下待反馈</span><strong class="stat-value">{{ columnPendingCount }}</strong></article>
    </div>

    <!-- 乙视角：可接手的稿件 -->
    <section class="panel" data-testid="incoming-section">
      <h3 class="panel-title">① 「{{ role }}」可接手的稿件与发布结果</h3>
      <p class="panel-hint">交接生效后，接手人从这里看到待办稿件、原提交冲突或阻断原因，并可凭同一交接继续发出。</p>
      <div v-if="incomingHandovers.length" class="handover-grid">
        <article v-for="h in incomingHandovers" :key="h.id" class="handover-card"
                 :class="{ 'card-blocked': !!h.last_block && h.last_block.gate !== 'receipt_exists' }"
                 :data-testid="`handover-card-${h.id}`">
          <div class="card-top">
            <span class="ho-no">{{ h.handover_no }}</span>
            <span class="status-badge" :class="hoStatusClass(h.status)">{{ h.status }}</span>
          </div>
          <h4 class="card-title">{{ h.material_name }}</h4>
          <dl class="card-meta">
            <div><dt>原稿编号</dt><dd class="mono">{{ h.manuscript_no }}</dd></div>
            <div><dt>交接方向</dt><dd>{{ h.from_owner }} → <strong>{{ h.to_owner }}</strong></dd></div>
            <div v-if="h.material"><dt>资料状态</dt><dd>{{ h.material.status }} ／ {{ h.material.宣教主题 }}</dd></div>
            <div v-if="h.receipt"><dt>发布回执</dt><dd>
              <span class="receipt-link" :data-testid="`card-receipt-${h.id}`">{{ h.receipt.receipt_no }}（办理人：{{ h.receipt.handler }}）</span>
            </dd></div>
            <div v-else-if="h.latest_order"><dt>最新发布单</dt><dd>{{ h.latest_order.order_no }} · {{ h.latest_order.status }}</dd></div>
          </dl>
          <div v-if="h.last_block" class="block-box" :data-testid="`handover-block-${h.id}`">
            <strong>未办结/阻断原因（{{ gateLabel(h.last_block.gate) }}）：</strong>{{ h.last_block.reason }}
          </div>
          <div class="card-actions">
            <button v-if="h.status === '已生效'" class="btn" type="button"
                    :data-testid="`takeover-${h.id}`" @click="doTakeover(h)">确认接手</button>
            <button class="btn primary" type="button"
                    :data-testid="`handover-send-${h.id}`" @click="doSend(h)">凭交接发出</button>
            <button class="btn ghost" type="button"
                    :data-testid="`track-handover-${h.id}`" @click="openTrack(h.material_id)">追踪/回执</button>
          </div>
        </article>
      </div>
      <p v-else class="empty-state">当前角色「{{ role }}」没有待接手的交接单；可在上方切换到接手负责人（如李雪茹、陈小东、王国栋）。</p>
    </section>

    <!-- 甲视角：我的资料与交接/回执 -->
    <section class="panel" data-testid="materials-section">
      <div class="panel-head-row">
        <div>
          <h3 class="panel-title">② 发布负责人的稿件：送栏、交接与原操作回执/未办结原因</h3>
          <p class="panel-hint">甲提交后可发起交接；交接生效后甲不能再就同一稿件发起新发布。每行可追踪完整链路。</p>
        </div>
        <label class="check-field"><input type="checkbox" v-model="showAll" data-testid="show-all-materials" /> 显示全部资料</label>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>资料#</th><th>资料名称</th><th>原稿编号</th><th>主题</th><th>制作人/负责人</th>
              <th>资料状态</th><th>发布流转</th><th>交接单</th><th>回执或未办结原因</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in filteredMaterials" :key="m.id" :data-testid="`edu-material-row-${m.id}`">
              <td>#{{ m.id }}</td>
              <td class="wrap-cell">{{ m.资料名称 }}</td>
              <td class="mono">{{ m.原稿编号 || '—' }}</td>
              <td>{{ m.宣教主题 }}</td>
              <td>{{ m.制作人 || '—' }}<span v-if="m.publish_owner && m.publish_owner !== m.制作人" class="owner-now"> 现负责人：{{ m.publish_owner }}</span></td>
              <td><span class="status-badge" :class="materialStatusClass(String(m.status))">{{ m.status }}</span></td>
              <td>{{ m.publish_state || '制作中' }}</td>
              <td>
                <button v-if="m.handover_no" class="link mono" type="button"
                        :data-testid="`material-handover-link-${m.id}`" @click="openTrack(m.id)">{{ m.handover_no }}</button>
                <span v-else>—</span>
              </td>
              <td class="wrap-cell reason-cell">
                <span v-if="receiptFor(m.id)" class="receipt-chip" :data-testid="`material-receipt-${m.id}`">
                  {{ receiptFor(m.id)!.receipt_no }} · 办理人 {{ receiptFor(m.id)!.handler }}
                </span>
                <span v-else-if="blockFor(m.id)" class="block-text">{{ blockFor(m.id) }}</span>
                <span v-else class="muted">尚未送栏</span>
              </td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`submit-material-${m.id}`"
                        :disabled="!!receiptFor(m.id)" @click="openSubmit(m)">送栏目发布</button>
                <button class="link" type="button" :data-testid="`open-handover-${m.id}`"
                        :disabled="!!receiptFor(m.id)" @click="openHandover(m)">发起交接</button>
                <button class="link" type="button" :data-testid="`track-material-${m.id}`"
                        @click="openTrack(m.id)">追踪</button>
              </td>
            </tr>
            <tr v-if="!filteredMaterials.length">
              <td colspan="10" class="empty-state">没有匹配的宣教资料。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 发布交接回执 -->
    <section class="panel" data-testid="receipts-section">
      <h3 class="panel-title">③ 发布交接回执（同一稿件本次发布最多一份可用回执）</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>回执号</th><th>类型</th><th>资料</th><th>原稿编号</th><th>实际办理人</th>
              <th>依据签发记录/版本</th><th>栏目交付</th><th>发布内容快照</th><th>时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in board?.receipts ?? []" :key="r.id" :data-testid="`receipt-row-${r.id}`">
              <td class="mono strong">{{ r.receipt_no }}</td>
              <td><span class="kind-tag" :class="r.source === 'handover' ? 'kind-handover' : 'kind-direct'">{{ r.receipt_kind }}</span></td>
              <td class="wrap-cell">{{ r.material_name }}</td>
              <td class="mono">{{ r.manuscript_no }}</td>
              <td><strong>{{ r.handler }}</strong></td>
              <td class="wrap-cell">
                threat_assessment#{{ r.basis.assessment_id }} <strong>v{{ r.basis.version }}</strong><br />
                <span class="muted">{{ r.basis.评估对象 }}／{{ r.basis.威胁类别 }}</span>
              </td>
              <td class="mono">{{ r.column_delivery_no || '—' }}</td>
              <td class="wrap-cell content-snap">{{ r.content.资料名称 }}；{{ r.content.宣教主题 }}；{{ r.content.目标受众 }}</td>
              <td class="nowrap">{{ r.confirmed_at || r.created_at }}</td>
            </tr>
            <tr v-if="!(board?.receipts?.length)">
              <td colspan="9" class="empty-state">暂无发布回执。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 对外宣教栏通道模拟 -->
    <section class="panel column-panel" data-testid="column-section">
      <h3 class="panel-title">④ 对外宣教栏 · 交付详情与接收反馈（外部通道模拟）</h3>
      <p class="panel-hint">
        栏目收件时登记其实际看到的<strong>原稿编号</strong>；「收下」与「向工作台反馈」是两步——
        可以先收下但暂时不反馈。交付详情用于核对栏目实际收到的原稿编号与实际发布人。
      </p>
      <form class="intake-form" data-testid="column-intake-form" @submit.prevent="doIntake(true)">
        <label class="filter-item">
          <span>选择送栏资料</span>
          <select v-model="intakeMaterialId" data-testid="column-intake-material">
            <option value="">请选择资料…</option>
            <option v-for="m in board?.materials ?? []" :key="m.id" :value="m.id">
              #{{ m.id }} {{ m.资料名称 }}（{{ m.原稿编号 || '无编号' }}）
            </option>
          </select>
        </label>
        <label class="filter-item grow">
          <span>栏目备注</span>
          <input v-model="intakeNote" placeholder="如：材料齐全，收下正式稿，暂不反馈工作台" data-testid="column-intake-note" />
        </label>
        <button class="btn primary" type="submit" data-testid="column-intake-accepted">栏目收下（暂不反馈）</button>
        <button class="btn warn-btn" type="button" data-testid="column-intake-rejected" @click="doIntake(false)">栏目未收下</button>
      </form>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>栏目交付单</th><th>实际看到原稿编号</th><th>资料</th><th>送稿人</th><th>受理结果</th>
              <th>工作台反馈</th><th>栏目实际发布人</th><th>回执</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in board?.column_deliveries ?? []" :key="d.id" :data-testid="`column-delivery-row-${d.id}`">
              <td class="mono strong">{{ d.delivery_no }}</td>
              <td class="mono" data-testid="column-seen-no">{{ d.seen_manuscript_no }}</td>
              <td class="wrap-cell">{{ d.material_name }}</td>
              <td>{{ d.sent_by || '—' }}</td>
              <td><span class="status-badge" :class="d.accepted ? 'status-已签发' : 'status-需更新'">{{ d.accept_status }}</span></td>
              <td>{{ d.feedback_status }}<span v-if="d.feedback_at" class="muted"> {{ d.feedback_at }}</span></td>
              <td><strong>{{ d.column_publisher || '—' }}</strong></td>
              <td class="mono">{{ d.receipt_no || '—' }}</td>
              <td class="row-actions">
                <button v-if="d.feedback_status !== '已反馈'" class="link" type="button"
                        :data-testid="`column-feedback-${d.id}`" @click="doFeedback(d)">反馈发布结果</button>
                <span v-else class="muted">已反馈</span>
              </td>
            </tr>
            <tr v-if="!(board?.column_deliveries?.length)">
              <td colspan="9" class="empty-state">栏目尚无交付记录。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 送栏弹窗 -->
    <div v-if="submitModal.open" class="modal-backdrop" data-testid="submit-modal">
      <form class="modal" @submit.prevent="confirmSubmit">
        <h3>送对外宣教栏发布 · {{ submitModal.materialName }}</h3>
        <label class="create-field">
          <span>采用的已签发评估记录（仍有效）</span>
          <select v-model="submitModal.basisId" data-testid="submit-basis">
            <option value="">按主题自动匹配已签发评估</option>
            <option v-for="t in issuedAssessments" :key="t.id" :value="String(t.id)">
              threat_assessment#{{ t.id }} v{{ versionOf(t) }} · {{ t.评估对象 }}（{{ t.威胁类别 }}）
            </option>
          </select>
        </label>
        <label class="create-field">
          <span>送栏备注</span>
          <input v-model="submitModal.note" data-testid="submit-note" placeholder="可选" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="submitModal.open = false">取消</button>
          <button class="btn primary" type="submit" data-testid="confirm-submit" :disabled="submitModal.busy">
            {{ submitModal.busy ? '提交中…' : '确认送栏' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 交接弹窗 -->
    <div v-if="handoverModal.open" class="modal-backdrop" data-testid="handover-modal">
      <form class="modal" @submit.prevent="confirmHandover">
        <h3>发起宣教发布交接 · {{ handoverModal.materialName }}</h3>
        <p class="modal-tip">交接即时生效：生效后原发布负责人「{{ handoverModal.fromOwner }}」不能再发起该稿新发布；
          接手人可凭仍有效的已签发评估继续发布并查看交接回执。</p>
        <label class="create-field">
          <span>接手负责人（乙）</span>
          <select v-model="handoverModal.toOwner" data-testid="handover-to-owner">
            <option value="">请选择接手人…</option>
            <option v-for="r in roleOptions.filter((r) => r !== handoverModal.fromOwner)" :key="r" :value="r">{{ r }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>交接说明</span>
          <input v-model="handoverModal.note" data-testid="handover-note" placeholder="可选" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="handoverModal.open = false">取消</button>
          <button class="btn primary" type="submit" data-testid="confirm-handover" :disabled="handoverModal.busy">
            {{ handoverModal.busy ? '交接中…' : '确认交接并生效' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 全链路追踪抽屉 -->
    <div v-if="trackModal.open" class="modal-backdrop" data-testid="track-modal" @click.self="trackModal.open = false">
      <div class="modal track-modal">
        <div class="track-head">
          <h3>发布链路追踪 · {{ trackModal.track?.material?.资料名称 ?? `资料 #${trackModal.materialId}` }}</h3>
          <button class="btn" type="button" data-testid="track-close" @click="trackModal.open = false">关闭</button>
        </div>
        <p v-if="trackModal.loading" class="empty-state">正在加载链路…</p>
        <template v-else-if="trackModal.track">
          <div class="track-basic">
            <span>原稿编号：<strong class="mono">{{ trackModal.track.manuscript_no }}</strong></span>
            <span>资料状态：{{ trackModal.track.material.status }}</span>
            <span>当前负责人：{{ trackModal.track.material.publish_owner || trackModal.track.material.制作人 || '—' }}</span>
            <span v-if="trackModal.track.material.复核状态">复核状态：{{ trackModal.track.material.复核状态 }}</span>
          </div>

          <h4>发布单（{{ trackModal.track.orders.length }}）</h4>
          <div v-for="o in trackModal.track.orders" :key="o.id" class="timeline-card" :data-testid="`track-order-${o.id}`">
            <div class="timeline-card-head">
              <strong class="mono">{{ o.order_no }}</strong>
              <span class="kind-tag" :class="o.source === 'handover' ? 'kind-handover' : 'kind-direct'">{{ o.source === 'handover' ? '交接续发' : '本人提交' }}</span>
              <span>{{ o.status }}</span>
              <span>办理人：<strong>{{ o.handler }}</strong></span>
              <span>依据：#{{ o.basis.assessment_id }} v{{ o.basis.version }}</span>
            </div>
            <p v-if="o.block_reason" class="block-text">未办结原因：{{ o.block_reason }}</p>
            <ul class="event-list">
              <li v-for="(e, i) in o.events" :key="i"><span class="event-at">{{ e.at }}</span> {{ e.actor }} · {{ e.action }}：{{ e.detail }}</li>
            </ul>
          </div>

          <h4>交接单（{{ trackModal.track.handovers.length }}）</h4>
          <div v-for="h in trackModal.track.handovers" :key="h.id" class="timeline-card" :data-testid="`track-handover-${h.id}`">
            <div class="timeline-card-head">
              <strong class="mono">{{ h.handover_no }}</strong><span>{{ h.from_owner }} → {{ h.to_owner }}</span>
              <span class="status-badge" :class="hoStatusClass(h.status)">{{ h.status }}</span>
            </div>
            <p v-if="h.last_block" class="block-text">最近阻断：[{{ gateLabel(h.last_block.gate) }}] {{ h.last_block.reason }}</p>
            <ul class="event-list">
              <li v-for="(e, i) in h.events" :key="i"><span class="event-at">{{ e.at }}</span> {{ e.actor }} · {{ e.action }}：{{ e.detail }}</li>
            </ul>
          </div>

          <h4>对外宣教栏交付（{{ trackModal.track.column_deliveries.length }}）</h4>
          <div v-for="d in trackModal.track.column_deliveries" :key="d.id" class="timeline-card" :data-testid="`track-delivery-${d.id}`">
            <div class="timeline-card-head">
              <strong class="mono">{{ d.delivery_no }}</strong>
              <span>看到原稿：<strong class="mono">{{ d.seen_manuscript_no }}</strong></span>
              <span>{{ d.accept_status }}／反馈：{{ d.feedback_status }}</span>
              <span>栏目发布人：{{ d.column_publisher || '—' }}</span>
            </div>
            <ul class="event-list">
              <li v-for="(e, i) in d.events" :key="i"><span class="event-at">{{ e.at }}</span> {{ e.actor }} · {{ e.action }}：{{ e.detail }}</li>
            </ul>
          </div>

          <h4>可用回执（{{ trackModal.track.receipts.length }}）</h4>
          <div v-for="r in trackModal.track.receipts" :key="r.id" class="timeline-card receipt-card" :data-testid="`track-receipt-${r.id}`">
            <div class="timeline-card-head">
              <strong class="mono">{{ r.receipt_no }}</strong>
              <span>{{ r.receipt_kind }}</span>
              <span>实际办理人：<strong>{{ r.handler }}</strong></span>
              <span>依据：threat_assessment#{{ r.basis.assessment_id }} v{{ r.basis.version }}</span>
            </div>
            <p class="muted">发布内容：{{ r.content.资料名称 }}｜{{ r.content.宣教主题 }}｜{{ r.content.目标受众 }}｜{{ r.content.资料形式 }}</p>
            <p class="muted">{{ r.message }}</p>
          </div>

          <h4>评估引用与复核（{{ trackModal.track.citations.length }}）</h4>
          <table v-if="trackModal.track.citations.length" class="data-table cite-mini">
            <thead><tr><th>签发记录</th><th>版本</th><th>采用人</th><th>复核状态</th><th>结论/备注</th></tr></thead>
            <tbody>
              <tr v-for="c in trackModal.track.citations" :key="c.id">
                <td>#{{ c.assessment_id }}</td><td>v{{ c.version }}</td><td>{{ c.adopted_by }}</td>
                <td>{{ c.review_state || '未复核' }}</td><td>{{ c.reviewer ? `${c.reviewer}：${c.review_note}` : '—' }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="empty-state">暂无评估引用记录。</p>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { availableRoles } from '@/composables/useWorkbench'
import {
  columnFeedback,
  columnIntake,
  createHandover,
  getBoard,
  getTrack,
  sendHandover,
  submitMaterial,
  takeoverHandover,
  type Board,
  type Handover,
  type MaterialRow,
  type PublishReceipt,
  type Track,
} from '@/api/education'

const props = defineProps<{ currentRole?: string }>()
const route = useRoute()

const roleOptions = availableRoles
const role = ref(props.currentRole || '张凤龙')
watch(() => props.currentRole, (val) => {
  if (val) role.value = val
})

const board = ref<Board | null>(null)
const loading = ref(false)
const loadError = ref('')
const notice = reactive({ text: '', ok: true })
const showAll = ref(false)

const intakeMaterialId = ref<number | ''>('')
const intakeNote = ref('')

const submitModal = reactive({
  open: false, busy: false, materialId: 0, materialName: '', basisId: '', note: '',
})
const handoverModal = reactive({
  open: false, busy: false, materialId: 0, materialName: '', fromOwner: '', toOwner: '', note: '',
})
const trackModal = reactive<{ open: boolean; loading: boolean; materialId: number; track: Track | null }>({
  open: false, loading: false, materialId: 0, track: null,
})

let noticeTimer: ReturnType<typeof setTimeout> | null = null
function showNotice(text: string, ok = true) {
  notice.text = text
  notice.ok = ok
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { notice.text = '' }, 9000)
}

const incomingHandovers = computed<Handover[]>(() => board.value?.incoming ?? [])

const usableReceiptCount = computed(() => (board.value?.receipts ?? []).filter((r) => r.status === '可用').length)
const columnPendingCount = computed(
  () => (board.value?.column_deliveries ?? []).filter((d) => d.accepted && d.feedback_status !== '已反馈').length,
)

const issuedAssessments = computed(() =>
  (board.value?.assessments ?? []).filter((t) => String(t.status) === '已签发')
    .sort((a, b) => Number(a.id) - Number(b.id)),
)

const filteredMaterials = computed<MaterialRow[]>(() => {
  const all = board.value?.materials ?? []
  const list = showAll.value ? all : all.filter((m) => (m.publish_owner || m.制作人 || '') === role.value)
  return [...list].sort((a, b) => Number(b.id) - Number(a.id))
})

function versionOf(t: Record<string, unknown>): number {
  const v = Number(t.version ?? 0)
  return v || (String(t.status) === '已签发' ? 1 : 0)
}

function receiptFor(mid: number): PublishReceipt | undefined {
  return (board.value?.receipts ?? []).find((r) => r.material_id === mid && r.status === '可用')
}

function blockFor(mid: number): string {
  const hs = (board.value?.handovers ?? []).filter((h) => h.material_id === mid)
  const lastBlock = [...hs].reverse().find((h) => h.last_block)?.last_block
  if (lastBlock) return `交接阻断[${gateLabel(lastBlock.gate)}]：${lastBlock.reason}`
  const order = (board.value?.orders ?? []).filter((o) => o.material_id === mid).pop()
  if (order && order.block_reason) return `原操作未办结：${order.block_reason}`
  const delivery = (board.value?.column_deliveries ?? []).filter((d) => d.material_id === mid).pop()
  if (delivery && !delivery.accepted) return `栏目未收下（${delivery.accept_status}）：${delivery.note || '栏目未受理'}`
  return ''
}

function gateLabel(gate: string): string {
  const map: Record<string, string> = {
    column_already_accepted: '栏目已收件·禁止重复送出',
    assessment_needs_update: '支撑评估需更新',
    assessment_invalid: '评估依据无效',
    receipt_exists: '已有可用回执',
    owner_mismatch: '交接人不匹配',
  }
  return map[gate] || gate
}

function hoStatusClass(status: string): string {
  if (status === '已办结') return 'status-已发布'
  if (status === '已接手') return 'status-已签发'
  return 'status-待评估'
}

function materialStatusClass(status: string): string {
  if (status === '已发布') return 'status-已发布'
  if (status === '发布中') return 'status-发布中'
  if (status === '已下架') return 'status-需更新'
  if (status === '待更新') return 'status-需更新'
  return 'status-待评估'
}

async function reload() {
  loading.value = true
  loadError.value = ''
  try {
    board.value = await getBoard(role.value)
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '交接台数据读取失败'
  } finally {
    loading.value = false
  }
}

watch(role, () => { void reload() })

function openSubmit(m: MaterialRow) {
  submitModal.open = true
  submitModal.materialId = m.id
  submitModal.materialName = m.资料名称
  submitModal.basisId = m.采用评估编号 && String(m.采用评估编号) !== '0' ? String(m.采用评估编号) : ''
  submitModal.note = ''
}

async function confirmSubmit() {
  submitModal.busy = true
  try {
    const res = await submitMaterial(submitModal.materialId, {
      operator: role.value,
      basis_assessment_id: submitModal.basisId || null,
      note: submitModal.note,
    })
    if (!res.ok) {
      showNotice(res.message, false)
      return
    }
    submitModal.open = false
    showNotice(res.message, true)
    await reload()
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '送栏失败', false)
  } finally {
    submitModal.busy = false
  }
}

function openHandover(m: MaterialRow) {
  handoverModal.open = true
  handoverModal.materialId = m.id
  handoverModal.materialName = m.资料名称
  handoverModal.fromOwner = m.publish_owner || m.制作人 || role.value
  handoverModal.toOwner = ''
  handoverModal.note = ''
}

async function confirmHandover() {
  if (!handoverModal.toOwner) {
    showNotice('请选择接手负责人（乙）', false)
    return
  }
  handoverModal.busy = true
  try {
    const res = await createHandover({
      material_id: handoverModal.materialId,
      from_owner: handoverModal.fromOwner,
      to_owner: handoverModal.toOwner,
      note: handoverModal.note,
      operator: role.value,
    })
    if (!res.ok) {
      showNotice(res.message, false)
      return
    }
    handoverModal.open = false
    showNotice(res.message, true)
    await reload()
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '交接失败', false)
  } finally {
    handoverModal.busy = false
  }
}

async function doTakeover(h: Handover) {
  try {
    const res = await takeoverHandover(h.id, role.value)
    showNotice(res.message, res.ok)
    await reload()
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '接手失败', false)
  }
}

async function doSend(h: Handover) {
  try {
    const res = await sendHandover(h.id, role.value)
    showNotice(res.message, res.ok)
    await reload()
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '发出失败', false)
  }
}

async function doIntake(accepted: boolean) {
  if (!intakeMaterialId.value) {
    showNotice('请先选择栏目收件的资料', false)
    return
  }
  try {
    const res = await columnIntake({
      material_id: Number(intakeMaterialId.value),
      accepted,
      note: intakeNote.value,
    })
    showNotice(res.message, res.ok)
    if (res.ok) intakeNote.value = ''
    await reload()
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '栏目登记失败', false)
  }
}

async function doFeedback(d: { id: number }) {
  try {
    const res = await columnFeedback(d.id, { result: 'published', operator: role.value })
    showNotice(res.message, res.ok)
    await reload()
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '反馈失败', false)
  }
}

async function openTrack(materialId: number) {
  trackModal.open = true
  trackModal.loading = true
  trackModal.materialId = materialId
  trackModal.track = null
  try {
    trackModal.track = await getTrack(materialId)
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '追踪数据读取失败', false)
  } finally {
    trackModal.loading = false
  }
}

onMounted(async () => {
  await reload()
  const material = route.query.material
  if (material && /^\d+$/.test(String(material))) {
    await openTrack(Number(material))
  }
})
</script>

<style scoped>
.handover-page { display: block; }
.page-link { margin-left: 14px; color: #175849; font-size: 13px; text-decoration: underline; }
.role-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #50665e; }
.role-select { padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 14px; min-width: 150px; }
.flow-notice { padding: 10px 14px; border-radius: 10px; font-size: 13px; line-height: 1.6; margin: 8px 0 14px; }
.notice-ok { background: #dcfce7; color: #166534; border: 1px solid #86d5a6; }
.notice-err { background: #fee2e2; color: #991b1b; border: 1px solid #f3a8a8; }
.panel {
  background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 12px;
  padding: 16px 18px; margin: 16px 0;
}
.panel-title { margin: 0 0 6px; font-size: 17px; color: #163e32; }
.panel-hint { margin: 0 0 12px; color: #50665e; font-size: 13px; line-height: 1.6; }
.panel-head-row { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.check-field { font-size: 13px; color: #50665e; display: flex; gap: 6px; align-items: center; white-space: nowrap; }
.handover-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 12px; }
.handover-card { border: 1px solid #cfdbd5; border-radius: 10px; padding: 14px; background: #fbfdfb; display: flex; flex-direction: column; gap: 8px; }
.handover-card.card-blocked { border-color: #f0a868; background: #fffaf3; }
.card-top { display: flex; justify-content: space-between; align-items: center; }
.ho-no { font-family: 'IBM Plex Mono', monospace; font-weight: 700; color: #175849; }
.card-title { margin: 0; font-size: 15px; color: #192e27; }
.card-meta { margin: 0; display: grid; grid-template-columns: 1fr; gap: 4px; font-size: 12.5px; }
.card-meta dt { color: #64748b; display: inline; }
.card-meta dd { margin: 0; display: inline; }
.card-meta div { display: flex; gap: 6px; }
.mono { font-family: 'IBM Plex Mono', ui-monospace, monospace; font-size: 12px; }
.strong { font-weight: 700; }
.block-box { background: #fef3c7; border: 1px solid #f0d28a; color: #7c4a03; border-radius: 8px; padding: 8px 10px; font-size: 12.5px; line-height: 1.6; }
.card-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: auto; }
.card-actions .btn { min-height: 34px; padding: 5px 12px; font-size: 13px; }
.receipt-link { color: #166534; font-weight: 600; }
.status-badge { display: inline-block; padding: 2px 9px; border-radius: 10px; font-size: 12px; font-weight: 500; white-space: nowrap; }
.status-badge.status-已发布, .status-badge.status-已签发 { background: #dcfce7; color: #166534; }
.status-badge.status-待评估 { background: #fef3c7; color: #92400e; }
.status-badge.status-发布中 { background: #dbeafe; color: #1e40af; }
.status-badge.status-需更新 { background: #fee2e2; color: #991b1b; }
.kind-tag { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; white-space: nowrap; }
.kind-handover { background: #e0e7ff; color: #3730a3; }
.kind-direct { background: #e6ede7; color: #175849; }
.wrap-cell { min-width: 14em; }
.reason-cell { max-width: 26em; font-size: 12.5px; line-height: 1.5; }
.receipt-chip { color: #166534; font-weight: 600; }
.block-text { color: #b45309; font-size: 12.5px; line-height: 1.5; }
.muted { color: #94a3b8; }
.owner-now { color: #1f6feb; font-size: 12px; }
.nowrap { white-space: nowrap; }
.content-snap { max-width: 22em; font-size: 12px; color: #50665e; }
.intake-form { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; background: #f6f8f5; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px; margin-bottom: 14px; }
.intake-form .filter-item.grow { flex: 1; min-width: 220px; }
.intake-form select, .intake-form input { padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; width: 100%; }
.warn-btn { border-color: #e0a458; color: #9a4b08; background: #fff7ed; }
.modal-tip { font-size: 13px; color: #50665e; line-height: 1.7; background: #f6f8f5; border-radius: 8px; padding: 10px; }
.track-modal { width: min(860px, 100%); }
.track-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.track-head h3 { margin: 0; }
.track-basic { display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; color: #344e40; background: #f6f8f5; border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
.track-modal h4 { margin: 16px 0 8px; font-size: 15px; color: #163e32; }
.timeline-card { border: 1px solid #d8dee6; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; background: #fcfdfc; }
.timeline-card-head { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 13px; margin-bottom: 6px; }
.event-list { margin: 6px 0 0; padding-left: 0; list-style: none; }
.event-list li { font-size: 12.5px; color: #475569; line-height: 1.7; border-top: 1px dashed #e5e7eb; padding: 2px 0; }
.event-at { font-family: 'IBM Plex Mono', monospace; color: #94a3b8; margin-right: 6px; }
.receipt-card { border-color: #86d5a6; background: #f4fdf7; }
.cite-mini { margin-bottom: 8px; }
@media (max-width: 720px) {
  .handover-grid { grid-template-columns: 1fr; }
  .page-head { flex-direction: column; }
}
</style>
