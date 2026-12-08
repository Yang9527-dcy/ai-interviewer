<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { clearToken, get, getToken } from '@/api/http'

interface AiHealth {
  status?: string
  llm?: 'mock' | 'real'
}

const route = useRoute()
const router = useRouter()

const navItems = [
  { path: '/smoke', label: '链路自检' },
  { path: '/resume', label: '简历解析' },
  { path: '/job', label: '岗位画像' },
  { path: '/records', label: '会话记录' },
  { path: '/admin', label: '管理配置' }
]

const activePath = computed(() => route.path)
const loggedIn = computed(() => Boolean(getToken()))
const llmMode = ref<'mock' | 'real' | 'unknown'>('unknown')

onMounted(async () => {
  try {
    const health = await get<AiHealth>('/v1/test/ai-health')
    llmMode.value = health?.llm === 'mock' ? 'mock' : health?.llm === 'real' ? 'real' : 'unknown'
  } catch {
    // 后端或模型服务未就绪时不阻塞页面，只是不显示模式角标
    llmMode.value = 'unknown'
  }
})

function logout() {
  clearToken()
  router.push('/login')
}
</script>

<template>
  <el-container style="height: 100%">
    <el-header class="app-header">
      <div class="brand">
        智能面试系统
        <el-tag v-if="llmMode === 'mock'" size="small" type="warning" effect="plain">演示模式</el-tag>
        <el-tag v-else-if="llmMode === 'real'" size="small" type="success" effect="plain">真实模型</el-tag>
      </div>
      <nav class="nav">
        <router-link
          v-for="item in navItems"
          :key="item.path"
          :to="item.path"
          class="nav-link"
          :class="{ active: activePath === item.path }"
        >
          {{ item.label }}
        </router-link>
      </nav>
      <div class="right">
        <el-button v-if="loggedIn" text size="small" @click="logout">退出</el-button>
        <el-button v-else text size="small" @click="router.push('/login')">登录</el-button>
      </div>
    </el-header>

    <el-main style="padding: 0">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.app-header {
  display: flex;
  align-items: center;
  gap: 24px;
  background: #fff;
  border-bottom: 1px solid #ebeef5;
  height: 56px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 15px;
  white-space: nowrap;
}

.nav {
  display: flex;
  gap: 4px;
  flex: 1;
}

.nav-link {
  padding: 6px 12px;
  border-radius: 6px;
  color: #606266;
  text-decoration: none;
  font-size: 14px;
}

.nav-link:hover {
  background: #f5f7fa;
}

.nav-link.active {
  background: #ecf5ff;
  color: #409eff;
  font-weight: 500;
}

.right {
  display: flex;
  align-items: center;
}
</style>
