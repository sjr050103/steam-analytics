import { test, expect } from '../fixtures.js'

test.describe('三条核心流程（验收路径）', () => {
  test('流程①：总览 → 榜单 → 详情 → 相似推荐', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.kpi-grid')).toContainText('5,000')

    // 从榜单（按评论数第一 = Counter-Strike 2）进入详情
    await page.locator('.rank-list li').first().locator('a.rank-name').click()
    await expect(page).toHaveURL(/\/games\/730$/)
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')

    // 详情：相似 Top10 + 共同标签 + 理由
    await expect(page.locator('.sim-card')).toHaveCount(10)
    await expect(page.locator('.sim-card').first().locator('.sim-reason')).toContainText('共同标签')
    await expect(page.locator('.sim-card').first().locator('.tag-chip.cyan').first()).toBeVisible()
  })

  test('流程②：偏好筛选 → 推荐结果', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: 'Rogue 系 · ≤$30 · ≥80%' }).click()
    await expect(page.locator('.result-title')).toContainText('款候选')
    await expect(page.locator('.rec-card').first()).toBeVisible()
    await expect(page.locator('.rec-card').first().locator('.rec-reason')).not.toBeEmpty()
    // 推荐可点进详情
    await page.locator('.rec-card .rec-name').first().click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
  })

  test('流程③：详情 → 口碑与预测（从详情页快捷入口）', async ({ page }) => {
    await page.goto('/games/105600')
    await expect(page.locator('.head .page-title')).toHaveText('Terraria')
    // Terraria 在 30 款有评论游戏内 → 出现「看这款游戏的评论口碑」
    await page.getByRole('button', { name: /看这款游戏的评论口碑/ }).click()
    await expect(page).toHaveURL(/\/reviews\?appid=105600/)
    await expect(page.locator('.picker-select')).toContainText('Terraria')
    await expect(page.locator('.gauge-value')).toContainText('+0.527')
    await expect(page.locator('.pred-card').first().locator('.pred-label')).toContainText('特别好评档')
    await expect(page.locator('.pred-card')).toHaveCount(2)
  })

  test('顶栏导航四页互通', async ({ page }) => {
    await page.goto('/')
    for (const [label, url] of [
      ['游戏库', /\/games$/],
      ['偏好推荐', /\/preference$/],
      ['口碑与预测', /\/reviews$/],
      ['市场总览', /\/$/],
    ]) {
      await page.locator('.topbar .nav-link', { hasText: label }).click()
      await expect(page).toHaveURL(url)
    }
  })

  test('未知路由重定向到总览', async ({ page }) => {
    await page.goto('/not-a-page')
    await expect(page).toHaveURL(/\/$/)
    await expect(page.locator('.kpi-grid')).toContainText('5,000')
  })
})
