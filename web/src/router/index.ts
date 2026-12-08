import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { getToken } from '@/api/http'

/**
 * 路由表与设计书 §5.1 的页面构成一致。
 * 阶段一只有「链路自检」与「登录」是真实可用页面，其余为占位，按阶段推进替换。
 */
const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/smoke' },
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true, title: '登录' }
  },
  {
    path: '/smoke',
    name: 'smoke',
    component: () => import('@/views/Smoke.vue'),
    // 自检页不需要登录：它是“服务起没起来”的判据，不该被登录态挡住
    meta: { public: true, title: '链路自检' }
  },
  {
    path: '/resume',
    name: 'resume',
    component: () => import('@/views/Resume.vue'),
    meta: { title: '简历解析' }
  },
  {
    path: '/job',
    name: 'job',
    component: () => import('@/views/Job.vue'),
    meta: { title: '岗位画像' }
  },
  {
    path: '/interview/:id',
    name: 'interview',
    component: () => import('@/views/Interview.vue'),
    meta: { title: '面试' }
  },
  {
    path: '/report/:id',
    name: 'report',
    component: () => import('@/views/Report.vue'),
    meta: { title: '面试报告' }
  },
  {
    path: '/admin',
    name: 'admin',
    component: () => import('@/views/Admin.vue'),
    meta: { title: '管理配置' }
  },
  {
    path: '/records',
    name: 'records',
    component: () => import('@/views/Records.vue'),
    meta: { title: '会话记录' }
  },
  { path: '/:pathMatch(.*)*', redirect: '/smoke' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to) => {
  if (to.meta.public) return true
  if (!getToken()) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  return true
})

router.afterEach((to) => {
  const title = (to.meta.title as string | undefined) ?? ''
  document.title = title ? `${title} · 智能面试系统` : '智能面试系统'
})

export default router
