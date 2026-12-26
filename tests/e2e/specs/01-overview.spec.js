import { test, expect } from '../fixtures.js'

test.describe('P1 市场总览', () => {
  test('加载总览：KPI 与各图表容器出现，无接口报错', async ({ page }) => {
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))

    await page.goto('/')
    await expect(page).toHaveTitle(/市场总览/)
    await expect(page.getByRole('heading', { name: 'Steam 游戏市场观测台' })).toBeVisible()

    // 6 个 KPI：先等数据到位（占位是 "—"）再读文本，避免接口未返回就断言的竞态
    await expect(page.locator('.kpi')).toHaveCount(6)
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    const kpiText = await page.locator('.kpi-grid').innerText()
    expect(kpiText).toContain('5,000')
    expect(kpiText).toContain('462')
    // P0-1 回归：标签-游戏关系条数来自 /api/analytics/tags 求和，不能是「— 条」
    await expect(page.locator('.kpi-grid')).toContainText('标签-游戏关系 95,130 条')
    await expect(page.locator('.kpi-grid')).not.toContainText('— 条')

    // 图表 canvas 渲染（标签 Top15 / 好评率分布 / 价格带 / 品类 / 年份 / 媒体评分 / 发行商 / AI / AI 年份）
    await expect(page.locator('.chart-box canvas')).toHaveCount(9)

    // 卡片标题
    await expect(page.getByText('热门标签 Top 15')).toBeVisible()
    await expect(page.getByText('好评率分布')).toBeVisible()
    await expect(page.getByText('价格带分布')).toBeVisible()
    await expect(page.getByText('Top 10 品类')).toBeVisible()
    await expect(page.getByText('媒体评分 vs 玩家口碑')).toBeVisible()
    await expect(page.getByText('发行商集中度', { exact: true })).toBeVisible()
    await expect(page.getByText('AI 使用披露', { exact: true })).toBeVisible()

    // 市场洞察指标：先等接口数据渲染出来（第一条 KPI 到位）再整段读文本
    await expect(page.locator('.mc-kpi b').first()).toHaveText('1,930')
    const insight = await page.locator('.grid').last().innerText()
    expect(insight).toContain('1,930')
    expect(insight).toContain('0.5209')
    expect(insight).toContain('2,369')
    expect(insight).toContain('228.2')
    expect(insight).toContain('109')

    // 无 error 弹窗、无控制台报错
    await expect(page.locator('.el-alert')).toHaveCount(0)
    expect(errors).toEqual([])
  })

  test('市场洞察：口径红线提示存在（Metacritic 仅 1930 款、HHI 低集中度、AI 相关非因果）', async ({ page }) => {
    await page.goto('/')
    const grid = page.locator('.grid').last()
    await expect(grid.locator('.mini-note').first()).toContainText('不代表全市场')
    await expect(grid.locator('.mini-note').nth(1)).toContainText('低集中度')
    await expect(grid.locator('.mini-note').nth(2)).toContainText('相关')
  })

  test('榜单可按维度切换，点击条目进入详情', async ({ page }) => {
    await page.goto('/')
    const rank = page.locator('.rank-list li')
    await expect(rank.first()).toBeVisible()
    await expect(rank).toHaveCount(10)

    // 默认按评论数：第一名为 Counter-Strike 2
    await expect(rank.first()).toContainText('Counter-Strike 2')

    // 切换按好评率
    await page.getByText('按好评率', { exact: true }).click()
    await expect(rank.first()).not.toContainText('Counter-Strike 2')
    await expect(rank.first().locator('.rank-meta')).toContainText('%')

    // 切换按在线
    await page.getByText('按在线', { exact: true }).click()
    await expect(rank.first().locator('.rank-meta')).toContainText('在线')

    // 点击榜单项进入详情
    await rank.first().locator('a.rank-name').click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
    await expect(page.locator('.page-title')).toBeVisible()
  })

  test('口径提示条可见', async ({ page }) => {
    await page.goto('/')
    const note = page.locator('.note-bar')
    await expect(note).toContainText('好评率 = positive / (positive + negative)')
    await expect(note).toContainText('2026-12-20 快照')
  })
})
