<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getRecords, type RecordItem } from '@/api/interviewer'

/**
 * 会话记录（FR-12）。
 *
 * 只做列表与跳转：详情复用报告页，继续作答复用面试页。
 * 再写一套"记录详情"的数据组装，等于把同样的信息维护两遍。
 */

const router = useRouter()
const loading = ref(false)
const items = ref<RecordItem[]>([])

const STATE_LABELS: Record<string, string> = {
  READY: '待开始',
  ASKING: '提问中',
  WAITING_ANSWER: '等待作答',
  EVALUATING: '评分中',
  FOLLOWUP_DECIDING: '追问判定',
  COMPLETED: '已完成',
  ABORTED: '已中止'
}

async function load() {
  loading.value = true
  try {
    items.value = await getRecords(50)
    if (!items.value.length) {
      ElMessage.info('还没有面试记录，先去岗位画像页生成岗位并开始面试')
    }
  } catch (err) {
    ElMessage.error((err as Error).message || '加载失败')
  } finally {
    loading.value = false
  }
}

function stateLabel(state?: string | null): string {
  return state ? STATE_LABELS[state] ?? state : '—'
}

function stateType(state?: string | null): 'success' | 'warning' | 'info' | 'danger' {
  if (state === 'COMPLETED') return 'success'
  if (state === 'ABORTED') return 'danger'
  if (state === 'WAITING_ANSWER' || state === 'ASKING') return 'warning'
  return 'info'
}

onMounted(load)
</script>

<template>
  <div class="page">
    <h2 class="page-title">会话记录</h2>
    <p class="page-desc">
      按时间倒序列出最近的面试会话。完成的会话可以直接看报告；未完成的可以继续作答（状态存在 Redis，2 小时内有效）。
    </p>

    <el-card shadow="never" style="max-width: 1100px">
      <div class="toolbar">
        <el-button :loading="loading" @click="load">刷新</el-button>
        <span class="hint">共 {{ items.length }} 条</span>
      </div>

      <el-table :data="items" size="small" style="margin-top: 12px" empty-text="暂无记录">
        <el-table-column prop="sessionId" label="会话" width="90" />
        <el-table-column label="岗位" min-width="160">
          <template #default="{ row }">{{ row.jobName ?? `#${row.jobId}` }}</template>
        </el-table-column>
        <el-table-column label="场景" width="110">
          <template #default="{ row }">
            {{ row.scene === 'campus' ? '高校模拟' : '招聘初筛' }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="stateType(row.state)" effect="plain">
              {{ stateLabel(row.state) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="110">
          <template #default="{ row }">
            {{ row.answeredCount }} / {{ row.totalQuestions }}
          </template>
        </el-table-column>
        <el-table-column label="总分" width="90">
          <template #default="{ row }">
            <span v-if="row.totalScore !== null && row.totalScore !== undefined">
              {{ row.totalScore.toFixed(2) }}
            </span>
            <span v-else class="hint">未评分</span>
          </template>
        </el-table-column>
        <el-table-column prop="createdAt" label="开始时间" min-width="170" />
        <el-table-column label="操作" width="190" fixed="right">
          <template #default="{ row }">
            <el-button link size="small" @click="router.push('/interview/' + row.sessionId)">
              继续
            </el-button>
            <el-button link size="small" @click="router.push('/report/' + row.sessionId)">
              {{ row.hasReport ? '看报告' : '生成报告' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.hint {
  color: #909399;
  font-size: 12px;
}
</style>
