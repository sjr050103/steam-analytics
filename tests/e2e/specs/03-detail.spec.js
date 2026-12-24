import { test, expect } from '@playwright/test'

test.describe('P2 游戏详情 + 相似推荐', () => {
  test('输入 appid 730：显示元数据、4 个统计块、相似 Top10', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')

    // 元数据
    await expect(page.locator('.head-meta')).toContainText('Valve')
    await expect(page.locator('.head-meta')).toContainText('2012')
    await expect(page.locator('.score-value')).toContainText('86.7%')

    // 4 个统计块
    await expect(page.locator('.stat')).toHaveCount(4)
    await expect(page.locator('.stat-grid')).toContainText('评论总数')
    await expect(page.locator('.stat-grid')).toContainText('平均游玩时长')

    // 相似推荐：10 张卡片，每张有共同标签与理由、相似度
    await expect(page.locator('.sim-card')).toHaveCount(10)
    const first = page.locator('.sim-card').first()
    await expect(first.locator('.sim-name')).not.toBeEmpty()
    await expect(first.locator('.sim-reason')).toContainText('共同标签')
    await expect(first.locator('.tag-chip.cyan').first()).toBeVisible()
    await expect(first.locator('.score-num')).toHaveText(/0\.\d{3}/)

    // 相似卡片可再次跳转
    await first.click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
  })

  test('详情页不存在 appid：显示 404 空态', async ({ page }) => {
    await page.goto('/games/999999999')
    await expect(page.locator('.el-alert')).toBeVisible()
    await expect(page.locator('.el-alert')).toContainText('不存在')
    await expect(page.locator('.head')).toHaveCount(0)
  })

  test('详情页 v2/v3 新字段：DLC/成就/平台扩展条 + 游戏简介', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')

    const extra = page.locator('.card-extra').first()
    await expect(extra).toContainText('DLC 数量')
    await expect(extra).toContainText('成就')
    await expect(extra).toContainText('平台')
    await expect(extra).toContainText('Windows')

    const about = page.locator('.about')
    await expect(about).toBeVisible()
    await expect(about).toContainText('游戏简介')
  })

  test('AI 披露：uses_ai=1 的游戏显示披露卡片与徽标，uses_ai=0 不显示', async ({ page }) => {
    // 730 uses_ai=0（见联动清单 v3-3 自检）
    await page.goto('/games/730')
    await expect(page.locator('.ai-disclosure')).toHaveCount(0)
    await expect(page.locator('.head-meta')).not.toContainText('AI 使用披露')

    // 578080 PUBG 为 109 款披露游戏之一
    await page.goto('/games/578080')
    await expect(page.locator('.head-meta')).toContainText('AI 使用披露')
    await expect(page.locator('.ai-disclosure')).toBeVisible()
  })

  test('相似推荐 diversity 开关：开启后请求带 diversify=true，仍返回 10 条', async ({ page }) => {
    const reqs = []
    page.on('request', (r) => {
      if (r.url().includes('/recommend/similar/')) reqs.push(r.url())
    })
    await page.goto('/games/730')
    await expect(page.locator('.sim-card')).toHaveCount(10)
    await expect(page.locator('.diversify-switch .el-switch')).toBeVisible()

    await page.locator('.diversify-switch .el-switch').click()
    await expect.poll(() => reqs.some((u) => u.includes('diversify=true'))).toBe(true)
    await expect(page.locator('.sim-card')).toHaveCount(10)
    await expect(page.locator('.score-cap').first()).toContainText('已重排')
  })

  test('详情页支持从 URL 返回并在面包屑定位「游戏库」', async ({ page }) => {
    await page.goto('/games/105600')
    await expect(page.locator('.head .page-title')).toHaveText('Terraria')
    await page.getByRole('link', { name: '← 游戏库' }).click()
    await expect(page).toHaveURL(/\/games$/)
  })
})
