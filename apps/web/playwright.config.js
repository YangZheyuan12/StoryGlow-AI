import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const python = process.env.E2E_PYTHON
  || path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const apiPort = 8100
const webPort = 4180

// Real environment variables beat the root .env, so this stack is isolated from the
// development database: in-memory storage, the mock agent, and a known invite code.
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  retries: 0,
  workers: 1,
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    // Uses the installed Edge so no browser download is needed.
    // Set E2E_CHANNEL=chromium to use Playwright's bundled browser instead.
    channel: process.env.E2E_CHANNEL ?? 'msedge',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --app-dir apps/api --port ${apiPort}`,
      cwd: root,
      url: `http://127.0.0.1:${apiPort}/health`,
      reuseExistingServer: false,
      env: {
        STORAGE_BACKEND: 'memory',
        AGENT_BACKEND: 'mock',
        AUTH_REQUIRED: 'true',
        REGISTRATION_INVITE_CODE: 'e2e-invite',
        APP_ENV: 'test',
        FREE_GENERATIONS_PER_DEVICE: '1',
        MODEL_CONFIG_ENCRYPTION_KEY: 'kTRa2CSawi2wjEnuQDd2MZiRaRMe7b2Kpd2MLPTWZnA=',
      },
    },
    {
      command: `npm run build && npm run preview -- --host 127.0.0.1 --port ${webPort}`,
      url: `http://127.0.0.1:${webPort}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        VITE_API_BASE_URL: '/backend',
        STORYGLOW_API_TARGET: `http://127.0.0.1:${apiPort}`,
      },
    },
  ],
})
