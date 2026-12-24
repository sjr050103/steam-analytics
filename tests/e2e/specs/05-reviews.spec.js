import { test, expect } from '@playwright/test'

test.describe('P4 口碑与预测', () => {
  test('默认加载 Terraria：情感分布、情感分、长度分布、差评词、预测与特征重要性', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page).toHaveTitle(/口碑与预测/)
    await expect(page.getByRole('heading', { name: '口碑与预测', exact: true })).toBeVisible()

    // 默认选中有评论的第一款（105600 Terraria）
    await expect(page.locator('.picker-select')).toContainText('Terraria')

    // 情感分布：487 / 13（抽样 500 条）
    const sentiment = page.locator('.mini').first()
    await expect(sentiment).toContainText('487')
    await expect(sentiment).toContainText('13')
    await expect(sentiment).toContainText('抽样 500 条')

    // 情感分（VADER）: +0.527
    await expect(page.locator('.gauge-value')).toContainText('+0.527')

    // 长度分布：4 档
    await expect(page.locator('.mini.full').first()).toContainText('<50字')
    await expect(page.locator('.mini.full').first()).toContainText('500字+')

    // 差评关键词：10 个 chip
    await expect(page.locator('.kw-chip')).toHaveCount(10)

    // trend 空状态
    await expect(page.getByText('暂无时间维度数据')).toBeVisible()
    await expect(page.locator('.trend-empty')).toContainText('trend 恒为 []')

    // 预测：概率 / 档位 / 特征重要性
    await expect(page.locator('.pred-value')).toContainText('%')
    await expect(page.locator('.pred-label')).toContainText('高口碑')
    await expect(page.locator('.pred-prob')).toContainText('阈值 0.8')
    await expect(page.locator('.block').last().locator('.chart-box canvas')).toHaveCount(1)

    // 口径红线文案存在
    await expect(page.locator('.redline')).toContainText('抽样 500 条')
    await expect(page.locator('.redline')).toContainText('不写「刷评/水军」')
  })

  test('切换游戏（PAYDAY 2，appid 218620）→ 情感与预测数据随之更新', async ({ page }) => {
    await page.goto('/reviews')
    await page.locator('.picker-select').click()
    await page.getByRole('option', { name: /PAYDAY 2/ }).click()
    await expect(page.locator('.picker-select')).toContainText('PAYDAY 2')
    await expect(page).toHaveURL(/appid=218620/)
    // 情感分布不同（353 / 147），验证不是静态渲染
    const sentiment = page.locator('.mini').first()
    await expect(sentiment).toContainText('353')
    await expect(sentiment).toContainText('147')
    await expect(page.locator('.pred-value')).toContainText('%')
  })

  test('URL 带 appid 直接进入：appid=105600', async ({ page }) => {
    await page.goto('/reviews?appid=105600')
    await expect(page.locator('.picker-select')).toContainText('Terraria')
    await expect(page.locator('.pred-label')).toContainText('高口碑')
  })

  test('无评论的 appid（404 空态）', async ({ page }) => {
    await page.goto('/reviews?appid=999999999')
    await expect(page.locator('.empty-card')).toBeVisible()
    await expect(page.locator('.empty-card')).toContainText('没有找到这款游戏的评论数据')
  })
})
