<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  createJob,
  lastResumeId,
  matchResume,
  type JobView,
  type MatchView
} from '@/api/interviewer'

/**
 * 岗位画像与人岗匹配（FR-03 / FR-04）。
 *
 * 一个刻意的展示选择：**权重必须显示出来**。
 * 报告里的分数若不写权重，用户就无法解释"为什么这项扣分影响这么大"。
 */

const jdText = ref('')
const scene = ref<'screening' | 'campus'>('screening')
const loadingJob = ref(false)
const job = ref<JobView | null>(null)

const loadingMatch = ref(false)
const match = ref<MatchView | null>(null)
const resumeId = ref<number | null>(lastResumeId())

const competencyTotal = computed(() =>
  (job.value?.competencies ?? []).reduce((sum, item) => sum + (item.weight ?? 0), 0)
)

const levelMeta: Record<string, { text: string; type: 'success' | 'warning' | 'info' }> = {
  good: { text: '良好', type: 'success' },
  partial: { text: '部分', type: 'warning' },
  none: { text: '未覆盖', type: 'info' }
}

async function buildProfile() {
  const text = jdText.value.trim()
  if (text.length < 20) {
    ElMessage.warning('JD 内容太短，至少 20 字')
    return
  }
  loadingJob.value = true
  match.value = null
  try {
    job.value = await createJob(text, scene.value)
    const count = job.value.competencies.length
    ElMessage.success(`已生成 ${count} 项能力项`)
    if (count < 5) {
      ElMessage.warning('能力项少于 5 项，建议补充 JD 细节后重新生成（系统不会自动编造）')
    }
  } catch (err) {
    ElMessage.error((err as Error).message || '生成失败')
  } finally {
    loadingJob.value = false
  }
}

async function runMatch() {
  if (!job.value) {
    ElMessage.warning('请先生成岗位画像')
    return
  }
  if (!resumeId.value) {
    ElMessage.warning('还没有解析过简历，请先到「简历解析」页上传')
    return
  }
  loadingMatch.value = true
  try {
    match.value = await matchResume(resumeId.value, job.value.jobId)
    ElMessage.success(`匹配完成：${match.value.score} 分`)
  } catch (err) {
    ElMessage.error((err as Error).message || '匹配失败')
  } finally {
    loadingMatch.value = false
  }
}

function scoreColor(score: number): string {
  if (score >= 75) return '#67c23a'
  if (score >= 50) return '#e6a23c'
  return '#f56c6c'
}
</script>

<template>
  <div class="page">
    <h2 class="page-title">岗位画像</h2>
    <p class="page-desc">
      粘贴 JD 生成 5~8 项能力项（含权重与期望水平），再与已解析的简历做匹配。
      权重由后端归一化，报告中必须显示权重，否则分数无法解释。
    </p>

    <el-card shadow="never" style="max-width: 1100px">
      <el-input
        v-model="jdText"
        type="textarea"
        :rows="6"
        placeholder="粘贴岗位描述（JD）正文，至少 20 字"
      />
      <div class="row">
        <el-radio-group v-model="scene" size="small">
          <el-radio-button label="screening">招聘初筛</el-radio-button>
          <el-radio-button label="campus">高校模拟</el-radio-button>
        </el-radio-group>
        <el-button type="primary" :loading="loadingJob" @click="buildProfile">生成岗位画像</el-button>
        <el-button :loading="loadingMatch" :disabled="!job" @click="runMatch">
          用这份 JD 匹配简历
        </el-button>
        <span class="hint">
          {{ resumeId ? `简历 #${resumeId}（来自简历解析页）` : '尚未解析简历' }}
        </span>
      </div>

      <div v-if="job" style="margin-top: 18px">
        <div class="meta">
          <el-tag effect="dark">{{ job.jobName }}</el-tag>
          <el-tag effect="plain">{{ job.scene }}</el-tag>
          <el-tag effect="plain" type="info">权重合计 {{ competencyTotal.toFixed(4) }}</el-tag>
        </div>
        <p v-if="job.dutySummary" class="summary">{{ job.dutySummary }}</p>

        <el-table :data="job.competencies" size="small" style="margin-top: 12px">
          <el-table-column prop="name" label="能力项" min-width="180" />
          <el-table-column label="权重" width="100">
            <template #default="{ row }">{{ ((row.weight ?? 0) * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column prop="rawWeight" label="原始重要度" width="110" />
          <el-table-column prop="expectedLevel" label="期望水平" width="100" />
          <el-table-column prop="focus" label="考察要点" min-width="200" />
        </el-table>

        <el-alert
          v-for="w in job.warnings"
          :key="w"
          style="margin-top: 8px"
          type="warning"
          :closable="false"
          :title="w"
        />

        <div v-if="job.pitfalls?.length" style="margin-top: 14px">
          <div class="panel-title">避坑项（这类回答不适合该岗位）</div>
          <ul class="pitfalls">
            <li v-for="p in job.pitfalls" :key="p">{{ p }}</li>
          </ul>
        </div>
      </div>

      <div v-if="match" style="margin-top: 20px">
        <el-divider />
        <div class="match-head">
          <span class="score" :style="{ color: scoreColor(match.score) }">{{ match.score }}</span>
          <span class="score-unit">/ 100</span>
          <span class="match-reason">{{ match.reason }}</span>
        </div>

        <div class="panel-title" style="margin-top: 12px">能力项覆盖度</div>
        <div v-for="item in match.coverage" :key="item.competency" class="coverage">
          <span class="coverage-name">{{ item.competency }}</span>
          <el-tag :type="levelMeta[item.level]?.type ?? 'info'" size="small" effect="plain">
            {{ levelMeta[item.level]?.text ?? item.level }}
          </el-tag>
          <span class="coverage-reason">{{ item.reason }}</span>
        </div>

        <div v-if="match.gaps.length" style="margin-top: 14px">
          <div class="panel-title">关键差距</div>
          <ul class="gaps">
            <li v-for="gap in match.gaps" :key="gap">{{ gap }}</li>
          </ul>
        </div>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
  flex-wrap: wrap;
}

.hint {
  color: #909399;
  font-size: 12px;
}

.meta {
  display: flex;
  gap: 8px;
  align-items: center;
}

.summary {
  margin: 10px 0 0;
  color: #606266;
  font-size: 13px;
  line-height: 1.7;
}

.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 6px;
}

.pitfalls,
.gaps {
  margin: 0;
  padding-left: 18px;
  color: #606266;
  font-size: 13px;
  line-height: 1.9;
}

.match-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.score {
  font-size: 40px;
  font-weight: 700;
  line-height: 1;
}

.score-unit {
  color: #909399;
  font-size: 13px;
}

.match-reason {
  margin-left: 12px;
  color: #606266;
  font-size: 13px;
}

.coverage {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 5px 0;
  border-bottom: 1px dashed #f0f0f0;
  font-size: 13px;
}

.coverage-name {
  min-width: 160px;
  color: #303133;
}

.coverage-reason {
  color: #909399;
  font-size: 12px;
  flex: 1;
}
</style>
