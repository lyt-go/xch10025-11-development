<template>
  <section class="ta-panel" data-testid="threat-adoptions-panel">
    <header class="ta-head">
      <div>
        <h3>签发记录实际引用与复核</h3>
        <p class="ta-desc">
          这里核对每份威胁评估签发记录被哪些宣教资料、哪个版本实际采用；评估员可关联资料并登记
          <strong>需复核</strong> 或 <strong>可维持</strong>。受理更正只会把采用该版本的资料纳入复核。
        </p>
      </div>
      <div class="ta-head-actions">
        <input v-model="correctionNote" class="ta-note-input" placeholder="受理更正说明（可选）" data-testid="correction-note" />
        <button class="btn" type="button" @click="loadAll">刷新引用</button>
      </div>
    </header>

    <p v-if="notice" class="ta-notice" :class="noticeOk ? 'ok' : 'err'" data-testid="ta-notice">{{ notice }}</p>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>评估#</th>
            <th>评估对象</th>
            <th>威胁类别</th>
            <th>状态</th>
            <th>签发版本</th>
            <th>评估人</th>
            <th>实际引用资料</th>
            <th>核对/复核操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="ta in assessments" :key="ta.id">
            <tr :data-testid="`threat-row-${ta.id}`">
              <td>#{{ ta.id }}</td>
              <td>{{ ta.评估对象 }}</td>
              <td>{{ ta.威胁类别 }}</td>
              <td><span class="status-badge" :class="`status-${String(ta.status).replace(/\s/g, '-')}`">{{ ta.status }}</span></td>
              <td>v{{ versionOf(ta) }}</td>
              <td>{{ ta.评估人 || '—' }}</td>
              <td>
                <button class="link" type="button" :data-testid="`threat-adoptions-btn-${ta.id}`"
                        @click="toggleAdoptions(ta.id)">
                  {{ expanded[ta.id] ? '收起引用' : `核对引用（${adoptionCount(ta.id)}）` }}
                </button>
              </td>
              <td class="ta-actions-cell">
                <button class="btn small" type="button" :data-testid="`correction-${ta.id}`"
                        @click="doCorrection(ta.id)">受理更正</button>
                <button v-if="ta.status === '需更新' || ta.status === '评估中'" class="btn small primary"
                        type="button" :data-testid="`reissue-${ta.id}`" @click="doReissue(ta)">
                  重新签发
                </button>
              </td>
            </tr>
            <tr v-if="expanded[ta.id]" class="ta-adoption-row">
              <td colspan="8">
                <div v-if="loadingId === ta.id" class="ta-loading">正在读取实际引用…</div>
                <div v-else-if="adoptionData[ta.id]" class="ta-adoption-box" :data-testid="`threat-adoptions-${ta.id}`">
                  <p class="ta-version-line">
                    签发记录 <strong>threat_assessment#{{ ta.id }}</strong>
                    （当前版本 v{{ adoptionData[ta.id].assessment.version }}，状态「{{ adoptionData[ta.id].assessment.status }}」）
                    <template v-if="adoptionData[ta.id].assessment.corrections?.length">
                      ；更正批次：
                      <span v-for="c in adoptionData[ta.id].assessment.corrections" :key="c.batch_no" class="corr-tag">{{ c.batch_no }}</span>
                    </template>
                  </p>
                  <table v-if="adoptionData[ta.id].adoptions.length" class="data-table cite-table">
                    <thead>
                      <tr>
                        <th>宣教资料</th><th>原稿编号</th><th>采用版本</th><th>采用办理人</th>
                        <th>复核状态</th><th>复核结论/备注</th><th>登记结论</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="c in adoptionData[ta.id].adoptions" :key="c.id"
                          :data-testid="`adoption-${ta.id}-${c.material_id}`">
                        <td>{{ c.material?.资料名称 || c.material_name }}
                          <span class="muted">（{{ c.material?.status || '—' }}）</span>
                        </td>
                        <td class="mono">{{ c.manuscript_no }}</td>
                        <td><strong>v{{ c.version }}</strong></td>
                        <td>{{ c.adopted_by || c.material?.publish_owner || '—' }}</td>
                        <td>
                          <span class="review-badge" :class="reviewClass(c.review_state)">{{ c.review_state || '未复核' }}</span>
                        </td>
                        <td>
                          <input v-model="reviewNotes[`${ta.id}-${c.material_id}`]" class="ta-note-input"
                                 :placeholder="c.review_note || '复核备注（可选）'"
                                 :data-testid="`review-note-${ta.id}-${c.material_id}`" />
                        </td>
                        <td class="ta-review-btns">
                          <button class="btn small warn" type="button"
                                  :data-testid="`review-need-${ta.id}-${c.material_id}`"
                                  @click="doReview(ta.id, c.material_id, '需复核')">登记需复核</button>
                          <button class="btn small ok" type="button"
                                  :data-testid="`review-keep-${ta.id}-${c.material_id}`"
                                  @click="doReview(ta.id, c.material_id, '可维持')">登记可维持</button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  <p v-else class="empty-state">这份签发记录还没有被宣教资料实际引用。</p>
                </div>
                <p v-else class="ta-loading">点击「核对引用」加载…</p>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import { listEntries, runAction } from '@/api/backend-service'
import { acceptCorrection, getAdoptions, registerReview, type Adoptions } from '@/api/education'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ role?: string }>()

const assessments = ref<EntryRow[]>([])
const expanded = reactive<Record<number, boolean>>({})
const adoptionData = reactive<Record<number, Adoptions>>({})
const loadingId = ref<number | null>(null)
const reviewNotes = reactive<Record<string, string>>({})
const correctionNote = ref('')
const notice = ref('')
const noticeOk = ref(true)

function versionOf(ta: EntryRow): number {
  const v = Number(ta.version ?? 0)
  return v || (ta.status === '已签发' ? 1 : 0)
}

function adoptionCount(id: number): number {
  return adoptionData[id]?.adoptions.length ?? 0
}

function reviewClass(state: string): string {
  if (state === '需复核') return 'review-need'
  if (state === '可维持') return 'review-keep'
  if (state === '待复核') return 'review-pending'
  return 'review-none'
}

function showNotice(text: string, ok = true) {
  notice.value = text
  noticeOk.value = ok
  if (!ok) console.warn(text)
}

async function loadAll() {
  try {
    const page = await listEntries('threat_assessment')
    assessments.value = [...page.items].sort((a, b) => Number(a.id) - Number(b.id))
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '威胁评估读取失败', false)
  }
}

async function toggleAdoptions(id: number) {
  expanded[id] = !expanded[id]
  if (expanded[id] && !adoptionData[id]) await loadAdoptions(id)
}

async function loadAdoptions(id: number) {
  loadingId.value = id
  try {
    adoptionData[id] = await getAdoptions(id)
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '引用读取失败', false)
  } finally {
    loadingId.value = null
  }
}

async function doReview(aid: number, mid: number, conclusion: '需复核' | '可维持') {
  const key = `${aid}-${mid}`
  try {
    const res = await registerReview(aid, {
      material_id: mid,
      conclusion,
      reviewer: props.role || '',
      note: reviewNotes[key] || '',
    })
    if (!res.ok) throw new Error(res.message)
    showNotice(`已登记「${conclusion}」：${res.message}`, true)
    await loadAdoptions(aid)
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '复核登记失败', false)
  }
}

async function doCorrection(aid: number) {
  try {
    const res = await acceptCorrection(aid, { operator: props.role || '', note: correctionNote.value })
    if (!res.ok) throw new Error(res.message)
    showNotice(res.message, true)
    correctionNote.value = ''
    await loadAll()
    if (expanded[aid]) await loadAdoptions(aid)
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '受理更正失败', false)
  }
}

async function doReissue(ta: EntryRow) {
  try {
    const res = await runAction('threat_assessment', Number(ta.id), '签发报告', { operator: props.role || '' })
    if (!res.ok) throw new Error(res.message)
    showNotice(res.message, true)
    await loadAll()
    if (expanded[Number(ta.id)]) await loadAdoptions(Number(ta.id))
  } catch (e) {
    showNotice(e instanceof Error ? e.message : '重新签发失败', false)
  }
}

onMounted(loadAll)
defineExpose({ reload: loadAll })
</script>

<style scoped>
.ta-panel {
  margin: 18px 0 28px;
  background: #fff;
  border: 1px solid var(--border, #cfdbd5);
  border-radius: 12px;
  padding: 16px;
}
.ta-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.ta-head h3 { margin: 0 0 6px; font-size: 18px; color: #163e32; }
.ta-desc { margin: 0; color: #50665e; font-size: 13px; max-width: 760px; line-height: 1.6; }
.ta-head-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.ta-note-input {
  border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 10px; font-size: 13px; min-width: 180px;
}
.ta-notice { margin: 12px 0 0; padding: 8px 12px; border-radius: 8px; font-size: 13px; }
.ta-notice.ok { background: #dcfce7; color: #166534; }
.ta-notice.err { background: #fee2e2; color: #991b1b; }
.ta-panel .table-scroll { margin-top: 12px; }
.btn.small { min-height: 32px; padding: 4px 10px; font-size: 12px; }
.btn.warn { border-color: #f0a868; color: #9a4b08; background: #fff7ed; }
.btn.ok { border-color: #7fc99a; color: #166534; background: #f0fdf4; }
.ta-actions-cell { display: flex; gap: 6px; flex-wrap: wrap; }
.ta-adoption-row td { background: #f8faf8; }
.ta-adoption-box { padding: 8px 4px; }
.ta-version-line { font-size: 13px; color: #344e40; margin: 4px 0 10px; }
.corr-tag {
  display: inline-block; background: #fef3c7; color: #92400e; border-radius: 10px;
  padding: 1px 8px; font-size: 11px; margin: 0 2px;
}
.cite-table { margin-top: 6px; }
.cite-table td { min-width: 6em; }
.muted { color: #94a3b8; font-size: 12px; }
.mono { font-family: 'IBM Plex Mono', monospace; font-size: 12px; }
.ta-review-btns { display: flex; gap: 6px; flex-wrap: wrap; }
.review-badge { display: inline-block; padding: 2px 9px; border-radius: 10px; font-size: 12px; font-weight: 500; white-space: nowrap; }
.review-none { background: #f1f5f9; color: #64748b; }
.review-pending { background: #fef3c7; color: #92400e; }
.review-need { background: #fee2e2; color: #991b1b; }
.review-keep { background: #dcfce7; color: #166534; }
.ta-loading { padding: 14px; color: #64748b; font-size: 13px; }
.status-badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 500; }
.status-badge.status-已签发 { background: #dcfce7; color: #166534; }
.status-badge.status-需更新 { background: #fee2e2; color: #991b1b; }
.status-badge.status-评估中 { background: #dbeafe; color: #1e40af; }
.status-badge.status-待评估 { background: #fef3c7; color: #92400e; }
</style>
