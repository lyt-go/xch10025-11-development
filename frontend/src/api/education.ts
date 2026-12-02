/** 宣教发布交接工作流接口封装：交接单、发布单、栏目交付、回执、评估引用复核。 */
import { request } from './client'

export interface FlowEvent {
  at: string
  actor: string
  action: string
  detail: string
}

export interface BasisSnapshot {
  assessment_id: number
  assessment_ref?: string
  version: number
  评估对象?: string
  威胁类别?: string
  威胁程度?: string
  评估人?: string
  评估日期?: string
  status?: string
  [key: string]: unknown
}

export interface PublishOrder {
  id: number
  order_no: string
  material_id: number
  manuscript_no: string
  material_name: string
  round: number
  source: 'direct' | 'handover' | string
  handover_id: number | null
  parent_order_id: number | null
  handler: string
  handler_role: string
  basis: BasisSnapshot
  content: Record<string, string>
  status: string
  block_reason: string
  column_delivery_id: number | null
  receipt_id: number | null
  note?: string
  created_at: string
  updated_at: string
  events: FlowEvent[]
}

export interface HandoverBlock {
  at: string
  gate: string
  reason: string
}

export interface Handover {
  id: number
  handover_no: string
  material_id: number
  manuscript_no: string
  material_name: string
  from_owner: string
  to_owner: string
  note: string
  status: string
  created_at: string
  effective_at: string
  accepted_at: string | null
  completed_at: string | null
  receipt_id: number | null
  current_order_id: number | null
  last_block: HandoverBlock | null
  attempts: Array<Record<string, unknown>>
  events: FlowEvent[]
  material?: MaterialSummary | null
  latest_order?: PublishOrder | null
  receipt?: PublishReceipt | null
}

export interface ColumnDelivery {
  id: number
  delivery_no: string
  channel: string
  material_id: number
  manuscript_no: string
  seen_manuscript_no: string
  material_name: string
  order_id: number | null
  receipt_id: number | null
  content_snapshot: Record<string, string>
  sent_by: string
  editor: string
  accepted: boolean
  accept_status: string
  accepted_at: string
  feedback_status: string
  feedback_at: string | null
  column_publisher: string
  published_at: string | null
  receipt_no: string
  note: string
  events: FlowEvent[]
}

export interface PublishReceipt {
  id: number
  receipt_no: string
  receipt_kind: string
  status: string
  material_id: number
  manuscript_no: string
  material_name: string
  order_id: number
  handover_id: number | null
  handler: string
  handler_role: string
  source: string
  channel: string
  column_delivery_id: number | null
  column_delivery_no: string
  basis: BasisSnapshot
  content: Record<string, string>
  created_at: string
  confirmed_at: string
  message: string
}

export interface Citation {
  id: number
  assessment_id: number
  version: number
  material_id: number
  manuscript_no: string
  material_name: string
  adopted_by: string
  adopted_at: string
  order_id: number | null
  receipt_id: number | null
  review_state: string
  review_id: number | null
  reviewer: string
  review_note: string
  reviewed_at: string
  material?: MaterialSummary | null
  reviews?: ReviewRecord[]
}

export interface ReviewRecord {
  id: number
  review_no: string
  assessment_id: number
  assessment_version: number
  material_id: number
  manuscript_no: string
  material_name: string
  conclusion: string
  reviewer: string
  note: string
  trigger: string
  created_at: string
  batch_no?: string
}

export interface MaterialSummary {
  id: number
  资料名称: string
  宣教主题: string
  目标受众?: string
  status: string
  原稿编号?: string
  publish_owner?: string
  制作人?: string
  复核状态?: string
  发布办理人?: string
  [key: string]: unknown
}

export type MaterialRow = MaterialSummary & {
  资料形式?: string
  发布日期?: string
  使用次数?: string | number
  采用评估编号?: string
  采用版本?: number
  publish_state?: string
  receipt_id?: number | null
  handover_id?: number | null
  handover_no?: string
  abnormal?: boolean
  pending?: boolean
}

export interface AssessmentCorrection {
  batch_no: string
  at?: string
  actor?: string
  version?: number
  note?: string
}

export interface AssessmentSummary {
  id: number
  status: string
  version: number
  评估对象?: string
  威胁类别?: string
  威胁程度?: string
  评估人?: string
  评估日期?: string
  corrections?: AssessmentCorrection[]
  events?: FlowEvent[]
  [key: string]: unknown
}

export interface Board {
  role: string
  handovers: Handover[]
  incoming: Handover[]
  orders: PublishOrder[]
  receipts: PublishReceipt[]
  column_deliveries: ColumnDelivery[]
  materials: MaterialRow[]
  assessments: AssessmentSummary[]
  citations: Citation[]
  reviews: ReviewRecord[]
}

export interface Track {
  material: MaterialRow
  manuscript_no: string
  orders: PublishOrder[]
  handovers: Handover[]
  column_deliveries: ColumnDelivery[]
  receipts: PublishReceipt[]
  citations: Citation[]
  reviews: ReviewRecord[]
  handover: Handover | null
}

export interface Adoptions {
  assessment: AssessmentSummary
  assessment_row: Record<string, unknown>
  adoptions: Citation[]
  reviews: ReviewRecord[]
}

export interface FlowResult<T = Record<string, unknown>> {
  ok: boolean
  message: string
  [key: string]: unknown
}

async function post<T = FlowResult>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`接口返回 ${response.status}，操作未完成`)
  return (await response.json()) as T
}

async function get<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据读取失败`)
  return (await response.json()) as T
}

export function getBoard(role = ''): Promise<Board> {
  const query = role ? `?role=${encodeURIComponent(role)}` : ''
  return get<Board>(`/api/education/board${query}`)
}

export function createHandover(body: {
  material_id: number
  from_owner?: string
  to_owner: string
  note?: string
  operator?: string
}): Promise<FlowResult<{ handover: Handover; material: MaterialRow }>> {
  return post('/api/education/handovers', body)
}

export function takeoverHandover(handoverId: number, operator = ''): Promise<FlowResult> {
  return post(`/api/education/handovers/${handoverId}/takeover`, { operator })
}

export function sendHandover(handoverId: number, operator = ''): Promise<FlowResult> {
  return post(`/api/education/handovers/${handoverId}/send`, { operator })
}

export function submitMaterial(
  materialId: number,
  body: { operator?: string; basis_assessment_id?: number | string | null; note?: string },
): Promise<FlowResult<{ order: PublishOrder; material: MaterialRow; manuscript_no: string }>> {
  return post(`/api/education/materials/${materialId}/submit`, body)
}

export function getTrack(materialId: number): Promise<Track> {
  return get<Track>(`/api/education/materials/${materialId}/track`)
}

export function columnIntake(body: {
  material_id?: number
  manuscript_no?: string
  order_id?: number | null
  accepted: boolean
  accept_status?: string
  note?: string
  editor?: string
  seen_manuscript_no?: string
}): Promise<FlowResult<{ delivery: ColumnDelivery; material: MaterialRow; order?: PublishOrder }>> {
  return post('/api/education/column/intake', body)
}

export function columnFeedback(
  deliveryId: number,
  body: { result?: string; column_publisher?: string; note?: string; operator?: string },
): Promise<FlowResult<{ receipt?: PublishReceipt; delivery: ColumnDelivery; material?: MaterialRow; handover?: Handover | null }>> {
  return post(`/api/education/column/deliveries/${deliveryId}/feedback`, body)
}

export function getAdoptions(assessmentId: number): Promise<Adoptions> {
  return get<Adoptions>(`/api/education/threats/${assessmentId}/adoptions`)
}

export function registerReview(
  assessmentId: number,
  body: { material_id: number; conclusion: '需复核' | '可维持'; reviewer?: string; note?: string },
): Promise<FlowResult<{ review: ReviewRecord; citation: Citation; material: MaterialRow }>> {
  return post(`/api/education/threats/${assessmentId}/reviews`, body)
}

export function acceptCorrection(
  assessmentId: number,
  body: { operator?: string; note?: string },
): Promise<FlowResult<{ correction: { batch_no: string }; swept: Array<Record<string, unknown>> }>> {
  return post(`/api/education/threats/${assessmentId}/correction`, body)
}
