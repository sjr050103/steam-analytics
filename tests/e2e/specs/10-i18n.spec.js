import { test, expect } from '../fixtures.js'

// 批次4：标签 / 品类 / 类别 中文并排 + 批次3 残余观察
test.describe('批次4 · 中译并排（I1–I6）+ 左右/残余（L1）', () => {
  test('I1 标签下拉：英文原词 + 中文（游戏库 / 偏好）', async ({ page }) => {
    await page.goto('/games')
    await page.locator('.f-tag .el-select__wrapper').click()
    await page.locator('.f-tag input').fill('Atmospheric')
    await expect(page.getByRole('option', { name: /Atmospheric 氛围/ })).toBeVisible()

    await page.goto('/preference')
    await page.locator('.field .el-select').first().click()
    await page.locator('.field .el-select input').fill('Atmospheric')
    await expect(page.getByRole('option', { name: /Atmospheric 氛围/ })).toBeVisible()
  })

  test('I2 详情页：标签 / 品类 / 类别 / 相似卡标签都是「英文 中文」', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')
    const meta = page.locator('.head-meta')
    await expect(meta).toContainText('Action 动作 · Free To Play 免费游玩')
    // 730 的标签（无 Free to Play 标签，用实际存在的）
    const tags = page.locator('.tag-row').first()
    await expect(tags).toContainText('Action 动作')
    await expect(tags).toContainText('PvP 玩家对战')
    await expect(tags).toContainText('e-sports 电子竞技')
    await expect(page.locator('.cat-row')).toContainText('Steam Trading Cards 集换式卡牌')
    await expect(page.locator('.cat-row')).toContainText('In-App Purchases 应用内购买')
    await expect(page.locator('.cat-row')).toContainText('Valve Anti-Cheat enabled 已启用反作弊')
    // 相似卡共同标签同样双语
    const simFirst = page.locator('.sim-card').first()
    await expect(simFirst.locator('.tag-chip.cyan').first()).toContainText(/[\u4e00-\u9fff]/)
  })

  test('I3 偏好结果卡：命中标签与品类双语', async ({ page }) => {
    await page.goto('/preference')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    const first = page.locator('.rec-card').first()
    await expect(first.locator('.tag-chip.cyan').first()).toContainText('Indie 独立')
    await expect(first.locator('.rec-top')).toContainText('Indie 独立')
  })

  test('I4 游戏库表格品类列：英文 中文 并排（不再是 Action,Free To Play）', async ({ page }) => {
    await page.goto('/games')
    const genres = page.locator('.el-table__row').first().locator('.genres')
    await expect(genres).toContainText('Action 动作 · Free To Play 免费游玩')
    await expect(genres).not.toContainText('Action,Free To Play')
    // 悬停 title 为完整双语
    await expect(genres).toHaveAttribute('title', /Action 动作/)
  })

  test('I5 总览图表：标签榜 / 品类榜轴标签带中文', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    const scan = () =>
      page.locator('.chart-box').evaluateAll((els) => {
        let tagHit = false
        let genreHit = false
        let dup = false
        let greatFull = false
        let richZh = null
        let richEn = null
        for (const el of els) {
          const chart = el.__echarts
          if (!chart) continue
          const opt = chart.getOption()
          const y = opt.yAxis && opt.yAxis[0] ? opt.yAxis[0] : null
          if (!y || !Array.isArray(y.data)) continue
          if (y.data.includes('Singleplayer 单人')) tagHit = true
          if (y.data.includes('Great Soundtrack 优质原声')) greatFull = true
          if (y.data.includes('Indie 独立')) genreHit = true
          if (y.data.includes('2D 2D') || y.data.includes('3D 3D') || y.data.includes('VR VR')) dup = true
          const rich = y.axisLabel && y.axisLabel.rich
          if (rich && rich.zh && rich.en) {
            richZh = rich.zh.color
            richEn = rich.en.color
          }
        }
        return { tagHit, genreHit, dup, greatFull, richZh, richEn }
      })
    // 标签/品类两个子接口是异步加载的，轮询等它们把轴标签渲染出来
    await expect.poll(async () => (await scan()).tagHit, { timeout: 15000 }).toBe(true)
    await expect.poll(async () => (await scan()).genreHit, { timeout: 15000 }).toBe(true)
    const found = await scan()
    // 英文原词 == 中文（2D/3D/VR）不重复；长标签完整进 data（轴用宽度容纳）
    expect(found.dup).toBe(false)
    expect(found.greatFull).toBe(true)
    // 轴标签英文 ink 亮色、中文 dim 浅色（两种文字有区分度）
    expect(found.richEn).toBe('#e6eef5')
    expect(found.richZh).toBe('#8a9dae')
  })

  test('I7 双语颜色区分：标签芯片 / 下拉项里中文用浅色 .zh，与英文主色不同', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')
    const c = await page.locator('.tag-row .tag-chip .zh').first().evaluate((zh) => {
      const en = getComputedStyle(zh.parentElement).color
      const cn = getComputedStyle(zh).color
      return { en, cn }
    })
    expect(c.en).not.toBe(c.cn)
    expect(c.cn).toBe('rgb(157, 177, 194)') // #9db1c2 浅色
    // 下拉选项自定义内容也带 .zh（两种颜色）
    await page.goto('/games')
    await page.locator('.f-tag .el-select__wrapper').click()
    await expect(page.locator('.el-select-dropdown__item .zh').first()).toBeVisible()
    // 游戏库表格品类列也用 .zh 区分
    await page.keyboard.press('Escape')
    await expect(page.locator('.el-table__row .genres .zh').first()).toBeVisible()
  })

  test('I6 批次3 残余：≠ 预测好评率 只出现 1 次；年份卡不再重复 Top 5,000；短词不进 .num', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.pred-card')).toHaveCount(2)
    const txt = await page.locator('body').evaluate((el) => el.innerText)
    expect((txt.match(/≠ 预测好评率/g) || []).length).toBe(1)
    // 定义句改成「好评率 ≥ 80% 记为「特别好评档」」
    expect(txt).toContain('好评率 ≥ 80% 记为「特别好评档」')

    await page.goto('/')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    await expect(page.locator('.grid').first()).not.toContainText('Top 5,000')

    await page.goto('/games/730')
    await expect(page.locator('.price-value')).not.toHaveClass(/\bnum\b/)
    const age = page.locator('.extra-item', { hasText: '年龄分级' }).locator('b')
    await expect(age).not.toHaveClass(/\bnum\b/)

    await page.goto('/preference')
    await expect(page.locator('.page-sub .num')).toHaveCount(0)
  })

  test('L1 口碑页版式：12 列网格（口碑+长度同排 / 预测整宽 / 主题+重要性同排 / 关键词整宽），同行对齐等高', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.pred-card')).toHaveCount(2)
    await expect(page.locator('.gauge-value')).toContainText('+0.527')
    await expect(page.locator('.kw-chip.pos')).toHaveCount(10)
    const r = await page.evaluate(() => {
      const cards = [...document.querySelectorAll('.grid > .block')].map((el) => {
        const b = el.getBoundingClientRect()
        return { x: b.x, right: b.right, top: b.top, bottom: b.bottom, width: b.width, height: b.height }
      })
      const imp = document.querySelector('[data-chart="importance"]')
      return { cards, impInGrid: !!(imp && imp.closest('.grid')) }
    })
    expect(r.cards.length).toBe(6)
    const [a, b, p, t, f, k] = r.cards // 口碑(7) 长度(5) 预测(12) 主题(7) 特征(5) 关键词(12)
    // 行1：评论口碑 + 评论长度分布 同排，顶/底对齐（误差 ≤ 1px）
    expect(Math.abs(a.top - b.top)).toBeLessThanOrEqual(1)
    expect(Math.abs(a.bottom - b.bottom)).toBeLessThanOrEqual(1)
    // 行2：好评率档位预测 单独整宽
    expect(Math.abs(p.x - a.x)).toBeLessThanOrEqual(1)
    expect(Math.abs(p.width - k.width)).toBeLessThanOrEqual(1)
    expect(p.top).toBeGreaterThanOrEqual(b.bottom)
    // 行3：差评主题 + 特征重要性 同排对齐
    expect(Math.abs(t.top - f.top)).toBeLessThanOrEqual(1)
    expect(Math.abs(t.bottom - f.bottom)).toBeLessThanOrEqual(1)
    expect(t.top).toBeGreaterThanOrEqual(p.bottom)
    // 行4：评论关键词 单独整宽
    expect(k.top).toBeGreaterThanOrEqual(t.bottom)
    expect(Math.abs(k.x - a.x)).toBeLessThanOrEqual(1)
    expect(Math.abs(k.width - p.width)).toBeLessThanOrEqual(1)
    // span-7 比 span-5 宽
    expect(a.width).toBeGreaterThan(b.width)
    expect(t.width).toBeGreaterThan(f.width)
    expect(r.impInGrid).toBe(true)
  })
})
