import { test, expect } from '../fixtures.js'

test.describe('P3 偏好推荐', () => {
  test('快捷组合「Rogue 系 · ≤$30 · ≥80%」→ 返回推荐列表带理由', async ({ page }) => {
    await page.goto('/preference')
    await expect(page).toHaveTitle(/偏好推荐/)
    await expect(page.getByRole('heading', { name: '偏好推荐', exact: true })).toBeVisible()

    await page.getByRole('button', { name: 'Rogue 系 · ≤$30 · ≥80%' }).click()

    // 结果头出现候选数
    await expect(page.locator('.result-title')).toContainText('款候选')
    await expect(page.locator('.rec-card').first()).toBeVisible()
    // 每条推荐带得分与理由
    const first = page.locator('.rec-card').first()
    await expect(first.locator('.rec-num')).toHaveText(/\d\.\d{3}/)
    await expect(first.locator('.rec-reason')).not.toBeEmpty()
    await expect(first.locator('.rec-reason')).toContainText(/好评率|匹配标签|玩家拥有/)
  })

  test('得分拆解：score_breakdown 三段堆叠条 + 拥有量文案（不是销量）', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()

    const first = page.locator('.rec-card').first()
    await expect(first.locator('.rec-break')).toBeVisible()
    await expect(first.locator('.break-bar span')).toHaveCount(3)
    await expect(first.locator('.break-legend')).toContainText('标签匹配 权重 50%')
    await expect(first.locator('.break-legend')).toContainText('好评率 权重 30%')
    await expect(first.locator('.break-legend')).toContainText('拥有量 权重 20%')
    await expect(first.locator('.rec-facts')).toContainText('玩家拥有')
    await expect(first.locator('.rec-facts')).not.toContainText('份')
  })

  test('请求体生效：所选标签命中的推荐带 matched_tags', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()
    // 快捷组合传了 Indie 标签，首条应有 Indie 命中 chip
    await expect(page.locator('.rec-card').first().locator('.tag-chip.cyan')).toContainText('Indie')
  })

  test('仅免费开关：结果全部为免费（$ 价格显示「免费」）', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '免费多人' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()
    const prices = await page.locator('.rec-card .rec-facts .mono:first-child').allInnerTexts()
    expect(prices.length).toBeGreaterThan(0)
    for (const p of prices.slice(0, 5)) expect(p).toContain('免费')
  })

  test('提交空条件：返回全量候选 Top20', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '获取推荐' }).click()
    await expect(page.locator('.result-title')).toContainText('5000')
    await expect(page.locator('.rec-card')).toHaveCount(20)
  })

  test('重置清除结果', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: 'Rogue 系 · ≤$30 · ≥80%' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()
    await page.locator('.form-actions').getByRole('button', { name: '重置' }).click()
    await expect(page.locator('.rec-card')).toHaveCount(0)
    await expect(page.locator('.result-title')).toContainText('设置条件后点击')
  })

  test('推荐条目可跳转到详情', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()
    await page.locator('.rec-card .rec-name').first().click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
    await expect(page.locator('.head .page-title')).toBeVisible()
  })
})
