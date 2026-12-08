/**
 * 浏览器原生语音（FR-08）。
 *
 * 设计前提（写代码前先想清楚，否则会做成"看起来能用、一失败就白屏"）：
 * 1. **语音只是输入方式，音频不出端**。识别完全在浏览器内完成，后端无音频链路。
 * 2. **任何失败都必须静默降级为文字**，不弹错误框、不中断面试。
 *    面试进行到一半弹出"识别失败"是最糟糕的用户体验。
 * 3. 浏览器差异是常态：Edge 走 Azure 国内可用；Chrome 国内识别返回 network 错误；
 *    非安全上下文（非 localhost/HTTPS）下 API 根本不存在。三种都要探测。
 *
 * 之所以用 `any` 而不是给 SpeechRecognition 写类型：Web Speech API 至今
 * 不在 TypeScript 标准库里，各浏览器实现也有差异，写一份"看起来很严谨"的
 * 类型定义反而会误导后来人。
 */

import { onBeforeUnmount, reactive } from 'vue'

export interface SpeechState {
  /** 浏览器是否提供识别 API */
  supported: boolean
  /** 是否处于安全上下文（localhost / https） */
  secure: boolean
  listening: boolean
  /** 实时字幕（interimResults） */
  interim: string
  /** 降级原因，非空表示当前只能用文字 */
  degradeReason: string
  /** TTS 是否可用 */
  ttsSupported: boolean
  speaking: boolean
  muted: boolean
}

export interface UseSpeechOptions {
  lang?: string
  /** 最终识别结果回调（追加到草稿） */
  onFinal?: (text: string) => void
}

const MAX_TTS_CHUNK = 200

function getRecognitionCtor(): any | null {
  const win = window as unknown as Record<string, any>
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null
}

export function useSpeech(options: UseSpeechOptions = {}) {
  const lang = options.lang ?? 'zh-CN'
  const state = reactive<SpeechState>({
    supported: false,
    secure: false,
    listening: false,
    interim: '',
    degradeReason: '',
    ttsSupported: false,
    speaking: false,
    muted: false
  })

  let recognition: any = null

  /** 能力探测：进入页面先调一次，失败就一次性把原因说清楚。 */
  function detect(): boolean {
    state.secure = window.isSecureContext !== false
    const ctor = getRecognitionCtor()
    state.ttsSupported = typeof window.speechSynthesis !== 'undefined'

    if (!state.secure) {
      state.supported = false
      state.degradeReason = '当前页面不是安全上下文（需 localhost 或 HTTPS），语音输入不可用，已切文字输入'
      return false
    }
    if (!ctor) {
      state.supported = false
      state.degradeReason = '当前浏览器不支持语音识别，请使用 Edge；语音输入不可用不影响面试'
      return false
    }

    state.supported = true
    state.degradeReason = ''
    return true
  }

  function ensureRecognition(): any | null {
    const ctor = getRecognitionCtor()
    if (!ctor) {
      state.degradeReason = '当前浏览器不支持语音识别，已切文字输入'
      return null
    }
    if (recognition) return recognition

    const instance = new ctor()
    instance.lang = lang
    instance.continuous = true
    instance.interimResults = true

    instance.onresult = (event: any) => {
      let finalText = ''
      let interimText = ''
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i]
        const transcript = result[0]?.transcript ?? ''
        if (result.isFinal) {
          finalText += transcript
        } else {
          interimText += transcript
        }
      }
      state.interim = interimText
      if (finalText) {
        options.onFinal?.(finalText)
      }
    }

    instance.onerror = (event: any) => {
      state.listening = false
      state.interim = ''
      const code = event?.error ?? 'unknown'
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        state.degradeReason = '麦克风权限被拒绝，语音输入已停用；授权后可重新开启'
      } else if (code === 'network') {
        state.degradeReason = '识别服务不可达（Chrome 在国内常见），已切文字输入；建议改用 Edge'
      } else if (code === 'no-speech') {
        state.degradeReason = '没有检测到语音，已停止识别；可继续用文字作答'
      } else if (code === 'aborted') {
        state.degradeReason = ''
      } else {
        state.degradeReason = `语音识别不可用（${code}），已切文字输入`
      }
      // 静默降级：不抛异常、不弹窗，面试照常继续
    }

    instance.onend = () => {
      state.interim = ''
      // continuous 模式下若用户没有主动停止，浏览器可能自行结束：这里不自动重启，
      // 避免"权限被拒 → 无限重启 → 反复报错"的死循环。
      state.listening = false
    }

    recognition = instance
    return recognition
  }

  function start(): boolean {
    if (!detect()) return false
    const instance = ensureRecognition()
    if (!instance) return false
    try {
      instance.start()
      state.listening = true
      state.degradeReason = ''
      return true
    } catch (err) {
      // 重复 start 会抛 InvalidStateError，按"已在监听"处理即可
      state.listening = true
      return true
    }
  }

  function stop(): void {
    if (!recognition) return
    try {
      recognition.stop()
    } catch {
      /* 忽略：未启动时 stop 会抛错 */
    }
    state.listening = false
    state.interim = ''
  }

  function toggle(): void {
    state.listening ? stop() : start()
  }

  // ------------------------------------------------------------------ TTS

  function pickChineseVoice(): SpeechSynthesisVoice | null {
    const voices = window.speechSynthesis?.getVoices?.() ?? []
    return voices.find((voice) => voice.lang?.toLowerCase().startsWith('zh')) ?? voices[0] ?? null
  }

  /** 长文本按句切分，避免 TTS 引擎截断（多数引擎一次只读 ~200 字）。 */
  function splitForSpeech(text: string): string[] {
    const clean = (text ?? '').trim()
    if (!clean) return []
    if (clean.length <= MAX_TTS_CHUNK) return [clean]

    const sentences = clean.match(/[^。！？；!?;]+[。！？；!?;]?/g) ?? [clean]
    const chunks: string[] = []
    let buffer = ''
    for (const sentence of sentences) {
      if ((buffer + sentence).length > MAX_TTS_CHUNK) {
        if (buffer) chunks.push(buffer)
        buffer = sentence
      } else {
        buffer += sentence
      }
    }
    if (buffer) chunks.push(buffer)
    return chunks
  }

  function speak(text: string): void {
    if (state.muted) return
    if (typeof window.speechSynthesis === 'undefined') return

    window.speechSynthesis.cancel()
    const chunks = splitForSpeech(text)
    if (!chunks.length) return

    state.speaking = true
    const voice = pickChineseVoice()

    chunks.forEach((chunk, index) => {
      const utterance = new SpeechSynthesisUtterance(chunk)
      utterance.lang = lang
      utterance.rate = 1.0
      if (voice) utterance.voice = voice
      if (index === chunks.length - 1) {
        utterance.onend = () => {
          state.speaking = false
        }
        utterance.onerror = () => {
          // TTS 失败同样静默：题目已经在屏幕上了
          state.speaking = false
        }
      }
      window.speechSynthesis.speak(utterance)
    })
  }

  function stopSpeak(): void {
    window.speechSynthesis?.cancel()
    state.speaking = false
  }

  function setMuted(muted: boolean): void {
    state.muted = muted
    if (muted) stopSpeak()
  }

  onBeforeUnmount(() => {
    stop()
    stopSpeak()
  })

  return { state, detect, start, stop, toggle, speak, stopSpeak, setMuted }
}
