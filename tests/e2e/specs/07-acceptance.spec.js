import { test, expect } from '../fixtures.js'

// 验收修复回归：批次 1–4（BUG-01…21）+ v3.7 插图 + 页面缩放条
// 每条断言对应《交付对齐清单》的「验收判定」列。

async function chartMin(page, selector) {
  return page.locator(selector).evaluate((el) => {
    const opt = el.__echarts && el.__echarts.getOption()
    return opt && opt.yAxis && opt.yAxis[1] ? opt.yAxis[1].min : null
  })
}

test.describe('验收修复 批次1+2', () => {
  test('BUG-01 免费多人预设：使用真实标签 Free to Play → 657 款候选，首卡 Unturned 0.958', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '免费多人' }).click()
    await expect(page.locator('.result-title')).toContainText('657')
    const first = page.locator('.rec-card').first()
    await expect(first.locator('.rec-name')).toHaveText('Unturned')
    await expect(first.locator('.rec-num')).toHaveText('0.958')
    await expect(first.locator('.rec-tags')).toContainText('Free to Play')
    // 请求体里的标签必须是库内真实大小写
    const req = page.waitForRequest((r) => r.url().includes('/api/recommend/preference') && r.method() === 'POST')
    await page.getByRole('button', { name: '免费多人' }).click()
    const body = (await req).postDataJSON()
    expect(body.tags).toEqual(['Multiplayer', 'Free to Play'])
    expect(body.free_only).toBe(true)
  })

  test('BUG-02 长度分布右轴 min 数据驱动：275850 的 45% 档位不再被裁掉', async ({ page }) => {
    await page.goto('/reviews?appid=275850')
    await expect(page.locator('.len-buckets')).toContainText('45.0%')
    await expect.poll(() => chartMin(page, '[data-chart="length"]')).toBeLessThanOrEqual(0.45)
    await expect.poll(() => chartMin(page, '[data-chart="length"]')).toBe(0.4)

    // 回归：默认 105600 的右轴按数据从 0.9 起，不显示大片空白
    await page.goto('/reviews?appid=105600')
    await expect(page.locator('.len-buckets')).toContainText('97.5%')
    await expect.poll(() => chartMin(page, '[data-chart="length"]')).toBe(0.9)
  })

  test('BUG-03 预设前先清空：改过的 price_min/top 不会残留（独立精品 1,053 / top=20）', async ({ page }) => {
    await page.goto('/preference')
    await page.getByPlaceholder('最低').fill('10')
    await page.locator('.field', { hasText: '返回条数' }).locator('input').fill('5')
    const reqP = page.waitForRequest((r) => r.url().includes('/api/recommend/preference') && r.method() === 'POST')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    const body = (await reqP).postDataJSON()
    expect(body.price_min).toBeUndefined()
    expect(body.top).toBe(20)
    expect(body.price_max).toBe(20)
    expect(body.min_positive_rate).toBe(0.9)
    expect(body.tags).toEqual(['Indie'])
    await expect(page.locator('.result-title')).toContainText('1053')
    await expect(page.locator('.rec-card')).toHaveCount(20)
    await expect(page.locator('.field', { hasText: '返回条数' }).locator('input')).toHaveValue('20')

    // 免费多人：top 也回到 20（此前若改过 top=5 会残留）
    await page.locator('.field', { hasText: '返回条数' }).locator('input').fill('5')
    const reqP2 = page.waitForRequest((r) => r.url().includes('/api/recommend/preference') && r.method() === 'POST')
    await page.getByRole('button', { name: '免费多人' }).click()
    expect((await reqP2).postDataJSON().top).toBe(20)
  })

  test('BUG-04 偏好推荐连点：慢响应不覆盖最后一次结果', async ({ page }) => {
    let n = 0
    await page.route('**/api/recommend/preference', async (route) => {
      n += 1
      if (n === 1) await new Promise((r) => setTimeout(r, 1500))
      await route.continue()
    })
    await page.goto('/preference')
    await page.getByRole('button', { name: 'Rogue 系 · ≤$30 · ≥80%' }).click()
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    await expect(page.locator('.result-title')).toContainText('1053')
    // 等慢的第一次响应也回来之后，结果仍应是最后一次（独立精品）
    await page.waitForTimeout(1800)
    await expect(page.locator('.result-title')).toContainText('1053')
    await expect(page.locator('.rec-card').first().locator('.tag-chip.cyan')).toContainText('Indie')
  })

  test('BUG-04 游戏库快搜连点：最终列表对应最后一次搜索', async ({ page }) => {
    await page.goto('/games')
    await expect(page.locator('.result-head')).toContainText('5,000')
    let n = 0
    await page.route(/\/api\/games\?/, async (route) => {
      n += 1
      if (n === 1) await new Promise((r) => setTimeout(r, 1500))
      await route.continue()
    })
    const q = page.getByPlaceholder('搜索游戏名，如 Hades')
    await q.fill('hades')
    await q.press('Enter')
    await q.fill('terraria')
    await q.press('Enter')
    await expect(page.locator('.el-table__row')).toHaveCount(1)
    await expect(page.locator('.el-table__row').first()).toContainText('Terraria')
    await page.waitForTimeout(1800)
    await expect(page.locator('.el-table__row')).toHaveCount(1)
    await expect(page.locator('.el-table__row').first()).toContainText('Terraria')
  })

  test('BUG-05 全站不出现「销量」', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()
    await expect(page.locator('body')).not.toContainText('销量')

    await page.goto('/reviews')
    await expect(page.locator('.gauge-value')).toContainText('+0.527')
    await expect(page.locator('body')).not.toContainText('销量')
  })

  test('BUG-06 预测卡读 decision_threshold：区分「目标 0.8」与「判定阈值 0.5」', async ({ page }) => {
    await page.goto('/reviews?appid=311210')
    await expect(page.locator('.pred-card')).toHaveCount(2)
    const full = page.locator('.pred-card').first()
    const pre = page.locator('.pred-card').nth(1)
    await expect(full.locator('.pred-value')).toContainText('97.0%')
    await expect(pre.locator('.pred-value')).toContainText('63.8%')
    // 63.8% ≥ 判定阈值 0.5 → 特别好评档（不是按 0.8 切的）
    await expect(pre.locator('.pred-label')).toContainText('特别好评档')
    await expect(full.locator('.pred-threshold')).toContainText('好评率 ≥ 80%')
    await expect(full.locator('.pred-threshold')).toContainText('判定阈值 0.5')
    await expect(pre.locator('.pred-threshold')).toContainText('判定阈值 0.5')
    await expect(page.locator('body')).not.toContainText('即好评率 80%')
    await expect(page.locator('body')).not.toContainText('高口碑')
  })

  test('BUG-07 标签下拉取全 462 个（top=500）：Action Roguelike 可选', async ({ page }) => {
    const respP = page.waitForResponse(
      (r) => r.url().includes('/api/analytics/tags') && r.url().includes('top=500')
    )
    await page.goto('/games')
    const resp = await respP
    expect((await resp.json()).data.length).toBe(462)

    await page.locator('.f-tag .el-select__wrapper').click()
    await page.locator('.f-tag input').fill('Action Roguelike')
    await expect(page.getByRole('option', { name: /Action Roguelike/ })).toBeVisible()
    await page.getByRole('option', { name: /Action Roguelike/ }).click()
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('197')
  })

  test('BUG-07 偏好页标签同样 top=500（462 个）', async ({ page }) => {
    const respP = page.waitForResponse(
      (r) => r.url().includes('/api/analytics/tags') && r.url().includes('top=500')
    )
    await page.goto('/preference')
    const resp = await respP
    expect((await resp.json()).data.length).toBe(462)
  })

  test('BUG-12 详情页口碑预测卡：/games/730 可见 89.3% / 96.0% + 标签 + 入口', async ({ page }) => {
    await page.goto('/games/730')
    const card = page.locator('.pred-summary')
    await expect(card).toBeVisible()
    await expect(card).toContainText('89.3%')
    await expect(card).toContainText('96.0%')
    await expect(card).toContainText('特别好评档')
    await expect(card).toContainText('档位概率 ≥ 50%')
    await expect(card).toContainText('基准率 72.3%')
    // P1-6：无评论样本的 730 不再给可点入口，显示「该游戏暂无评论样本」
    await expect(card.locator('a')).toHaveCount(0)
    await expect(card).toContainText('该游戏暂无评论样本')
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')

    // 有样本的 105600 保留可点入口
    await page.goto('/games/105600')
    const link = page.locator('.pred-summary a')
    await expect(link).toHaveText(/查看评论口碑/)
    await expect(link).toHaveAttribute('href', '/reviews?appid=105600')
  })
})

test.describe('验收修复 批次3+4', () => {
  test('BUG-08 免费游戏价格下方不再显示「免费游戏 / 现价（美元）」，折扣游戏仍显示原价折扣', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.price-block')).toContainText('价格')
    await expect(page.locator('.price-block')).not.toContainText('免费游戏')
    await expect(page.locator('.price-block')).not.toContainText('现价（美元）')

    await page.goto('/games/105600')
    await expect(page.locator('.price-block')).not.toContainText('现价（美元）')

    await page.goto('/games/218620')
    await expect(page.locator('.price-block')).toContainText('原价 $9.99 · 折扣 50%')
  })

  test('BUG-09 下拉项写「样本 500 条」而非「评论 500」', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.picker-select')).toContainText('Terraria')
    await page.locator('.picker-select').click()
    await page.locator('.picker-select input').fill('Terraria')
    const opt = page.getByRole('option', { name: /Terraria/ })
    await expect(opt).toContainText('样本 500 条')
    await expect(opt).not.toContainText('评论 500')
    await expect(page.locator('body')).not.toContainText('评论 500')
  })

  test('BUG-10 无样本 / 不存在的 appid：选择框不显示裸数字', async ({ page }) => {
    await page.goto('/reviews?appid=730')
    await expect(page.locator('.empty-card')).toContainText('暂无评论样本')
    await expect(page.locator('.picker-select')).toContainText('Counter-Strike 2（暂无样本）')

    await page.goto('/reviews?appid=999999')
    await expect(page.locator('.empty-card')).toContainText('没有找到')
    await expect(page.locator('.picker-select')).toContainText('appid 999999')
  })

  test('BUG-11 一致率注 n 统一千分位 50,000', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.gauge-note')).toContainText('n=50,000')
    await expect(page.locator('.gauge-note')).not.toContainText('5.0 万')
    await expect(page.locator('body')).not.toContainText('n=50000')
  })

  test('BUG-13 错误/空态不再暴露英文 Pydantic 原文与开发术语', async ({ page }) => {
    await page.goto('/games/abc')
    const alert = page.locator('.el-alert').first()
    await expect(alert).toBeVisible()
    await expect(alert).toContainText('游戏编号格式不正确')
    await expect(page.locator('body')).not.toContainText('Input should')
    await expect(page.locator('body')).not.toContainText('Value error')

    await page.goto('/reviews?appid=730')
    await expect(page.locator('.empty-card')).toContainText('该游戏暂无评论样本')
    await expect(page.locator('body')).not.toContainText('topics 为 []')
    await expect(page.locator('body')).not.toContainText('情感分为 null')
  })

  test('BUG-14 得分拆解图例标明「权重」「贡献」', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    const legend = page.locator('.rec-card').first().locator('.break-legend')
    await expect(legend).toContainText('权重 50%')
    await expect(legend).toContainText('贡献')
    await expect(legend).toContainText('权重 30%')
    await expect(legend).toContainText('权重 20%')
  })

  test('BUG-15 评论样本入口：先缓存 reviews/games，无样本游戏不显示「看评论口碑」', async ({ page }) => {
    const reviewGameReqs = []
    page.on('request', (r) => {
      if (r.url().includes('/api/analytics/reviews/games')) reviewGameReqs.push(r.url())
    })
    await page.goto('/games')
    await expect(page.locator('.el-table__row').first()).toBeVisible()
    await page.locator('.el-table__row').first().click()
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')
    await expect(page.getByRole('button', { name: /看这款游戏的评论口碑/ })).toHaveCount(0)

    // 回到游戏库 → 进 Terraria（有样本）→ 出现按钮
    await page.locator('.topbar .nav-link', { hasText: '游戏库' }).click()
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('terraria')
    await page.getByRole('button', { name: '搜索' }).click()
    await page.locator('.el-table__row').first().click()
    await expect(page.locator('.head .page-title')).toHaveText('Terraria')
    await expect(page.getByRole('button', { name: /看这款游戏的评论口碑/ })).toBeVisible()
    // 两次进详情只拉一次 reviews/games（Promise 缓存）
    expect(reviewGameReqs.length).toBe(1)
  })

  test('BUG-16 特征重要性 y 轴为中文名（tooltip 保留原字段）', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.gauge-value')).toContainText('+0.527')
    await expect
      .poll(() =>
        page.locator('[data-chart="importance"]').evaluate((el) => {
          const opt = el.__echarts && el.__echarts.getOption()
          return opt && opt.yAxis && opt.yAxis[0] ? opt.yAxis[0].data.join('|') : ''
        })
      )
      .toContain('平均游玩时长')
    const labels = await page.locator('[data-chart="importance"]').evaluate((el) => el.__echarts.getOption().yAxis[0].data)
    expect(labels).not.toContain('average_forever')
  })

  test('BUG-17 首屏核心发现卡：1440×900 可见，数字来自接口，锚点可跳洞察', async ({ page }) => {
    await page.goto('/')
    const findings = page.locator('.findings')
    await expect(findings).toBeVisible()
    await expect(findings).toContainText('84.3%')
    await expect(findings).toContainText('HHI')
    await expect(findings).toContainText('228')
    await expect(findings).toContainText('Pearson')
    await expect(findings).toContainText('AI')
    const box = await findings.boundingBox()
    expect(box.y).toBeLessThan(900)
    await findings.locator('a.findings-link').click()
    await expect(page).toHaveURL(/#insights$/)
  })

  test('BUG-18 后退保留状态：游戏库筛选 + 偏好推荐结果', async ({ page }) => {
    await page.goto('/games')
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('hades')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('3')
    await page.locator('.el-table__row').first().click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
    await page.goBack()
    // U17 起筛选条件会写进 URL query（q=hades），后退时 URL 带 query 属预期
    await expect(page).toHaveURL(/\/games\?q=hades$/)
    await expect(page.getByPlaceholder('搜索游戏名，如 Hades')).toHaveValue('hades')
    await expect(page.locator('.result-head')).toContainText('3')

    await page.goto('/preference')
    await page.getByRole('button', { name: 'Rogue 系 · ≤$30 · ≥80%' }).click()
    await expect(page.locator('.rec-card').first()).toBeVisible()
    await page.locator('.rec-card .rec-name').first().click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
    await page.goBack()
    await expect(page.locator('.rec-card').first()).toBeVisible()
  })

  test('BUG-19 口碑页有「查看该游戏详情 →」并跳转详情', async ({ page }) => {
    await page.goto('/reviews?appid=105600')
    const link = page.locator('.picker-detail-link')
    await expect(link).toBeVisible()
    await link.click()
    await expect(page).toHaveURL(/\/games\/105600$/)
    await expect(page.locator('.head .page-title')).toHaveText('Terraria')
  })

  test('BUG-20 窄屏 KPI 提示不截断（390 宽允许换行）', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    const ws = await page.locator('.kpi-hint').first().evaluate((el) => getComputedStyle(el).whiteSpace)
    expect(ws).toBe('normal')
  })

  test('BUG-21 非法 appid 回退后地址栏同步为实际 appid', async ({ page }) => {
    await page.goto('/reviews?appid=abc')
    await expect(page).toHaveURL(/appid=105600/)
    await expect(page.locator('.picker-select')).toContainText('Terraria')
  })
})

test.describe('v3.7 插图 + 页面缩放条', () => {
  test('插图：游戏库封面 / 总览榜单封面', async ({ page }) => {
    await page.goto('/games')
    const cover = page.locator('img.cover').first()
    await expect(cover).toBeVisible()
    await expect(cover).toHaveAttribute('src', /\/steam\/apps\//)

    await page.goto('/')
    const rankCover = page.locator('.rank-list img.rank-cover').first()
    await expect(rankCover).toBeVisible()
    await expect(rankCover).toHaveAttribute('src', /\/steam\/apps\//)
  })

  test('详情页插图轮播：封面 + 3 截图，箭头 / 圆点 / 自动滚动', async ({ page }) => {
    await page.goto('/games/730')
    const slides = page.locator('.carousel-slide')
    await expect(slides).toHaveCount(4)
    await expect(slides.nth(0).locator('img')).toHaveAttribute('src', /\/730\/header/)
    await expect(slides.nth(1).locator('img')).toHaveAttribute('src', /\/730\/ss_/)
    await expect(page.locator('.carousel-tag').first()).toHaveText('封面')
    await expect(page.locator('.carousel-count')).toHaveText('1 / 4')
    await expect(page.locator('.carousel-dot')).toHaveCount(4)
    // 轮播框在卡片内水平居中（左右留白相等）
    const offCenter = await page.locator('.carousel-viewport').evaluate((vp) => {
      const card = vp.closest('.media-card')
      const v = vp.getBoundingClientRect()
      const c = card.getBoundingClientRect()
      return Math.abs((v.left - c.left) - (c.right - v.right))
    })
    expect(offCenter).toBeLessThanOrEqual(2)

    await page.getByRole('button', { name: '下一张' }).click()
    await expect(page.locator('.carousel-count')).toHaveText('2 / 4')
    await page.getByRole('button', { name: '上一张' }).click()
    await expect(page.locator('.carousel-count')).toHaveText('1 / 4')
    await page.getByRole('button', { name: '第 4 张' }).click()
    await expect(page.locator('.carousel-count')).toHaveText('4 / 4')

    // 鼠标移开后 5 秒自动滚动：4 / 4 → 1 / 4
    await page.mouse.move(5, 5)
    await expect.poll(async () => page.locator('.carousel-count').innerText(), { timeout: 8000 }).toBe('1 / 4')
  })

  test('插图占位：缺封面 91700 首张为占位；封面 404 时降级占位', async ({ page }) => {
    await page.goto('/games/91700')
    await expect(page.locator('.head .page-title')).toBeVisible()
    await expect(page.locator('.carousel-slide')).toHaveCount(4)
    await expect(page.locator('.carousel-slide').nth(0).locator('img')).toHaveCount(0)
    await expect(page.locator('.carousel-slide').nth(0).locator('.media-banner--placeholder')).toBeVisible()
    await expect(page.locator('.carousel-slide img')).toHaveCount(3)

    // 封面请求 404 → @error 兜底为占位
    await page.route(/\/730\/header/, (route) => route.fulfill({ status: 404, body: '' }))
    await page.goto('/games/730')
    await expect(page.locator('.carousel-slide').nth(0).locator('.media-banner--placeholder')).toBeVisible()
    await expect(page.locator('.carousel-slide img')).toHaveCount(3)
  })

  test('页面缩放条：按钮 / 滑块生效，100% 重置，刷新后仍记住', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.zoom-val')).toHaveText('100%')

    await page.getByRole('button', { name: '放大' }).click()
    await expect(page.locator('.zoom-val')).toHaveText('110%')
    await expect(page.locator('html')).toHaveAttribute('style', /zoom:\s*110%/)

    await page.locator('.zoom-range').evaluate((el) => {
      el.value = '120'
      el.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await expect(page.locator('.zoom-val')).toHaveText('120%')
    await expect(page.locator('html')).toHaveAttribute('style', /zoom:\s*120%/)

    await page.reload()
    await expect(page.locator('.zoom-val')).toHaveText('120%')
    await expect(page.locator('html')).toHaveAttribute('style', /zoom:\s*120%/)

    await page.locator('.zoom-reset').click()
    await expect(page.locator('.zoom-val')).toHaveText('100%')
  })
})
