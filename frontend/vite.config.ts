import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // Local login: in staging/production oauth2-proxy sets these headers; here the dev proxy does.
  // Only `vite`/`vite preview` use this; the deployed image is a static build behind nginx.
  // Unset: the backend answers 401, as it would without a login.
  const devUser =
    env.VITE_DEV_USER_SUB && env.VITE_DEV_USER_EMAIL
      ? {
          'X-Forwarded-User': env.VITE_DEV_USER_SUB,
          'X-Forwarded-Email': env.VITE_DEV_USER_EMAIL,
        }
      : undefined
  return {
    plugins: [vue(), tailwindcss()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    // shadcn/reka-ui + TanStack make a ~700 kB vendor chunk; Shiki grammars are split out.
    build: { chunkSizeWarningLimit: 800 },
    server: {
      port: Number(env.VITE_PORT ?? 5173),
      proxy: {
        // Backend URL for the dev proxy, e.g. VITE_API_TARGET=http://localhost:8010
        '/api': {
          target: env.VITE_API_TARGET ?? 'http://localhost:8000',
          headers: devUser,
        },
      },
    },
  }
})
