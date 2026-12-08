<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { clearToken, getToken } from '@/api/http'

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
        <el-tag size="small" type="info" effect="plain">阶段一 · 骨架</el-tag>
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
