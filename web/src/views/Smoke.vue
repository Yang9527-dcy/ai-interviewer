<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { streamSse } from '@/api/sse'
import { authHeaders } from '@/api/http'

/**
 * 阶段一的唯一功能目标：验证
 *   浏览器 → Spring Boot → FastAPI → 云端模型 → 逐字回传
 * 这条链路是否打通，并采集首 token 时延（G3 基线）。
 *
 * 阶段二起本页会被真正的业务页面取代，保留它作为排错入口。
 */

const input = ref('请用一句话说明你是来做什么的')
const output = ref('')
const running = ref(false)
const firstTokenMs = ref<number | null>(null)
const tokenCount = ref(0)
const meta = ref<Record<string, unknown> | null>(null)
const degraded = ref<{ reason?: string; message?: string } | null>(null)
const errorText = ref('')

let controller: AbortController | null = null
let startedAt = 0

const canRun = computed(() => !running.value && input.value.trim().length > 0)

async function run() {
  if (!canRun.value) return
  running.value = true
  output.value = ''
  firstTokenMs.value = null
  tokenCount.value = 0
  meta.value = null
  degraded.value = null
  errorText.value = ''
  controller = new AbortController()
  startedAt = performance.now()

  try {
    await streamSse({
      url: '/api/v1/test/stream',
      body: { text: input.value.trim() },
      headers: authHeaders(),
      signal: controller.signal,
      onOpen: () => {
        // 建连成功不代表通链：真正的判据是收到 token
      },
      onMessage: (msg) => {
        if (msg.event === 'meta') {
          meta.value = safeParse(msg.data)
        } else if (msg.event === 'token') {
          if (firstTokenMs.value === null) {
            firstTokenMs.value = Math.round(performance.now() - startedAt)
          }
          const parsed = safeParse(msg.data)
          output.value += typeof parsed?.t === 'string' ? parsed.t : msg.data
          tokenCount.value += 1
        } else if (msg.event === 'degraded') {
          degraded.value = safeParse(msg.data) ?? { message: msg.data }
        } else if (msg.event === 'done') {
          const parsed = safeParse(msg.data)
          const serverFirst = parsed?.firstTokenMs
          if (typeof serverFirst === 'number') firstTokenMs.value = serverFirst
          running.value = false
        } else if (msg.event === 'error') {
          errorText.value = msg.data
          running.value = false
        }
      }
    })
    if (tokenCount.value === 0) {
      errorText.value = '没有收到任何 token：链路可能已通但模型不可用，或被中间层缓冲'
    }
  } catch (err) {
    errorText.value = (err as Error).message
    ElMessage.error(errorText.value)
  } finally {
    running.value = false
    controller = null
  }
}

function abort() {
  controller?.abort()
  running.value = false
}

function safeParse(text: string): Record<string, any> | null {
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}
</script>

<template>
  <div class="page">
    <h2 class="page-title">链路自检</h2>
    <p class="page-desc">
      验证「浏览器 → Spring Boot → FastAPI → 模型 → 逐字回传」整条链路。未配置 API Key 时为
      Mock 模式，同样能跑通，用来先确认管道没问题。
    </p>

    <el-card shadow="never" style="max-width: 920px">
      <el-input
        v-model="input"
        type="textarea"
        :rows="2"
        placeholder="输入一句话"
        :disabled="running"
      />
      <div style="margin-top: 12px; display: flex; gap: 8px; align-items: center">
        <el-button type="primary" :disabled="!canRun" :loading="running" @click="run">
          发起流式请求
        </el-button>
        <el-button v-if="running" @click="abort">中止</el-button>

        <el-tag v-if="firstTokenMs !== null" type="success" effect="plain">
          首 token {{ firstTokenMs }}ms
        </el-tag>
        <el-tag v-if="tokenCount > 0" type="info" effect="plain">{{ tokenCount }} 个分片</el-tag>
        <el-tag v-if="meta?.provider" effect="plain">
          provider: {{ meta.provider }}
        </el-tag>
        <el-tag v-if="meta?.traceId" effect="plain" class="mono">
          trace: {{ meta.traceId }}
        </el-tag>
      </div>

      <el-alert
        v-if="degraded"
        style="margin-top: 12px"
        type="warning"
        :closable="false"
        title="已降级"
        :description="degraded.message || degraded.reason || '模型不可用'"
      />
      <el-alert
        v-if="errorText && !degraded"
        style="margin-top: 12px"
        type="error"
        :closable="false"
        title="请求失败"
        :description="errorText"
      />

      <div class="output mono">
        <template v-if="output">{{ output }}</template>
        <span v-else class="placeholder">模型输出会逐字出现在这里</span>
      </div>
    </el-card>

    <el-alert
      style="margin-top: 16px; max-width: 920px"
      type="info"
      :closable="false"
      title="判定标准"
      description="看到文字逐字出现 = 链路打通（L2）。若一直是空白，先跑 pwsh scripts/smoke_test.ps1 定位是中间件、后端还是模型层的问题。"
    />
  </div>
</template>

<style scoped>
.output {
  margin-top: 16px;
  min-height: 140px;
  padding: 14px 16px;
  background: #fafafa;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.7;
  font-size: 14px;
}

.placeholder {
  color: #c0c4cc;
}
</style>
