import { http, post } from './http'

/** 与 docs/api/ai-service.yaml 的 sourceSpan 对应：[start, end) */
export interface Span {
  start: number
  end: number
}

export interface Education {
  school?: string | null
  degree?: string | null
  major?: string | null
  period?: string | null
  sourceSpan?: Span | null
}

export interface ProjectItem {
  name?: string | null
  role?: string | null
  stack?: string[]
  highlights?: string[]
  sourceSpan?: Span | null
}

export interface WorkItem {
  company?: string | null
  title?: string | null
  period?: string | null
  highlights?: string[]
  sourceSpan?: Span | null
}

export interface MaskInfo {
  hits?: Record<string, number>
  total?: number
  residuals?: string[]
  clean?: boolean
}

export interface OcrStats {
  blockCount?: number
  suspiciousCount?: number
  avgConfidence?: number
  minConfidence?: number
  lowConfidenceRatio?: number
}

export interface ResumeView {
  resumeId: number
  status: string
  originalName: string
  pipeline: string
  pages?: number | null
  text: string
  warnings?: string[]
  mask?: MaskInfo | null
  ocr?: OcrStats | null
  name?: string | null
  contact?: string | null
  educations?: Education[]
  skills?: string[]
  projects?: ProjectItem[]
  works?: WorkItem[]
}

export interface Competency {
  name: string
  rawWeight?: number
  weight?: number
  focus?: string | null
  expectedLevel?: number
}

export interface JobView {
  jobId: number
  jobName: string
  dutySummary?: string | null
  scene?: string | null
  competencies: Competency[]
  pitfalls?: string[]
  warnings?: string[]
}

export interface Coverage {
  competency: string
  level: 'none' | 'partial' | 'good'
  reason?: string
}

export interface MatchView {
  matchId: number
  resumeId: number
  jobId: number
  score: number
  coverage: Coverage[]
  gaps: string[]
  reason?: string
}

const LAST_RESUME_KEY = 'lastResumeId'
const LAST_JOB_KEY = 'lastJobId'

export function rememberResumeId(id: number): void {
  localStorage.setItem(LAST_RESUME_KEY, String(id))
}

export function lastResumeId(): number | null {
  const raw = localStorage.getItem(LAST_RESUME_KEY)
  const parsed = raw ? Number(raw) : NaN
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null
}

export function rememberJobId(id: number): void {
  localStorage.setItem(LAST_JOB_KEY, String(id))
}

export function lastJobId(): number | null {
  const raw = localStorage.getItem(LAST_JOB_KEY)
  const parsed = raw ? Number(raw) : NaN
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null
}

/** 上传简历。用 FormData 让浏览器自己带 boundary，不要手写 Content-Type。 */
export async function uploadResume(file: File): Promise<ResumeView> {
  const form = new FormData()
  form.append('file', file)
  const data = await http.post('/v1/resume/upload', form)
  const view = data as unknown as ResumeView
  rememberResumeId(view.resumeId)
  return view
}

export function getResumeProfile(resumeId: number): Promise<ResumeView> {
  return http.get(`/v1/resume/${resumeId}/profile`) as unknown as Promise<ResumeView>
}

export function createJob(jdText: string, scene = 'screening'): Promise<JobView> {
  return post<JobView>('/v1/job', { jdText, scene }).then((view) => {
    rememberJobId(view.jobId)
    return view
  })
}

export function getJob(jobId: number): Promise<JobView> {
  return http.get(`/v1/job/${jobId}`) as unknown as Promise<JobView>
}

export function matchResume(resumeId: number, jobId: number): Promise<MatchView> {
  return post<MatchView>('/v1/match', { resumeId, jobId })
}

export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}
