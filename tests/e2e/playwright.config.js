import { defineConfig } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(here, '../..')
const frontendDir = path.join(repoRoot, 'frontend')

// 后端解释器：优先用仓库根 .venv，可用环境变量 PYTHON 覆盖
const venvPython = path.join(repoRoot, '.venv', 'Scripts', 'python.exe')
const python = process.env.PYTHON || (fs.existsSync(venvPython) ? venvPython : 'python')

// 浏览器通道：优先用本机已安装的 Chrome，没有就自动退回 Edge（A 机只有 Edge）。
// 想强制指定：set PLAYWRIGHT_CHANNEL=msedge
function detectChannel() {
  if (process.env.PLAYWRIGHT_CHANNEL) return process.env.PLAYWRIGHT_CHANNEL
  const candidates = [
    process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, 'Google/Chrome/Application/chrome.exe'),
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  ].filter(Boolean)
  return candidates.some((p) => fs.existsSync(p)) ? 'chrome' : 'msedge'
}

export default defineConfig({
  testDir: './specs',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],

  use: {
    baseURL: 'http://127.0.0.1:5173',
    headless: true,
    // 本机 Chrome 优先，无 Chrome 自动用 Edge；不再依赖 playwright install 下载 Chromium
    channel: detectChannel(),
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    locale: 'zh-CN',
  },

  // 自动拉起后端与前端；若本机已手动启动，则直接复用（reuseExistingServer）
  webServer: [
    {
      command: `${python} -m uvicorn src.api.main:app --port 8000`,
      cwd: repoRoot,
      url: 'http://127.0.0.1:8000/api/health',
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: 'npm run dev',
      cwd: frontendDir,
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
})
