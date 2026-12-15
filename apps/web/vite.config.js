import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget = env.STORYGLOW_API_TARGET || 'http://127.0.0.1:8000'
  // NATAPP 免费 Web 隧道无法改写 Host Header，因此只放行它的
  // 随机子域名。不要使用 allowedHosts: true，以免引入 DNS 重绑定风险。
  // 换成固定域名时，在 .env.local 中设置 STORYGLOW_ALLOWED_HOSTS=your.domain.com（逗号分隔）。
  const extraHosts = (env.STORYGLOW_ALLOWED_HOSTS || '')
    .split(',')
    .map(host => host.trim())
    .filter(Boolean)
  const allowedHosts = ['.natappfree.cc', ...extraHosts]
  const proxy = {
    '/backend': {
      target: apiTarget,
      changeOrigin: true,
      rewrite: path => path.replace(/^\/backend/, ''),
    },
  }

  return {
    plugins: [vue()],
    server: { allowedHosts, proxy },
    // `npm run build && npm run preview` 比开发服务器更适合长时间对外演示。
    preview: { allowedHosts, proxy },
  }
})
