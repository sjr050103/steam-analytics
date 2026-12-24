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

  test('详情页支持从 URL 返回并在面包屑定位「游戏库」', async ({ page }) => {
    await page.goto('/games/105600')
    await expect(page.locator('.head .page-title')).toHaveText('Terraria')
    await page.getByRole('link', { name: '← 游戏库' }).click()
    await expect(page).toHaveURL(/\/games$/)
  })
})
