<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authHeaders } from '@/api/http'
import { useSpeech } from '@/composables/useSpeech'
import { streamSse } from '@/api/sse'
import {
  finishInterview,
  interviewState,
  lastJobId,
  lastResumeId,
  startInterview,
  submitAnswer,
  type InterviewAnswerOutcome,
  type InterviewQuestion,
  type InterviewSessionView
} from '@/api/interviewer'

/**
 * 面试页（FR-06 / FR-07）。
 *
 * 状态机的权威副本在后端 Redis，这里只做两件事：
 * 1. 把 SSE 事件按顺序渲染出来（题面逐字出现）；
 * 2. 提交作答后按返回结果决定"显示追问"还是"进入下一题"。
 *
 * 前端**不自己推进状态**——所有迁移都由后端返回的 state 决定，
 * 否则刷新页面或网络重试就会和后端对不上。
 */

const router = useRouter()

const resumeId = ref<number | null>(lastResumeId())
const jobId = ref<number | null>(lastJobId())

const starting = ref(false)
const streaming = ref(false)
const submitting = ref(false)
const sessionId = ref<number | null>(null)
const view = ref<InterviewSessionView | null>(null)
const question = ref<InterviewQuestion | null>(null)
const streamedText = ref('')
const answer = ref('')
const lastOutcome = ref<InterviewAnswerOutcome | null>(null)
const log = ref<string[]>([])
const startWarnings = ref<string[]>([])

// 语音只是输入方式：识别失败静默降级为文字，面试流程不受影响
const speech = useSpeech({
  onFinal: (text) => {
    answer.value = (answer.value ? answer.value + ' ' : '') + text
  }
})

const canStart = computed(() => Boolean(resumeId.value && jobId.value) && !starting.value)
const completed = computed(() => view.value?.completed ?? false)
const progress = computed(() => {
  if (!view.value) return ''
  return `${Math.min(view.value.currentIndex + 1, view.value.totalQuestions)} / ${view.value.totalQuestions}`
})
const followupDepth = computed(() => view.value?.followupDepth ?? 0)

function pushLog(text: string) {
  const stamp = new Date().toLocaleTimeString()
  log.value.unshift(`[${stamp}] ${text}`)
  if (log.value.length > 30) log.value.pop()
}

async function start() {
  if (!resumeId.value || !jobId.value) {
    ElMessage.warning('缺少简历或岗位，请先完成前两步')
    return
  }
  starting.value = true
  try {
    const started = await startInterview(resumeId.value, jobId.value)
    sessionId.value = started.sessionId
    startWarnings.value = started.warnings ?? []
    startWarnings.value.forEach((w) => pushLog(`提示：${w}`))
    pushLog(`会话已创建（${started.totalQuestions} 题）`)
    await loadStream()
  } catch (err) {
    ElMessage.error((err as Error).message || '开始面试失败')
  } finally {
    starting.value = false
  }
}

/** 拉取当前题目的 SSE 流：题面逐字渲染 */
async function loadStream() {
  if (!sessionId.value) return
  streaming.value = true
  streamedText.value = ''
  question.value = null
  let firstTokenAt: number | null = null
  const startedAt = performance.now()

  try {
    await streamSse({
      url: `/api/v1/interview/${sessionId.value}/stream`,
      method: 'GET',
      headers: authHeaders(),
      onMessage: (msg) => {
        if (msg.event === 'state') {
          try {
            const data = JSON.parse(msg.data)
            if (view.value) view.value.state = data.state
          } catch {
            /* 忽略 */
          }
        } else if (msg.event === 'question') {
          try {
            const data = JSON.parse(msg.data)
            question.value = {
              id: data.questionId ?? null,
              stem: data.stem,
              level: data.level,
              competency: data.competency
            }
          } catch {
            /* 忽略 */
          }
        } else if (msg.event === 'token') {
          if (firstTokenAt === null) {
            firstTokenAt = Math.round(performance.now() - startedAt)
          }
          try {
            streamedText.value += JSON.parse(msg.data).t ?? ''
          } catch {
            streamedText.value += msg.data
          }
        } else if (msg.event === 'done') {
          pushLog(`题面渲染完成（首 token ${firstTokenAt ?? '-'}ms）`)
        } else if (msg.event === 'error') {
          pushLog(`流式错误：${msg.data}`)
        }
      }
    })
    await refreshState()
  } catch (err) {
    ElMessage.error((err as Error).message || '获取题目失败')
  } finally {
    streaming.value = false
  }
}

async function refreshState() {
  if (!sessionId.value) return
  try {
    view.value = await interviewState(sessionId.value)
  } catch (err) {
    pushLog(`状态刷新失败：${(err as Error).message}`)
  }
}

async function submit() {
  if (!sessionId.value || !question.value) {
    ElMessage.warning('当前没有可作答的题目')
    return
  }
  const text = answer.value.trim()
  if (!text) {
    ElMessage.warning('请先输入作答内容')
    return
  }
  submitting.value = true
  try {
    const outcome = await submitAnswer(sessionId.value, question.value.stem, text)
    lastOutcome.value = outcome
    answer.value = ''

    if (outcome.followup) {
      pushLog(`追问（${outcome.followupType ?? '未知类型'}，质量分 ${outcome.answerQuality ?? '-'}）`)
      question.value = {
        stem: outcome.followupQuestion ?? '',
        level: question.value.level,
        competency: question.value.competency
      } as InterviewQuestion
      streamedText.value = outcome.followupQuestion ?? ''
      await refreshState()
      return
    }

    if (outcome.completed) {
      pushLog('面试已结束')
      await refreshState()
      ElMessage.success('面试已结束')
      return
    }

    if (outcome.nextQuestion) {
      pushLog(`进入第 ${(view.value?.currentIndex ?? 0) + 1} 题`)
      question.value = outcome.nextQuestion
      streamedText.value = outcome.nextQuestion.stem
      await refreshState()
    } else {
      await loadStream()
    }
  } catch (err) {
    ElMessage.error((err as Error).message || '提交失败')
  } finally {
    submitting.value = false
  }
}

async function finish() {
  if (!sessionId.value) return
  try {
    view.value = await finishInterview(sessionId.value)
    pushLog('已提前结束面试')
    ElMessage.success('面试已结束，报告生成留到阶段四')
  } catch (err) {
    ElMessage.error((err as Error).message || '结束失败')
  }
}

onMounted(() => {
  speech.detect()
  if (!speech.state.supported && speech.state.degradeReason) {
    pushLog(speech.state.degradeReason)
  }
  if (!resumeId.value) pushLog('还没有解析过简历，请先到「简历解析」页上传')
  if (!jobId.value) pushLog('还没有生成岗位画像，请先到「岗位画像」页生成')
})
</script>

<template>
  <div class="page">
    <h2 class="page-title">面试</h2>
    <p class="page-desc">
      会话状态存在后端 Redis（有效期 2 小时），刷新页面可恢复。单题 5 分钟无输入会自动跳过并标注。
    </p>

    <el-card shadow="never" style="max-width: 1000px">
      <div class="toolbar">
        <el-tag effect="plain">简历 #{{ resumeId ?? '—' }}</el-tag>
        <el-tag effect="plain">岗位 #{{ jobId ?? '—' }}</el-tag>
        <el-tag v-if="view" effect="plain" type="info">{{ progress }}</el-tag>
        <el-tag v-if="followupDepth > 0" effect="warning" type="warning">
          追问第 {{ followupDepth }} 层
        </el-tag>
        <el-tag v-if="view" :type="completed ? 'success' : 'info'" effect="plain">
          {{ view.state }}
        </el-tag>
        <el-button type="primary" :disabled="!canStart" :loading="starting" @click="start">
          开始面试
        </el-button>
        <el-button :disabled="!sessionId || completed" @click="finish">提前结束</el-button>
        <el-button text @click="router.push('/job')">去岗位画像</el-button>
        <el-button text @click="router.push('/resume')">去简历解析</el-button>
      </div>

      <div v-if="startWarnings.length" style="margin-top: 8px">
        <el-alert v-for="w in startWarnings" :key="w" type="warning" :closable="false" :title="w" />
      </div>

      <div v-if="sessionId" class="question-box">
        <div class="question-head">
          <el-tag v-if="question?.level" size="small" effect="dark">{{ question.level }}</el-tag>
          <el-tag v-if="question?.competency" size="small" effect="plain">
            {{ question.competency }}
          </el-tag>
          <span class="hint">{{ streaming ? '题面渲染中…' : '题面已就绪' }}</span>
        </div>
        <div class="question-text">
          <template v-if="streamedText">{{ streamedText }}</template>
          <span v-else class="placeholder">点击「开始面试」后，题目会逐字出现在这里</span>
        </div>
      </div>

      <el-alert
        v-if="speech.state.degradeReason"
        style="margin-top: 12px"
        type="info"
        :closable="false"
        title="语音输入已降级为文字"
        :description="speech.state.degradeReason"
      />

      <div v-if="sessionId && !completed" style="margin-top: 14px">
        <el-input
          v-model="answer"
          type="textarea"
          :rows="5"
          placeholder="输入你的回答。建议按「是什么 → 为什么 → 怎么做」组织"
          :disabled="submitting"
        />

        <div class="toolbar" style="margin-top: 8px">
          <el-button
            v-if="speech.state.supported"
            :type="speech.state.listening ? 'danger' : 'default'"
            size="small"
            @click="speech.toggle()"
          >
            {{ speech.state.listening ? '停止语音输入' : '语音输入（可编辑）' }}
          </el-button>
          <el-button
            v-if="speech.state.ttsSupported && question"
            size="small"
            :disabled="speech.state.speaking"
            @click="speech.speak(streamedText || question.stem)"
          >
            朗读题目
          </el-button>
          <el-button
            v-if="speech.state.ttsSupported"
            size="small"
            text
            @click="speech.setMuted(!speech.state.muted)"
          >
            {{ speech.state.muted ? '取消静音' : '静音' }}
          </el-button>
          <span v-if="speech.state.listening" class="hint">识别中，字幕：{{ speech.state.interim || '…' }}</span>
        </div>

        <div class="toolbar" style="margin-top: 10px">
          <el-button type="primary" :loading="submitting" @click="submit">提交作答</el-button>
          <span class="hint">
            {{ lastOutcome?.signals?.length ? `信号：${lastOutcome.signals.join('；')}` : '' }}
          </span>
        </div>
      </div>

      <div v-if="completed && sessionId" style="margin-top: 12px">
        <el-button type="success" @click="router.push('/report/' + sessionId)">查看报告</el-button>
      </div>

      <el-alert
        v-if="completed"
        style="margin-top: 16px"
        type="success"
        :closable="false"
        title="面试结束"
        description="四维评分与报告在阶段四实现；当前会话的作答与轮次已落库，可直接用于评分。"
      />

      <div v-if="log.length" class="log mono">
        <div v-for="(line, i) in log" :key="i">{{ line }}</div>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.hint {
  color: #909399;
  font-size: 12px;
}

.question-box {
  margin-top: 16px;
  padding: 14px 16px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  background: #fafafa;
}

.question-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.question-text {
  font-size: 15px;
  line-height: 1.8;
  color: #303133;
  white-space: pre-wrap;
  word-break: break-word;
  min-height: 56px;
}

.placeholder {
  color: #c0c4cc;
  font-size: 13px;
}

.log {
  margin-top: 16px;
  padding: 10px 12px;
  background: #f5f7fa;
  border-radius: 6px;
  font-size: 12px;
  color: #909399;
  max-height: 180px;
  overflow: auto;
}
</style>
