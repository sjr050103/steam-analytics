import { test as base, expect } from '@playwright/test'

// e2e 不依赖外部网络：Steam CDN 图片统一用 1x1 透明 PNG 应答，
// 既验证 <img src> 已渲染，又避免外网慢/不可达导致偶发失败或控制台报错。
const PIXEL_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64'
)

export const test = base.extend({
  page: async ({ page }, use) => {
    await page.route(/steamstatic\.com/, (route) =>
      route.fulfill({ status: 200, contentType: 'image/png', body: PIXEL_PNG })
    )
    await use(page)
  },
})

export { expect }
