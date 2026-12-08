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

// ------------------------------------------------------------ 面试会话（阶段三）

export interface InterviewQuestion {
  id?: number | null
  code?: string | null
  stem: string
  level?: string | null
  competency?: string | null
  keyPoints?: string[]
  scoringFocus?: string | null
  suggestedSeconds?: number | null
}

export interface InterviewStartView {
  sessionId: number
  state: string
  totalQuestions: number
  currentIndex: number
  question?: InterviewQuestion | null
  scene?: string
  warnings?: string[]
}

export interface InterviewSessionView {
  sessionId: number
  state: string
  answeredCount: number
  totalQuestions: number
  currentIndex: number
  followupDepth: number
  question?: InterviewQuestion | null
  completed: boolean
  pendingFollowup?: string | null
}

export interface InterviewAnswerOutcome {
  sessionId: number
  state: string
  followup: boolean
  followupType?: string | null
  followupQuestion?: string | null
  answerQuality?: number | null
  signals?: string[]
  stopReason?: string | null
  nextQuestion?: InterviewQuestion | null
  completed: boolean
  skipped?: boolean
}

const LAST_SESSION_KEY = 'lastSessionId'

export function rememberSessionId(id: number): void {
  localStorage.setItem(LAST_SESSION_KEY, String(id))
}

export function lastSessionId(): number | null {
  const raw = localStorage.getItem(LAST_SESSION_KEY)
  const parsed = raw ? Number(raw) : NaN
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null
}

export function startInterview(
  resumeId: number,
  jobId: number,
  scene = 'screening',
  questionCount = 8
): Promise<InterviewStartView> {
  return post<InterviewStartView>('/v1/interview/start', {
    resumeId,
    jobId,
    scene,
    questionCount
  }).then((view) => {
    rememberSessionId(view.sessionId)
    return view
  })
}

export function interviewState(sessionId: number): Promise<InterviewSessionView> {
  return http.get(`/v1/interview/${sessionId}`) as unknown as Promise<InterviewSessionView>
}

export function submitAnswer(
  sessionId: number,
  questionCode: string,
  answer: string,
  inputMode: 'TEXT' | 'VOICE' = 'TEXT'
): Promise<InterviewAnswerOutcome> {
  return post<InterviewAnswerOutcome>(`/v1/interview/${sessionId}/answer`, {
    questionCode,
    answer,
    inputMode
  })
}

export function finishInterview(sessionId: number): Promise<InterviewSessionView> {
  return post<InterviewSessionView>(`/v1/interview/${sessionId}/finish`, {})
}

// ------------------------------------------------------------ 报告（阶段四）

export interface DimensionData {
  score?: number
  evidence?: string[]
  reason?: string
}

export interface ReviewEntry {
  dim: string
  rawScore?: number | null
  reviewScore?: number | null
  note?: string | null
  reviewerId?: number | null
  reviewerName?: string | null
  reviewedAt?: string | null
}

export interface QuestionScoreView {
  questionId: number
  stem: string
  level?: string | null
  competency?: string | null
  answerExcerpt?: string | null
  dimensions?: Record<string, DimensionData>
  keyPointsHit?: string[]
  keyPointsMissed?: string[]
  suggestions?: string[]
  confidence?: string | null
  insufficientInfo?: boolean | null
  evidenceVerified?: boolean | null
  reviews?: ReviewEntry[]
}

export interface ReportView {
  sessionId: number
  totalScore: number
  dimensions: Record<string, number>
  weights: Record<string, number>
  strengths: string[]
  weaknesses: string[]
  suggestions: string[]
  summary?: string | null
  scoreStddev?: number | null
  collapsed?: boolean | null
  warnings?: string[]
  questions: QuestionScoreView[]
}

/** 生成报告：会打十几次模型调用，所以是 POST，不能被 GET 触发。 */
export function generateReport(sessionId: number): Promise<ReportView> {
  return post<ReportView>(`/v1/report/${sessionId}/generate`, {})
}

/** 读取已生成的报告（只读库，不触发模型调用）。 */
export function getReport(sessionId: number): Promise<ReportView> {
  return http.get(`/v1/report/${sessionId}`) as unknown as Promise<ReportView>
}

// ------------------------------------------------------------ 会话记录（FR-12）

export interface RecordItem {
  sessionId: number
  jobId?: number | null
  jobName?: string | null
  scene?: string | null
  state?: string | null
  totalQuestions?: number | null
  answeredCount?: number | null
  totalScore?: number | null
  hasReport?: boolean | null
  createdAt?: string | null
  finishedAt?: string | null
}

export function getRecords(limit = 50): Promise<RecordItem[]> {
  return http.get('/v1/records', { params: { limit } }) as unknown as Promise<RecordItem[]>
}

// ------------------------------------------------------ 管理端：提示词（FR-13）

export interface PromptView {
  id?: number | null
  code: string
  version: string
  content: string
  active?: boolean | null
  remark?: string | null
  chars?: number | null
}

export function listPrompts(): Promise<PromptView[]> {
  return http.get('/v1/admin/prompts') as unknown as Promise<PromptView[]>
}

export function savePrompt(body: {
  code: string
  version?: string
  content: string
  remark?: string
  activate?: boolean
}): Promise<PromptView> {
  return post<PromptView>('/v1/admin/prompts', body)
}

export function activatePrompt(code: string, version: string): Promise<number> {
  return http.post(`/v1/admin/prompts/${encodeURIComponent(code)}/activate`, null, {
    params: { version }
  }) as unknown as Promise<number>
}

export function pushPrompts(): Promise<number> {
  return post<number>('/v1/admin/prompts/push', {})
}

// -------------------------------------------- 管理端：模型配置与用户（只读为主）

export interface ModelView {
  id?: number | null
  taskType: string
  provider: string
  model?: string | null
  baseUrl?: string | null
  temperature?: number | null
  maxTokens?: number | null
  priority?: number | null
  active?: boolean | null
  remark?: string | null
}

export interface UserView {
  id: number
  username: string
  displayName?: string | null
  role: string
  active?: boolean | null
  lastLoginAt?: string | null
}

export function listAdminModels(): Promise<ModelView[]> {
  return http.get('/v1/admin/models') as unknown as Promise<ModelView[]>
}

export function listAdminUsers(): Promise<UserView[]> {
  return http.get('/v1/admin/users') as unknown as Promise<UserView[]>
}

export function setUserStatus(id: number, active: boolean): Promise<UserView> {
  return http.post(`/v1/admin/users/${id}/status`, null, {
    params: { active }
  }) as unknown as Promise<UserView>
}
