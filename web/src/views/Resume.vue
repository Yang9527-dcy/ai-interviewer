<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  escapeHtml,
  getResumeProfile,
  lastResumeId,
  uploadResume,
  type ResumeView,
  type Span
} from '@/api/interviewer'

/**
 * 简历解析页（FR-01 / FR-02）。
 *
 * 核心交互：点字段 → 右侧原文里对应的位置高亮。
 * 高亮坐标来自后端的 sourceSpan（指向清洗后原文），前端**不做二次计算**，
 * 否则前后端对"清洗"的理解稍有差异就会错位。
 */

const loading = ref(false)
const view = ref<ResumeView | null>(null)
const activeSpan = ref<Span | null>(null)
const activeLabel = ref('')
const fileName = ref('')
const selectedFile = ref<File | null>(null)

const hasResult = computed(() => Boolean(view.value))
const warnings = computed(() => view.value?.warnings ?? [])

function onFileChange(uploadFile: { raw?: File; name: string }) {
  selectedFile.value = uploadFile.raw ?? null
  fileName.value = uploadFile.name
  if (!uploadFile.raw && uploadFile.name) {
    ElMessage.warning('浏览器未提供文件对象，请重新选择')
  }
}

async function startUpload() {
  if (!selectedFile.value) {
    ElMessage.warning('请先选择一份 PDF 或 DOCX 简历')
    return
  }
  loading.value = true
  try {
    view.value = await uploadResume(selectedFile.value)
    activeSpan.value = null
    activeLabel.value = ''
    ElMessage.success(`解析完成（${view.value.pipeline}），耗时受文件版式影响`)
  } catch (err) {
    ElMessage.error((err as Error).message || '上传失败')
  } finally {
    loading.value = false
  }
}

async function reloadLast() {
  const id = lastResumeId()
  if (!id) {
    ElMessage.info('还没有解析过简历')
    return
  }
  loading.value = true
  try {
    view.value = await getResumeProfile(id)
    ElMessage.success('已载入上一次解析结果')
  } catch (err) {
    ElMessage.error((err as Error).message || '载入失败')
  } finally {
    loading.value = false
  }
}

function focusSpan(span: Span | null | undefined, label: string) {
  if (!span) {
    ElMessage.info(`${label}：原文中未定位到对应文本`)
    return
  }
  activeSpan.value = span
  activeLabel.value = label
}

/** 原文 + 高亮。必须转义后再拼 <mark>，否则简历里的尖括号会破坏 DOM。 */
const highlighted = computed(() => {
  const text = view.value?.text ?? ''
  if (!text) return ''
  const span = activeSpan.value
  if (!span) return escapeHtml(text)
  const start = Math.max(0, Math.min(span.start, text.length))
  const end = Math.max(start, Math.min(span.end, text.length))
  return (
    escapeHtml(text.slice(0, start)) +
    '<mark>' + escapeHtml(text.slice(start, end)) + '</mark>' +
    escapeHtml(text.slice(end))
  )
})

const maskSummary = computed(() => {
  const hits = view.value?.mask?.hits ?? {}
  return Object.entries(hits).map(([key, count]) => `${key}×${count}`)
})
</script>

<template>
  <div class="page">
    <h2 class="page-title">简历解析</h2>
    <p class="page-desc">
      支持 PDF / DOCX，单文件 ≤ 10MB。PDF 走三级管道（文本层 → 双栏恢复 → OCR 兜底）；
      上传前会做 PII 脱敏，出网的只有脱敏文本。
    </p>

    <el-card shadow="never" style="max-width: 1100px">
      <div class="uploader">
        <el-upload
          :auto-upload="false"
          :limit="1"
          accept=".pdf,.docx"
          :on-change="onFileChange"
          :show-file-list="false"
        >
          <el-button>选择文件</el-button>
        </el-upload>
        <span class="file-name">{{ fileName || '未选择文件' }}</span>
        <el-button type="primary" :loading="loading" @click="startUpload">上传并解析</el-button>
        <el-button text @click="reloadLast">载入上次结果</el-button>
      </div>

      <el-alert
        v-for="w in warnings"
        :key="w"
        style="margin-top: 8px"
        type="warning"
        :closable="false"
        :title="w"
      />

      <div v-if="hasResult" style="margin-top: 16px">
        <div class="meta">
          <el-tag effect="plain">管道：{{ view!.pipeline }}</el-tag>
          <el-tag effect="plain" type="info">{{ view!.text.length }} 字</el-tag>
          <el-tag v-if="view!.pages" effect="plain" type="info">{{ view!.pages }} 页</el-tag>
          <el-tag v-if="maskSummary.length" effect="plain" type="success">
            脱敏：{{ maskSummary.join(' / ') }}
          </el-tag>
          <el-tag v-if="view!.mask && !view!.mask.clean" type="danger" effect="plain">
            存在疑似 PII 残留，请人工核对
          </el-tag>
          <el-tag v-if="view!.ocr" type="warning" effect="plain">
            OCR {{ view!.ocr.blockCount }} 块 · 平均置信度 {{ view!.ocr.avgConfidence }} · 可疑
            {{ view!.ocr.suspiciousCount }}
          </el-tag>
        </div>

        <el-row :gutter="16" style="margin-top: 12px">
          <el-col :span="11">
            <div class="panel-title">结构化字段</div>
            <div class="panel">
              <div class="field">
                <span class="label">姓名</span>
                <span class="value">{{ view!.name || '—' }}</span>
                <el-button
                  v-if="view!.name"
                  link
                  size="small"
                  @click="focusSpan(null, '姓名')"
                >定位</el-button>
              </div>
              <div class="field">
                <span class="label">联系方式</span>
                <span class="value">{{ view!.contact || '—' }}</span>
              </div>

              <div class="section">教育经历</div>
              <div v-if="!view!.educations?.length" class="empty">未识别到教育经历</div>
              <div v-for="(edu, i) in view!.educations" :key="i" class="field">
                <span class="value">
                  {{ [edu.school, edu.major, edu.degree, edu.period].filter(Boolean).join(' · ') }}
                </span>
                <el-button link size="small" @click="focusSpan(edu.sourceSpan, '教育经历')">定位</el-button>
              </div>

              <div class="section">技能</div>
              <div class="skills">
                <el-tag v-for="skill in view!.skills" :key="skill" size="small" style="margin: 0 6px 6px 0">
                  {{ skill }}
                </el-tag>
                <span v-if="!view!.skills?.length" class="empty">未识别到技能</span>
              </div>

              <div class="section">项目经历</div>
              <div v-if="!view!.projects?.length" class="empty">未识别到项目经历</div>
              <div v-for="(project, i) in view!.projects" :key="i" class="project">
                <div class="field">
                  <strong>{{ project.name || '未命名项目' }}</strong>
                  <el-button link size="small" @click="focusSpan(project.sourceSpan, '项目经历')">定位</el-button>
                </div>
                <div v-if="project.stack?.length" class="stack">{{ project.stack.join(' / ') }}</div>
                <ul>
                  <li v-for="(h, j) in project.highlights" :key="j">{{ h }}</li>
                </ul>
              </div>
            </div>
          </el-col>

          <el-col :span="13">
            <div class="panel-title">
              原文对照
              <span v-if="activeLabel" class="hint">已定位：{{ activeLabel }}</span>
            </div>
            <div class="panel text-panel mono" v-html="highlighted" />
          </el-col>
        </el-row>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.uploader {
  display: flex;
  align-items: center;
  gap: 12px;
}

.file-name {
  color: #606266;
  font-size: 13px;
}

.meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.panel-title {
  font-weight: 600;
  font-size: 13px;
  color: #303133;
  margin-bottom: 8px;
}

.hint {
  font-weight: 400;
  color: #909399;
  margin-left: 8px;
}

.panel {
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 12px 14px;
  background: #fafafa;
  max-height: 520px;
  overflow: auto;
}

.text-panel {
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.75;
  font-size: 13px;
}

.field {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 4px 0;
  font-size: 13px;
}

.label {
  color: #909399;
  min-width: 64px;
}

.value {
  color: #303133;
  flex: 1;
  word-break: break-word;
}

.section {
  margin: 12px 0 4px;
  font-size: 12px;
  color: #909399;
  border-bottom: 1px dashed #e4e7ed;
  padding-bottom: 4px;
}

.empty {
  color: #c0c4cc;
  font-size: 12px;
}

.project {
  padding: 6px 0;
  border-bottom: 1px dashed #f0f0f0;
}

.stack {
  font-size: 12px;
  color: #909399;
  margin: 2px 0 4px;
}

.project ul {
  margin: 0;
  padding-left: 18px;
  font-size: 12px;
  color: #606266;
  line-height: 1.8;
}

:deep(mark) {
  background: #fff3b0;
  padding: 1px 0;
}
</style>
