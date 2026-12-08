<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  activatePrompt,
  listAdminModels,
  listAdminUsers,
  listPrompts,
  pushPrompts,
  savePrompt,
  setUserStatus,
  type ModelView,
  type PromptView,
  type UserView
} from '@/api/interviewer'

/**
 * 管理配置（FR-13）。
 *
 * 三块内容：
 * 1. 提示词：可编辑、可激活、**改完立即生效无需重启**；
 * 2. 模型配置：只读。切换模型仍靠环境变量——做成网页按钮会绕过 .env 的版本留档，
 *    实验可复现性反而变差（PRD R14）；
 * 3. 账号：可启停。不允许停用自己，避免把自己锁在门外。
 */

const activeTab = ref('prompts')

// ---- 提示词 ----
const loadingPrompts = ref(false)
const saving = ref(false)
const items = ref<PromptView[]>([])
const selected = ref<PromptView | null>(null)
const draftVersion = ref('')
const draftContent = ref('')

// ---- 模型与用户 ----
const loadingModels = ref(false)
const loadingUsers = ref(false)
const models = ref<ModelView[]>([])
const users = ref<UserView[]>([])

async function loadPrompts() {
  loadingPrompts.value = true
  try {
    items.value = await listPrompts()
    if (!selected.value && items.value.length) {
      pick(items.value[0])
    }
  } catch (err) {
    ElMessage.error((err as Error).message || '加载失败（该页面仅管理员可用）')
  } finally {
    loadingPrompts.value = false
  }
}

async function loadModels() {
  loadingModels.value = true
  try {
    models.value = await listAdminModels()
  } catch (err) {
    ElMessage.error((err as Error).message || '模型配置加载失败')
  } finally {
    loadingModels.value = false
  }
}

async function loadUsers() {
  loadingUsers.value = true
  try {
    users.value = await listAdminUsers()
  } catch (err) {
    ElMessage.error((err as Error).message || '用户列表加载失败')
  } finally {
    loadingUsers.value = false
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
    await loadPrompts()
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
    await loadPrompts()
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

async function toggleUser(user: UserView) {
  try {
    const next = !user.active
    await setUserStatus(user.id, next)
    ElMessage.success(`账号 ${user.username} 已${next ? '启用' : '停用'}`)
    await loadUsers()
  } catch (err) {
    ElMessage.error((err as Error).message || '操作失败')
  }
}

onMounted(() => {
  void loadPrompts()
  void loadModels()
  void loadUsers()
})
</script>

<template>
  <div class="page">
    <h2 class="page-title">管理配置</h2>
    <p class="page-desc">
      提示词改动<strong>保存并激活后立即生效，无需重启</strong>；模型配置与账号为只读/启停视图。
      该页面仅管理员可见。
    </p>

    <el-card shadow="never" style="max-width: 1150px">
      <el-tabs v-model="activeTab">
        <!-- ------------------------------------------------ 提示词 -->
        <el-tab-pane label="提示词" name="prompts">
          <div class="toolbar">
            <el-button :loading="loadingPrompts" @click="loadPrompts">刷新</el-button>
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
              <span class="hint">（占位符必须保留，缺了会自动回落内置默认）</span>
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
        </el-tab-pane>

        <!-- ------------------------------------------------ 模型配置 -->
        <el-tab-pane label="模型配置" name="models">
          <el-alert
            type="info"
            :closable="false"
            style="margin-bottom: 12px"
            title="只读视图"
            description="实际使用哪家模型由环境变量 LLM_PRIMARY_* 决定；这张表记录各任务的温度与输出上限，也是论文里模型分工表的出处。"
          />
          <el-table :data="models" size="small" v-loading="loadingModels">
            <el-table-column prop="taskType" label="任务" min-width="130" />
            <el-table-column prop="provider" label="位置" width="90" />
            <el-table-column prop="model" label="模型" min-width="150">
              <template #default="{ row }">{{ row.model || '（由环境变量决定）' }}</template>
            </el-table-column>
            <el-table-column label="温度" width="90">
              <template #default="{ row }">{{ row.temperature ?? '—' }}</template>
            </el-table-column>
            <el-table-column prop="maxTokens" label="上限" width="90" />
            <el-table-column prop="remark" label="说明" min-width="160" />
          </el-table>
        </el-tab-pane>

        <!-- ------------------------------------------------ 用户 -->
        <el-tab-pane label="账号" name="users">
          <div class="toolbar">
            <el-button :loading="loadingUsers" @click="loadUsers">刷新</el-button>
            <span class="hint">不允许停用当前登录账号，避免把自己锁在门外</span>
          </div>
          <el-table :data="users" size="small" style="margin-top: 12px" v-loading="loadingUsers">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column prop="username" label="用户名" min-width="130" />
            <el-table-column prop="displayName" label="显示名" min-width="130" />
            <el-table-column prop="role" label="角色" width="120" />
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="row.active ? 'success' : 'info'" size="small" effect="plain">
                  {{ row.active ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="lastLoginAt" label="最近登录" min-width="170" />
            <el-table-column label="操作" width="100" fixed="right">
              <template #default="{ row }">
                <el-button link size="small" @click="toggleUser(row)">
                  {{ row.active ? '停用' : '启用' }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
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
