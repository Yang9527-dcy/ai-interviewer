import axios, { AxiosError, type AxiosInstance } from 'axios'

/** 后端统一响应体：{code, message, data, traceId} */
export interface ApiEnvelope<T> {
  code: number
  message: string
  data: T
  traceId?: string
}

export const TOKEN_KEY = 'satoken'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
}

/** 请求头里带上 Sa-Token；SSE 走 fetch，也要手动带上同一个头。 */
export function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { satoken: token } : {}
}

export const http: AxiosInstance = axios.create({
  baseURL: '/api',
  timeout: 30_000
})

http.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.satoken = token
  }
  return config
})

http.interceptors.response.use(
  (response) => {
    const body = response.data as ApiEnvelope<unknown>
    // 非统一响应体（如文件下载）直接放行
    if (!body || typeof body.code !== 'number') return response.data
    if (body.code !== 0) {
      return Promise.reject(new Error(body.message || `业务错误 ${body.code}`))
    }
    return body.data
  },
  (error: AxiosError<ApiEnvelope<unknown>>) => {
    const status = error.response?.status
    const message =
      error.response?.data?.message ??
      (status === 401 ? '未登录或登录已失效' : error.message)
    return Promise.reject(new Error(message))
  }
)

/** 类型修正：拦截器已经把 envelope 拆成 data 了。 */
export function post<T>(url: string, data?: unknown): Promise<T> {
  return http.post(url, data) as unknown as Promise<T>
}

export function get<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  return http.get(url, { params }) as unknown as Promise<T>
}
