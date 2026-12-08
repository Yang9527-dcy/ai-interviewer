<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as echarts from 'echarts'
import {
  generateReport,
  getReport,
  lastSessionId,
  type QuestionScoreView,
  type ReportView
} from '@/api/interviewer'

/**
 * 报告页（FR-10）。
 *
 * 一条硬规矩：**雷达图的四轴数值直接取后端返回的 dimensions，前端不做任何加权或平均**。
 * 前端自算一份、后端再算一份，早晚会因为四舍五入对不上，而报告的可信度就体现在这种细节上。
 */

const route = useRoute()
const router = useRouter()

const sessionId = ref<number | null>(
  route.params.id ? Number(route.params.id) : lastSessionId()
)
const loading = ref(false)
const report = ref<ReportView | null>(null)
const chartRef = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

const DIM_LABELS: Record<string, string> = {
  knowledge: '知识正确性',
  logic: '逻辑结构',
  fit: '岗位匹配度',
  expression: '表达规范性'
}

const dimEntries = computed(() => {
  const dims = report.value?.dimensions ?? {}
  const weights = report.value?.weights ?? {}
  return Object.keys(DIM_LABELS).map((key) => ({
    key,
    label: DIM_LABELS[key],
    score: dims[key] ?? 0,
    weight: weights[key] ?? 0
  }))
})

const weightSum = computed(() =>
  dimEntries.value.reduce((sum, item) => sum + item.weight, 0)
)

function scoreColor(score: number): string {
  if (score >= 4) return '#67c23a'
  if (score >= 3) return '#e6a23c'
  return '#f56c6c'
}

function renderChart() {
  if (!chartRef.value || !report.value) return
  if (!chart) {
    chart = echarts.init(chartRef.value)
  }
  const dims = report.value.dimensions ?? {}
  chart.setOption({
    tooltip: {},
    radar: {
      indicator: Object.keys(DIM_LABELS).map((key) => ({
        name: DIM_LABELS[key],
        max: 5,
        min: 1
      })),
      radius: '62%',
      splitNumber: 4,
      axisName: { color: '#606266', fontSize: 12 }
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            value: Object.keys(DIM_LABELS).map((key) => dims[key] ?? 1),
            name: '四维得分',
            areaStyle: { opacity: 0.25 },
            lineStyle: { width: 2 },
            itemStyle: { color: '#409eff' },
            label: { show: true, formatter: (p: { value: number }) => String(p.value) }
          }
        ]
      }
    ]
  })
  chart.resize()
}

async function loadReport(generate: boolean) {
  if (!sessionId.value) {
    ElMessage.warning('还没有面试会话，请先完成一次面试')
    return
  }
  loading.value = true
  try {
    report.value = generate
      ? await generateReport(sessionId.value)
      : await getReport(sessionId.value)
    if (generate) {
      ElMessage.success('报告已生成')
    }
    await nextTick()
    renderChart()
  } catch (err) {
    const message = (err as Error).message || '加载失败'
    report.value = null
    ElMessage.warning(message)
  } finally {
    loading.value = false
  }
}

function onResize() {
  chart?.resize()
}

watch(() => report.value?.totalScore, () => {
  void nextTick().then(renderChart)
})

onMounted(() => {
  if (sessionId.value) {
    void loadReport(false)
  }
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart?.dispose()
  chart = null
})

/**
 * 导出 PDF：走浏览器打印（用户选「另存为 PDF」）。
 *
 * 为什么不在后端生成：报告本身是纯前端渲染的图表与卡片，
 * 后端再拼一遍版式等于维护两套渲染逻辑，而且中文排版还要额外引字体。
 * 浏览器打印是唯一零依赖且版式稳定的方案；打印样式在文件末尾的 @media print 里。
 */
function exportPdf() {
  if (!report.value) {
    ElMessage.warning('还没有报告可导出')
    return
  }
  window.print()
}

function cardTitle(card: QuestionScoreView, index: number): string {
  return `第 ${index + 1} 题 · ${card.level ?? ''} ${card.competency ?? ''}`.trim()
}
</script>

<template>
  <div class="page">
    <h2 class="page-title">面试报告</h2>
    <p class="page-desc">
      四维加权总分 + 逐题证据。权重在报告里必须可见——否则分数无法解释。
      雷达图数值直接取后端，不由前端重算。
    </p>

    <el-card shadow="never" style="max-width: 1100px">
      <div class="toolbar no-print">
        <el-tag effect="plain">会话 #{{ sessionId ?? '—' }}</el-tag>
        <el-button type="primary" :loading="loading" @click="loadReport(true)">生成报告</el-button>
        <el-button :loading="loading" @click="loadReport(false)">刷新（只读）</el-button>
        <el-button :disabled="!report" @click="exportPdf">导出 PDF</el-button>
        <el-button text @click="router.push('/interview/' + (sessionId ?? ''))">回到面试页</el-button>
      </div>

      <div v-if="report" style="margin-top: 18px">
        <el-row :gutter="20">
          <el-col :span="10">
            <div class="score-head">
              <span class="score" :style="{ color: scoreColor(report.totalScore) }">
                {{ report.totalScore.toFixed(2) }}
              </span>
              <span class="score-unit">/ 5</span>
              <el-tag v-if="report.collapsed" type="danger" effect="plain">疑似评分坍缩</el-tag>
            </div>
            <div ref="chartRef" class="radar" />
          </el-col>

          <el-col :span="14">
            <div class="section-title">权重与四维均分</div>
            <el-table :data="dimEntries" size="small">
              <el-table-column prop="label" label="维度" min-width="120" />
              <el-table-column label="得分" width="100">
                <template #default="{ row }">
                  <span :style="{ color: scoreColor(row.score) }">{{ row.score.toFixed(2) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="权重" width="100">
                <template #default="{ row }">{{ (row.weight * 100).toFixed(0) }}%</template>
              </el-table-column>
            </el-table>
            <div class="hint">权重合计 {{ (weightSum * 100).toFixed(0) }}%</div>

            <div class="section-title" style="margin-top: 14px">优势与短板</div>
            <ul class="list">
              <li v-for="item in report.strengths" :key="item" class="good">{{ item }}</li>
              <li v-for="item in report.weaknesses" :key="item" class="bad">{{ item }}</li>
            </ul>
          </el-col>
        </el-row>

        <el-alert
          v-if="report.summary"
          style="margin-top: 14px"
          type="info"
          :closable="false"
          title="总体评价"
          :description="report.summary"
        />
        <el-alert
          v-for="w in report.warnings ?? []"
          :key="w"
          style="margin-top: 8px"
          type="warning"
          :closable="false"
          :title="w"
        />

        <div class="section-title" style="margin-top: 18px">改进建议</div>
        <ul class="list">
          <li v-for="s in report.suggestions" :key="s">{{ s }}</li>
        </ul>

        <div class="section-title" style="margin-top: 18px">
          逐题明细（{{ report.questions.length }} 题）
        </div>
        <el-card
          v-for="(card, index) in report.questions"
          :key="card.questionId"
          shadow="never"
          class="question-card"
        >
          <div class="card-head">
            <strong>{{ cardTitle(card, index) }}</strong>
            <el-tag v-if="card.confidence" size="small" effect="plain">
              置信度 {{ card.confidence }}
            </el-tag>
            <el-tag v-if="card.insufficientInfo" size="small" type="warning" effect="plain">
              信息不足
            </el-tag>
            <el-tag v-if="card.evidenceVerified === false" size="small" type="danger" effect="plain">
              证据未通过校验
            </el-tag>
          </div>

          <div class="stem">{{ card.stem }}</div>
          <div v-if="card.answerExcerpt" class="excerpt">
            作答摘要：{{ card.answerExcerpt }}
          </div>

          <div class="dims">
            <div v-for="(dim, key) in card.dimensions" :key="key" class="dim">
              <div class="dim-head">
                <span>{{ DIM_LABELS[key] ?? key }}</span>
                <span class="dim-score" :style="{ color: scoreColor(dim.score ?? 0) }">
                  {{ (dim.score ?? 0).toFixed(2) }}
                </span>
              </div>
              <div v-if="dim.reason" class="reason">{{ dim.reason }}</div>
              <div v-if="dim.evidence?.length" class="evidence">
                <div v-for="quote in dim.evidence" :key="quote" class="quote">「{{ quote }}」</div>
              </div>
            </div>
          </div>

          <div v-if="card.reviews?.length" class="reviews">
            <div class="review-title">人工覆核</div>
            <div v-for="(r, i) in card.reviews" :key="i" class="review-row">
              {{ DIM_LABELS[r.dim] ?? r.dim }}：原始 {{ r.rawScore?.toFixed(1) ?? '—' }}
              → 覆核 <strong>{{ r.reviewScore?.toFixed(1) ?? '—' }}</strong>
              <span v-if="r.note" class="review-note">（{{ r.note }}）</span>
            </div>
          </div>

          <div v-if="card.keyPointsMissed?.length" class="missed">
            未覆盖要点：{{ card.keyPointsMissed.join('；') }}
          </div>
          <div v-if="card.suggestions?.length" class="suggestions">
            <div v-for="s in card.suggestions" :key="s">· {{ s }}</div>
          </div>
        </el-card>
      </div>

      <el-empty v-else class="no-print" description="还没有报告，点击「生成报告」开始评分" />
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

.score-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 6px;
}

.score {
  font-size: 44px;
  font-weight: 700;
  line-height: 1;
}

.score-unit {
  color: #909399;
  font-size: 14px;
}

.radar {
  width: 100%;
  height: 300px;
}

.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}

.hint {
  color: #909399;
  font-size: 12px;
  margin-top: 6px;
}

.list {
  margin: 0;
  padding-left: 18px;
  color: #606266;
  font-size: 13px;
  line-height: 1.9;
}

.list .good {
  color: #529b2e;
}

.list .bad {
  color: #c45656;
}

.question-card {
  margin-bottom: 12px;
  background: #fafafa;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.stem {
  margin-top: 8px;
  font-size: 14px;
  color: #303133;
  line-height: 1.7;
}

.excerpt {
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
}

.dims {
  margin-top: 10px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.dim {
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 8px 10px;
  background: #fff;
}

.dim-head {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: #606266;
}

.dim-score {
  font-weight: 600;
}

.reason {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}

.evidence {
  margin-top: 6px;
}

.quote {
  font-size: 12px;
  color: #529b2e;
  background: #f0f9eb;
  border-radius: 4px;
  padding: 3px 6px;
  margin-top: 4px;
  word-break: break-word;
}

.reviews {
  margin-top: 8px;
  padding: 6px 10px;
  background: #fdf6ec;
  border-radius: 4px;
}

.review-title {
  font-size: 12px;
  color: #b88230;
  margin-bottom: 4px;
}

.review-row {
  font-size: 12px;
  color: #606266;
  line-height: 1.8;
}

.review-note {
  color: #909399;
}

.missed {
  margin-top: 8px;
  font-size: 12px;
  color: #e6a23c;
}

.suggestions {
  margin-top: 6px;
  font-size: 12px;
  color: #606266;
  line-height: 1.8;
}
</style>

<style>
/* ---------- 打印 / 导出 PDF 样式（FR-10 PI 项） ----------
   目标：A4 单栏、白底黑字、去掉导航与按钮、逐题卡片尽量不跨页断开。 */
@media print {
  .no-print,
  .app-header,
  .el-button,
  .el-alert__close-btn {
    display: none !important;
  }

  body {
    background: #fff !important;
  }

  .page {
    padding: 0 !important;
  }

  .el-card {
    border: none !important;
    box-shadow: none !important;
  }

  .question-card {
    break-inside: avoid;
    page-break-inside: avoid;
    margin-bottom: 10px !important;
  }

  .radar {
    height: 240px !important;
    break-inside: avoid;
  }

  .quote {
    background: #f5f5f5 !important;
    color: #333 !important;
  }

  a[href]::after {
    content: "";
  }
}

@page {
  size: A4;
  margin: 14mm;
}
</style>