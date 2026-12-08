import { fileURLToPath, URL } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * 前端在**宿主机**运行（不进 Docker），所以代理目标是 localhost。
 * 若在容器里跑前端，必须改成 compose 服务名 —— 这是最容易踩的坑之一。
 * 配置统一读仓库根目录的 .env，避免前后端各存一份。
 */
export default defineConfig(({ mode }) => {
  const repoRoot = fileURLToPath(new URL('..', import.meta.url))
  const env = loadEnv(mode, repoRoot, '')
  const apiBase = env.VITE_API_BASE || 'http://localhost:8080'
  const port = Number(env.WEB_PORT || 5173)

  return {
    envDir: repoRoot,
    plugins: [vue()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }
    },
    server: {
      port,
      host: '127.0.0.1',
      strictPort: false,
      proxy: {
        // 走代理可避免浏览器 CORS 与 cookie 域问题
        '/api': { target: apiBase, changeOrigin: true },
        '/actuator': { target: apiBase, changeOrigin: true }
      }
    },
    build: {
      outDir: 'dist',
      sourcemap: false
    }
  }
})
