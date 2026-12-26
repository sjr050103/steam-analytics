import { test, expect } from '../fixtures.js'

// 批次 2 验收：交接第三节 3.1–3.6 + UX 审查 PC 端必改项（U1/U2/U6/U7/U9/U10/U11/U12/U14）
// 编号 N1–N14，与交付说明对应。

test.describe('批次2 · 3.1 + U1 特别好评档 / 档位概率', () => {
  test('N1 口碑页：档位概率 / ≠ 预测好评率 / 特别好评档 / 基准率 72.3%', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.pred-card')).toHaveCount(2)
    const body = page.locator('body')
    await expect(body).toContainText('档位概率')
    await expect(body).toContainText('≠ 预测好评率')
    await expect(body).toContainText('特别好评档')
    await expect(body).toContainText('72.3%')
    await expect(body).toContainText('3,614/5,000')
    await expect(body).toContainText('好评率 ≥ 80%')
    await expect(body).not.toContainText('高口碑')
    await expect(page.locator('.pred-kicker').first()).toHaveText('档位概率')
    await expect(page.locator('.pred-card').first().locator('.pred-label')).toContainText('特别好评档')
    // 批次4 残余 2：定义句改为「好评率 ≥ 80% 记为「特别好评档」」，完整定义串不再出现（≤1 次），简称 ≤9 次
    const txt = await body.innerText()
    expect((txt.match(/特别好评档（好评率 ≥ 80%）/g) || []).length).toBeLessThanOrEqual(1)
    expect((txt.match(/特别好评档/g) || []).length).toBeLessThanOrEqual(9)
  })

  test('N2 详情页 730：档位概率 + 特别好评档 + 基准率；接口 label 未改', async ({ page, request }) => {
    await page.goto('/games/730')
    const card = page.locator('.pred-summary')
    await expect(card).toContainText('档位概率')
    await expect(card).toContainText('≠ 预测好评率')
    await expect(card).toContainText('特别好评档')
    await expect(card).toContainText('72.3%')
    await expect(card).toContainText('3,614/5,000')
    await expect(page.locator('body')).not.toContainText('高口碑')
    // 接口字段未改：label 仍返回「高口碑」
    const r = await request.get('/api/predict/730')
    const j = await r.json()
    expect(j.data.label).toBe('高口碑')
  })
})

test.describe('批次2 · 3.2–3.6', () => {
  test('N3 3.2：已应用筛选只在点搜索后出现', async ({ page }) => {
    await page.goto('/games')
    await expect(page.locator('.result-head')).toContainText('5,000')
    await expect(page.locator('.result-head')).not.toContainText('已应用筛选')
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('hades')
    await expect(page.locator('.result-head')).not.toContainText('已应用筛选')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('已应用筛选')
    await expect(page.locator('.result-head')).toContainText('3')
    await page.locator('.filter-bar').getByRole('button', { name: '重置' }).click()
    await expect(page.locator('.result-head')).not.toContainText('已应用筛选')
    await expect(page.locator('.result-head')).toContainText('5,000')
  })

  test('N4 3.3：偏好推荐拆分条三段按贡献归一、合计 100%', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    const first = page.locator('.rec-card').first()
    await expect(first).toBeVisible()
    const widths = await first
      .locator('.break-bar span')
      .evaluateAll((els) => els.map((e) => parseFloat(e.style.width)))
    expect(widths.length).toBe(3)
    expect(Math.abs(widths.reduce((a, b) => a + b, 0) - 100)).toBeLessThanOrEqual(0.5)
    // 与图例里的三项贡献值比例一致
    const legend = await first.locator('.break-legend').innerText()
    const contrib = [...legend.matchAll(/贡献\s*([\d.]+)/g)].map((m) => Number(m[1]))
    expect(contrib.length).toBe(3)
    const sum = contrib.reduce((a, b) => a + b, 0)
    contrib.forEach((c, i) => {
      expect(Math.abs(widths[i] - (c / sum) * 100)).toBeLessThanOrEqual(0.3)
    })
  })

  test('N5 3.4：评论量趋势占位块已删除，页面无「暂无时间维度数据」', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.gauge-value')).toContainText('+0.527')
    await expect(page.getByText('评论量趋势')).toHaveCount(0)
    await expect(page.getByText('暂无时间维度数据')).toHaveCount(0)
  })

  test('N6 3.5+U2：样本口径注脚（总览 / 游戏库 / 发行年份卡）', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.page-sub')).toContainText('156,468')
    await expect(page.locator('.page-sub')).toContainText('Top 5,000')
    await expect(page.locator('.page-sub')).toContainText('非全市场')
    await expect(page.locator('.page-sub')).toContainText('1,908')
    await expect(page.locator('.grid').first()).toContainText('2026 仅 14 款入库（全市场 34,261 款）')
    // P1-3 去重：总览 note-bar 不再重复样本口径句
    await expect(page.locator('.note-bar')).not.toContainText('入库门槛')

    await page.goto('/games')
    await expect(page.locator('.page-sub')).toContainText('Top 5,000')
    await expect(page.locator('.page-sub')).toContainText('非全市场')
    await expect(page.locator('.note-bar')).toContainText('156,468')
    await expect(page.locator('.note-bar')).toContainText('Top 5,000')
    await expect(page.locator('.note-bar')).toContainText('非全市场')
    await expect(page.locator('.note-bar')).toContainText('入库门槛 1,908 条')
  })

  test('N7 3.6：详情页预测卡入口区分有无评论样本', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.pred-summary .pred-link')).toHaveText('该游戏暂无评论样本')
    await expect(page.locator('.pred-summary a')).toHaveCount(0)
    await page.goto('/games/105600')
    await expect(page.locator('.pred-summary .pred-link')).toHaveText(/查看评论口碑/)
  })
})

test.describe('批次2 · UX 审查 U6/U7/U9/U10/U11/U12/U14', () => {
  test('N8 U6：说明文字 token 提亮，KPI 副标题用 ink-dim', async ({ page }) => {
    await page.goto('/')
    const faint = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue('--ink-faint').trim()
    )
    expect(faint.toLowerCase()).toBe('#7a8ea0')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    const hintColor = await page.locator('.kpi-hint').first().evaluate((el) => getComputedStyle(el).color)
    expect(hintColor).toBe('rgb(138, 157, 174)')
  })

  test('N9 U7：折线 tooltip 输出百分比 1 位小数；无「柱顶为平均好评率」', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    await expect(page.locator('body')).not.toContainText('柱顶为平均好评率')
    const out = await page.locator('.chart-box').evaluateAll((els) => {
      for (const el of els) {
        const chart = el.__echarts
        if (!chart) continue
        const opt = chart.getOption()
        const series = opt.series || []
        if (!series.some((s) => s.name === '平均好评率')) continue
        const tip = Array.isArray(opt.tooltip) ? opt.tooltip[0] : opt.tooltip
        if (!tip || typeof tip.formatter !== 'function') return 'NO_FORMATTER'
        return tip.formatter([
          { axisValueLabel: '$0-4.99', seriesName: '游戏数', value: 1838, marker: '' },
          { axisValueLabel: '$0-4.99', seriesName: '平均好评率', value: 0.8523, marker: '' },
        ])
      }
      return 'NOT_FOUND'
    })
    expect(out).toContain('85.2%')
    expect(out).not.toContain('0.8523')

    // 口碑页长度分布 tooltip 同样为百分比
    await page.goto('/reviews')
    await expect(page.locator('.len-buckets')).toContainText('97.5%')
    const lenOut = await page.locator('[data-chart="length"]').evaluate((el) => {
      const opt = el.__echarts.getOption()
      const tip = Array.isArray(opt.tooltip) ? opt.tooltip[0] : opt.tooltip
      if (!tip || typeof tip.formatter !== 'function') return 'NO_FORMATTER'
      return tip.formatter([
        { axisValueLabel: '<50字', seriesName: '评论条数', value: 300, marker: '' },
        { axisValueLabel: '<50字', seriesName: '该档抽样好评率', value: 0.9748, marker: '' },
      ])
    })
    expect(lenOut).toContain('97.5%')
    expect(lenOut).not.toContain('0.9748')
  })

  test('N10 U9：缩放控件「缩放 / 重置」文案 + 150% 下不截断、表格可横向滚动', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.zoom-label')).toHaveText('缩放')
    await expect(page.locator('.zoom-reset')).toHaveText('重置')
    await page.locator('.zoom-range').evaluate((el) => {
      el.value = '150'
      el.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await expect(page.locator('.zoom-val')).toHaveText('150%')
    const hintStyle = await page.locator('.kpi-hint').first().evaluate((el) => {
      const s = getComputedStyle(el)
      return { overflow: s.overflow, textOverflow: s.textOverflow, whiteSpace: s.whiteSpace }
    })
    expect(hintStyle.textOverflow).not.toBe('ellipsis')
    expect(hintStyle.whiteSpace).toBe('normal')

    await page.goto('/games')
    await expect(page.locator('.el-table__row').first()).toBeVisible()
    const scrollable = await page.locator('.table-scroll').evaluate((el) => el.scrollWidth > el.clientWidth + 1)
    expect(scrollable).toBe(true)

    await page.locator('.zoom-reset').click()
    await expect(page.locator('.zoom-val')).toHaveText('100%')
  })

  test('N11 U10：子接口 500 只影响该卡，可重试恢复', async ({ page }) => {
    const tagRe = /\/api\/analytics\/tags\?/
    await page.route(tagRe, (route) =>
      route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ code: 500, message: '模拟标签接口失败', data: null }),
      })
    )
    await page.goto('/')
    await expect(page.locator('.findings')).toBeVisible()
    const errState = page.locator('.chart-state--error')
    await expect(errState).toContainText('图表加载失败')
    await expect(errState).toContainText('模拟标签接口失败')
    await expect(errState.locator('.chart-retry')).toBeVisible()
    // 其他卡照常渲染
    await expect(page.getByText('好评率分布')).toBeVisible()
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')

    await page.unroute(tagRe)
    await errState.locator('.chart-retry').click()
    await expect(page.locator('.chart-state--error')).toHaveCount(0)
  })

  test('N12 U11：详情页加载占位；相似推荐失败保留旧结果 + 提示', async ({ page }) => {
    await page.route(/\/api\/games\/730$/, async (route) => {
      await new Promise((r) => setTimeout(r, 1200))
      await route.continue()
    })
    await page.goto('/games/730')
    await expect(page.locator('.detail-skeleton')).toBeVisible()
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')
    await page.unroute(/\/api\/games\/730$/)

    // 相似推荐失败：旧 10 条保留 + 轻提示（不整块替换）
    await page.route(/\/api\/recommend\/similar\//, (route) =>
      route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ code: 500, message: '模拟推荐失败', data: null }),
      })
    )
    await page.locator('.diversify-switch .el-switch').click()
    await expect(page.locator('.sim-tip')).toContainText('相似推荐刷新失败')
    await expect(page.locator('.sim-card')).toHaveCount(10)
  })

  test('N13 U12：正文无内部验收术语；口径说明可展开；「发售前」错字已改', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.gauge-value')).toContainText('+0.527')
    const bodyText = await page.locator('body').evaluate((el) => el.innerText)
    for (const w of ['前端显示', '恒为', 'NULL', 'AUC', 'NMF', 'voted_up', '>= n=', '上榜前']) {
      expect(bodyText).not.toContain(w)
    }
    await expect(page.locator('body')).toContainText('发售前预测')
    const firstCal = page.locator('.caliber').first()
    await firstCal.locator('summary').click()
    await expect(firstCal).toContainText('voted_up')

    await page.goto('/games/105600')
    await expect(page.locator('.about-title')).toContainText('商店页原文（英文）')
  })

  test('N14 U14：最低好评率滑块旁实时显示当前值', async ({ page }) => {
    await page.goto('/preference')
    const val = page.locator('.field-row .field-val')
    await expect(val).toHaveText('不限')
    const reqP = page.waitForRequest((r) => r.url().includes('/api/recommend/preference') && r.method() === 'POST')
    await page.getByRole('button', { name: 'Rogue 系 · ≤$30 · ≥80%' }).click()
    expect((await reqP).postDataJSON().min_positive_rate).toBe(0.8)
    await expect(val).toHaveText('≥ 80%')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    await expect(val).toHaveText('≥ 90%')
  })
})

test.describe('批次2 · 可选打磨 U15–U18', () => {
  test('N15 U15：头部字段标签与空值统一（无孤悬分隔符）', async ({ page }) => {
    await page.goto('/games/71250')
    const meta = page.locator('.head-meta')
    await expect(meta).toContainText('开发 / 发行 SEGA')
    await expect(meta).not.toContainText('· ·')
    const txt = (await meta.innerText()).trim()
    expect(txt.endsWith('·')).toBe(false)
    // P1-6：0 显示 0，仅 null 显示 —（71250 的 dlc_count=0 → 显示 0）
    await expect(page.locator('.extra-item', { hasText: 'DLC 数量' })).toContainText('0')

    await page.goto('/games/50')
    await expect(page.locator('.head-meta')).toContainText('开发 Gearbox Software · 发行 Valve')
  })

  test('N16 U16：价格标注美元（USD）', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.kpi-label').filter({ hasText: '平均价格' })).toContainText('USD')
    await expect(page.locator('.note-bar')).toContainText('美元（USD）')
    await page.goto('/games')
    await expect(page.locator('.el-table__header')).toContainText('价格（USD）')
    await expect(page.locator('.note-bar')).toContainText('美元（USD）')
    await page.goto('/preference')
    await expect(page.locator('.note-bar')).toContainText('美元（USD）')
  })

  test('N17 U17：筛选 / 偏好条件进 URL 可还原；后退保留滚动位置', async ({ page }) => {
    await page.goto('/games')
    await expect(page.locator('.result-head')).toContainText('5,000')
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('hades')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('3')
    await expect(page).toHaveURL(/q=hades/)
    // 刷新后可还原
    await page.reload()
    await expect(page.getByPlaceholder('搜索游戏名，如 Hades')).toHaveValue('hades')
    await expect(page.locator('.result-head')).toContainText('3')

    // 分享直链：偏好条件从 URL 还原并自动请求
    await page.goto('/preference?tags=Indie&price_max=20&min_rate=90')
    await expect(page.locator('.rec-card')).toHaveCount(20)
    await expect(page.locator('.result-title')).toContainText('1053')
    await expect(page.locator('.field-row .field-val')).toHaveText('≥ 90%')

    // 后退保留滚动位置（scrollBehavior savedPosition）
    await page.goto('/')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    await page.evaluate(() => window.scrollTo(0, 1200))
    await page.waitForTimeout(300)
    await page.locator('.topbar .nav-link', { hasText: '游戏库' }).click()
    await expect(page).toHaveURL(/\/games/)
    await page.goBack()
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(500)
  })

  test('N18 U18：偏好标签最多选 5 个 + 0 标签回退全站热门提示', async ({ page }) => {
    await page.goto('/preference')
    await expect(page.locator('.field').first()).toContainText('最多选 5 个标签')
    await expect(page.locator('.field').first()).toContainText('未选标签：点「获取推荐」会回退到全站热门')
    // 选 5 个后，其余选项变 disabled（multiple-limit=5），第 6 个选不上
    await page.locator('.field .el-select').first().click()
    const opts = page.getByRole('option')
    await expect(opts.first()).toBeVisible()
    for (let i = 0; i < 5; i++) await opts.nth(i).click()
    await expect(opts.nth(5)).toHaveAttribute('aria-disabled', 'true')
    await page.keyboard.press('Escape')
    const reqP = page.waitForRequest((r) => r.url().includes('/api/recommend/preference') && r.method() === 'POST')
    await page.getByRole('button', { name: '获取推荐' }).click()
    const body = (await reqP).postDataJSON()
    expect(body.tags.length).toBe(5)
  })
})
