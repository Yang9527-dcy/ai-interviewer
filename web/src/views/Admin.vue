<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  activatePrompt,
  listPrompts,
  pushPrompts,
  savePrompt,
  type PromptView
} from '@/api/interviewer'

/**
 * 管理配置（FR-13）：提示词版本管理。
 *
 * 关键交互说明：**只改库不推送 = 没生效**。所以"激活"按钮内部会触发一次推送，
 * 页面上也单独提供"重新推送"，用于模型服务重启后恢复。
 * 这一点必须写在界面上——否则用户会以为改了没效果是 bug。
 */

const loading = ref(false)
const saving = ref(false)
const items = ref<PromptView[]>([])
const selected = ref<PromptView | null>(null)
const draftVersion = ref('')
const draftContent = ref('')

async function load() {
  loading.value = true
  try {
    items.value = await listPrompts()
    if (!selected.value && items.value.length) {
      pick(items.value[0])
    }
  } catch (err) {
    ElMessage.error((err as Error).message || '加载失败（该页面仅管理员可用）')
  } finally {
    loading.value = false
  }
}

function pick(item: PromptView) {
  selected.value = item
  draftVersion.value = item.version
  draftContent.value = item.content
}

async function save(activate: boolean) {
  if (!selected.value) {
    ElMessage.warning('请先选择一条提示词')
    return
  }
  if (!draftContent.value.trim()) {
    ElMessage.warning('内容不能为空')
    return
  }
  saving.value = true
  try {
    await savePrompt({
      code: selected.value.code,
      version: draftVersion.value,
      content: draftContent.value,
      remark: selected.value.remark ?? undefined,
      activate
    })
    ElMessage.success(activate ? '已保存并激活' : '已保存新版本')
    await load()
  } catch (err) {
    ElMessage.error((err as Error).message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function activate(item: PromptView) {
  try {
    const applied = await activatePrompt(item.code, item.version)
    ElMessage.success(`已激活 ${item.code}@${item.version}，推送生效 ${applied} 条`)
    await load()
  } catch (err) {
    ElMessage.error((err as Error).message || '激活失败')
  }
}

async function repush() {
  try {
    const applied = await pushPrompts()
    ElMessage.success(`已重新推送 ${applied} 条提示词到模型服务`)
  } catch (err) {
    ElMessage.error((err as Error).message || '推送失败')
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <h2 class="page-title">管理配置</h2>
    <p class="page-desc">
      提示词版本化管理：改完保存并激活即刻生效，<strong>无需重启服务</strong>。
      该页面仅管理员可见（当前登录账号角色需为 ADMIN）。
    </p>

    <el-card shadow="never" style="max-width: 1100px">
      <div class="toolbar">
        <el-button :loading="loading" @click="load">刷新</el-button>
        <el-button @click="repush">重新推送到模型服务</el-button>
        <span class="hint">
          只改库不推送 = 不生效；激活会自动推送，模型服务重启后点「重新推送」即可恢复
        </span>
      </div>

      <el-table
        :data="items"
        size="small"
        style="margin-top: 12px"
        highlight-current-row
        @current-change="(row: PromptView | null) => row && pick(row)"
      >
        <el-table-column prop="code" label="标识" min-width="160" />
        <el-table-column prop="version" label="版本" width="100" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag v-if="row.active" type="success" size="small" effect="plain">生效中</el-tag>
            <span v-else class="hint">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="chars" label="字数" width="80" />
        <el-table-column prop="remark" label="备注" min-width="200" />
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button link size="small" :disabled="row.active" @click="activate(row)">激活</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="selected" style="margin-top: 18px">
        <div class="section-title">
          编辑：{{ selected.code }}
          <span class="hint">（保存为新版本；占位符必须保留，缺了会自动回落内置默认）</span>
        </div>
        <el-input v-model="draftVersion" placeholder="版本号，例如 v2" style="max-width: 220px" />
        <el-input
          v-model="draftContent"
          type="textarea"
          :rows="12"
          class="editor mono"
          style="margin-top: 8px"
        />
        <div class="toolbar" style="margin-top: 10px">
          <el-button :loading="saving" @click="save(false)">保存为新版本</el-button>
          <el-button type="primary" :loading="saving" @click="save(true)">保存并激活</el-button>
        </div>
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

.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}

.editor :deep(textarea) {
  font-family: 'Cascadia Code', Consolas, monospace;
  font-size: 12px;
  line-height: 1.7;
}
</style>
