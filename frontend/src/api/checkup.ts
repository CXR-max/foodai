// 体检报告与个人分析：日程页小卡 + /m/analysis 详情页共用
import { get, post, del } from './http'

export interface CheckupField {
  key: string
  name: string
  unit: string
  value: number
  value_text: string
  ref_text: string
  status: 'normal' | 'high' | 'low'
  high_bad: boolean
}

export interface CheckupGroup {
  key: string
  name: string
  items: CheckupField[]
}

export interface CheckupReport {
  id: number
  check_date: string
  source: 'manual' | 'photo' | 'pdf'
  hospital?: string | null
  note?: string | null
  file_path?: string | null
  metric_count: number
  attention_count: number
}

export interface AnalysisSection {
  text: string
  chips: string[]
}

export interface CompareRow {
  key: string
  name: string
  unit: string
  baseline: string | null
  now: string | null
  delta: string | null
  delta_raw: number | null
  status: 'normal' | 'high' | 'low'
}

export interface PriorityItem {
  key: string
  rank: number
  name: string
  value_text: string
  unit: string
  status: 'high' | 'low'
  chip: string
  affects_plan: boolean
  action: string
  note: string
  group: string
}

export interface TrendPoint {
  date: string
  value: number
}

export interface TrendSeries {
  key: string
  name: string
  unit: string
  decimals: number
  ref: [number, number] | null
  ref_text: string
  points: TrendPoint[]
  first: number
  last: number
  min: number
  max: number
  delta: number
  direction: 'up' | 'down' | 'flat'
}

export interface Recheck {
  has_plan: boolean
  due_date?: string
  basis_date?: string
  cycle_months?: number
  days_left?: number
  overdue?: boolean
  items?: string[]
  tip?: string
  note?: string
}

export interface CheckupAnalysis {
  has_report: boolean
  type: string | null
  headline: string
  chips: string[]
  report: CheckupReport | null
  reports: CheckupReport[]
  groups: CheckupGroup[]
  metric_count: number
  attention_count: number
  baseline_date?: string
  sections: {
    now?: AnalysisSection
    cause?: AnalysisSection
    forecast?: AnalysisSection
    actions?: AnalysisSection
  }
  compare: CompareRow[]
  priority: { items: PriorityItem[]; note: string; attention_count: number }
  trend: { series: TrendSeries[]; report_count: number }
  recheck: Recheck
  diet_summary: string
  profile: { height_cm: number | null; weight_kg: number | null; gender: string | null }
}

export interface CatalogField {
  key: string
  name: string
  unit: string
  decimals: number
  ref_text: string
}

export const getAnalysis = () => get<CheckupAnalysis>('/checkups/analysis')

export const getCatalog = () =>
  get<{ groups: { key: string; name: string; items: CatalogField[] }[] }>('/checkups/catalog')

export const listCheckups = () =>
  get<{ items: (CheckupReport & { groups: CheckupGroup[] })[] }>('/checkups')

export const saveCheckup = (data: {
  check_date?: string
  source?: 'manual' | 'photo' | 'pdf'
  hospital?: string
  file_path?: string
  note?: string
  metrics: Record<string, number | string | null>
}) => post<CheckupReport>('/checkups', data)

export const deleteCheckup = (id: number) => del<{ ok: boolean }>(`/checkups/${id}`)

// ---------------- 体检 → 方案，改了什么 ----------------
export interface DietChange {
  date?: string | null
  meal_label?: string
  meal_type?: string
  old?: string
  new?: string
  delta_kcal?: number
  hits?: string[]
  reasons?: string[]
}

export interface PlanImpact {
  status: 'none' | 'clean' | 'pending' | 'applied'
  headline: string
  summary: string
  rules: {
    key: string
    metric: string
    value: string
    text: string
    advice: string
    reason: string
    level: string
  }[]
  water_add_ml: number
  plan: { id: number; title: string; start_date: string | null } | null
  changes: DietChange[]
  change_count: number
  unresolved_count: number
  applied_at?: string | null
  can_apply: boolean
  can_revert: boolean
}

export const getPlanImpact = () => get<PlanImpact>('/checkups/plan-impact')

export const applyPlanImpact = () =>
  post<{ ok: boolean; message?: string; summary?: string; changes?: DietChange[] }>(
    '/checkups/plan-impact/apply',
  )

export const revertPlanImpact = () =>
  post<{ ok: boolean; message?: string }>('/checkups/plan-impact/revert')

/** 拍照 / PDF 上传后由后端识别，返回预填结果（用户核对后才入库） */
export interface ScanItem {
  key: string
  name: string
  value: number
  unit: string
  raw_name: string
  raw_value: number
  raw_unit: string
  converted: boolean
  convert_note: string
}

export interface ScanResult {
  is_report: boolean
  report_date: string
  hospital: string
  file_path: string
  filename: string
  source: 'photo' | 'pdf'
  items: ScanItem[]
  unmatched: { name: string; value: number; unit: string }[]
  warnings: string[]
  metric_count: number
}

export const scanCheckup = (file: File) => {
  const fd = new FormData()
  fd.append('file', file)
  // 视觉识别单页 10~20 秒，扫描版 PDF 两页更久，单独放宽超时
  return post<ScanResult>('/checkups/scan', fd, { timeout: 120000 })
}
