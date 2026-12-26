import { test, expect } from '../fixtures.js'

test.describe('P4 口碑与预测', () => {
  test('默认加载 Terraria：情感分布、情感分、长度分布、双词表、主题、预测与样本', async ({ page }) => {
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

    // 长度分布：4 档（.mini.full 第 1 个）
    const miniAll = page.locator('.mini.full')
    await expect(miniAll.first()).toContainText('<50字')
    await expect(miniAll.first()).toContainText('500字+')

    // 好评关键词 10 个 + 差评关键词 10 个
    await expect(page.locator('.kw-chip.pos')).toHaveCount(10)
    await expect(page.locator('.kw-chip:not(.pos)')).toHaveCount(10)

    // 差评主题图存在（Terraria 有差评主题）
    await expect(page.getByText('差评主题占比')).toBeVisible()

    // 评论量趋势占位块已删除（3.4），不再出现
    await expect(page.getByText('评论量趋势')).toHaveCount(0)
    await expect(page.getByText('暂无时间维度数据')).toHaveCount(0)

    // 预测：两个卡片（综合 + 发售前），概率 / 档位 / 阈值
    await expect(page.locator('.pred-card')).toHaveCount(2)
    await expect(page.locator('.pred-card').first().locator('.pred-value')).toContainText('%')
    await expect(page.locator('.pred-card').first().locator('.pred-label')).toContainText('特别好评档')
    await expect(page.locator('.pred-card').first().locator('.pred-threshold')).toContainText('好评率 ≥ 80%')
    await expect(page.locator('.pred-card').first().locator('.pred-threshold')).toContainText('档位概率 ≥ 50%')
    await expect(page.locator('.pred-card').nth(1)).toContainText('发售前预测')
    await expect(page.locator('.pred-card').nth(1).locator('.pred-value')).toContainText('%')

    // 真实评论样本卡片
    await expect(page.getByText('玩家怎么说')).toBeVisible()
    await expect(page.locator('.sample-item').first()).toBeVisible()

    // 口径红线（P0-3 后只留抽样与差异；措辞规范/一致率搬进折叠「口径说明」）
    await expect(page.locator('.redline')).toContainText('抽样 500 条')
    await expect(page.locator('.redline')).toContainText('4.27')
    await expect(page.locator('.redline')).not.toContainText('刷评')
    const cal = page.locator('.caliber').first()
    await cal.locator('summary').click()
    await expect(cal).toContainText('不写「刷评 / 水军」')
    await expect(cal).toContainText('74.0%')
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
    await expect(page.locator('.pred-card').first().locator('.pred-value')).toContainText('%')
  })

  test('URL 带 appid 直接进入：appid=105600', async ({ page }) => {
    await page.goto('/reviews?appid=105600')
    await expect(page.locator('.picker-select')).toContainText('Terraria')
    await expect(page.locator('.pred-card').first().locator('.pred-label')).toContainText('特别好评档')
  })

  test('无评论样本的游戏（730，200 空数据）→ 显示空态而不是报错', async ({ page }) => {
    await page.goto('/reviews?appid=730')
    const empty = page.locator('.empty-card')
    await expect(empty).toBeVisible()
    await expect(empty).toContainText('暂无评论样本')
    await expect(page.locator('.el-alert')).toHaveCount(0)
  })

  test('不存在的 appid（404 空态）', async ({ page }) => {
    await page.goto('/reviews?appid=999999999')
    await expect(page.locator('.empty-card')).toBeVisible()
    await expect(page.locator('.empty-card')).toContainText('没有找到这款游戏的评论数据')
  })

  test('下拉为 100 款有评论的游戏', async ({ page }) => {
    await page.goto('/reviews')
    await page.locator('.picker-select').click()
    // el-select 虚拟化只渲染部分 option，用输入过滤验证：输入 Terraria 能命中
    await page.locator('.picker-select input').fill('Terraria')
    await expect(page.getByRole('option', { name: /Terraria/ })).toBeVisible()
    await page.keyboard.press('Escape')
  })
})
