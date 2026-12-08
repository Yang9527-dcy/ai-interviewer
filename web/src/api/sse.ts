/**
 * SSE 客户端。
 *
 * 为什么不用 EventSource：它不支持自定义请求头，带不了 satoken；
 * 而接口契约里 SSE 是 POST + JSON body。所以这里用 fetch + ReadableStream
 * 手工解析报文（设计书 §5.1）。
 *
 * 兼容点：
 * - `\r\n` 与 `\n` 两种行尾；
 * - 注释行（`: ping`）忽略——sse-starlette 的保活就是这种形式；
 * - 一个事件可以有多个 data 行，按规范用 \n 连接。
 */

export interface SseMessage {
  event: string
  data: string
  id?: string
}

export interface StreamSseOptions {
  url: string
  method?: 'GET' | 'POST'
  body?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
  onMessage: (msg: SseMessage) => void
  onOpen?: () => void
  onError?: (err: unknown) => void
}

function findSeparator(buffer: string): { start: number; end: number } | null {
  const crlf = buffer.indexOf('\r\n\r\n')
  const lf = buffer.indexOf('\n\n')
  if (crlf < 0 && lf < 0) return null
  if (crlf >= 0 && (lf < 0 || crlf < lf)) return { start: crlf, end: crlf + 4 }
  return { start: lf, end: lf + 2 }
}

export function parseSseBlock(raw: string): SseMessage | null {
  if (!raw.trim()) return null
  let event = 'message'
  let id: string | undefined
  const dataLines: string[] = []

  for (const line of raw.split(/\r?\n/)) {
    if (!line || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '')
    if (field === 'event') event = value
    else if (field === 'data') dataLines.push(value)
    else if (field === 'id') id = value
  }
  if (dataLines.length === 0 && event === 'message') return null
  return { event, data: dataLines.join('\n'), id }
}

export async function streamSse(options: StreamSseOptions): Promise<void> {
  const { url, method = 'POST', body, headers = {}, signal, onMessage, onOpen, onError } = options

  try {
    const response = await fetch(url, {
      method,
      signal,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...headers
      },
      body: body === undefined ? undefined : JSON.stringify(body)
    })

    if (!response.ok) {
      throw new Error(`HTTP ${response.status} ${response.statusText}`)
    }
    if (!response.body) {
      throw new Error('当前浏览器不支持流式响应（response.body 为空）')
    }

    onOpen?.()

    const reader = response.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let sep = findSeparator(buffer)
      while (sep) {
        const block = buffer.slice(0, sep.start)
        buffer = buffer.slice(sep.end)
        const msg = parseSseBlock(block)
        if (msg) onMessage(msg)
        sep = findSeparator(buffer)
      }
    }

    const tail = parseSseBlock(buffer)
    if (tail) onMessage(tail)
  } catch (err) {
    if ((err as Error)?.name === 'AbortError') return
    onError?.(err)
    throw err
  }
}
