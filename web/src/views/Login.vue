<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { post, setToken } from '@/api/http'

interface LoginResult {
  tokenName: string
  tokenValue: string
  userId: number
  username: string
  displayName: string
  role: string
}

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const form = reactive({ username: 'admin', password: 'admin123' })

async function submit() {
  if (!form.username || !form.password) {
    ElMessage.warning('请填写用户名与密码')
    return
  }
  loading.value = true
  try {
    const result = await post<LoginResult>('/v1/auth/login', {
      username: form.username,
      password: form.password
    })
    setToken(result.tokenValue)
    ElMessage.success(`欢迎，${result.displayName}`)
    const redirect = (route.query.redirect as string) || '/smoke'
    router.push(redirect)
  } catch (err) {
    ElMessage.error((err as Error).message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="page" style="max-width: 420px; margin: 80px auto">
    <h2 class="page-title">登录</h2>
    <p class="page-desc">开发环境默认账号由后端首次启动时自动创建</p>

    <el-form label-position="top" @submit.prevent="submit">
      <el-form-item label="用户名">
        <el-input v-model="form.username" autocomplete="username" />
      </el-form-item>
      <el-form-item label="密码">
        <el-input
          v-model="form.password"
          type="password"
          show-password
          autocomplete="current-password"
          @keyup.enter="submit"
        />
      </el-form-item>
      <el-button type="primary" :loading="loading" style="width: 100%" @click="submit">
        登录
      </el-button>
    </el-form>

    <el-alert
      style="margin-top: 20px"
      type="info"
      :closable="false"
      title="默认账号 admin / admin123"
      description="首次启动时由 DefaultAdminInitializer 自动创建；部署到他人可访问的环境前必须修改。"
    />
  </div>
</template>
