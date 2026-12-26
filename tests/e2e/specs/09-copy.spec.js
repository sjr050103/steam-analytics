import { test, expect } from '../fixtures.js'

// 批次 3 文案与排版回归（09-copy）：P0/P1 修正的 e2e 验收
test.describe('批次3 文案与排版（C1–C7）', () => {
  test('C1 总览：KPI 标签关系 95,130 条；无内部术语', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.kpi-grid')).toContainText('标签-游戏关系 95,130 条')
    await expect(page.locator('.kpi-grid')).not.toContainText('— 条')
    await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
    const body = await page.locator('body').evaluate((el) => el.innerText)
    for (const w of ['average_forever', '加权前均值', '不能写成', 'games.positive_rate']) {
      expect(body).not.toContain(w)
    }
    expect(body).toContain('只能说明相关，不能解释为因果')
    // 发行集中度 6 个 KPI 排成 3 列 × 2 行（P1-4）
    const cols = await page.locator('.mc-kpis--pub').evaluate((el) => getComputedStyle(el).gridTemplateColumns.split(' ').length)
    expect(cols).toBe(3)
  })

  test('C2 口碑页：无 predicted_class 等开发话术；特别好评档定义只出现 1 次；折叠里是事实修正后的文案', async ({ page }) => {
    await page.goto('/reviews')
    await expect(page.locator('.pred-card')).toHaveCount(2)
    const body = page.locator('body')
    const txt = await body.evaluate((el) => el.innerText)
    for (const w of ['predicted_class', '前端不按', 'label 字段未改', '刷评']) {
      expect(txt).not.toContain(w)
    }
    expect((txt.match(/特别好评档/g) || []).length).toBeLessThanOrEqual(9)
    expect((txt.match(/特别好评档（好评率 ≥ 80%）/g) || []).length).toBeLessThanOrEqual(1)
    // 展开口径说明：长评结论是「好评率」且是 100 款合计（P0-4）
    const cal = page.locator('.caliber').first()
    await cal.locator('summary').click()
    await expect(cal).toContainText('评论越长好评率越低')
    await expect(cal).toContainText('单款方向可不同')
    await expect(cal).not.toContainText('差评占比更高')
  })

  test('C3 详情页 730：品类分隔符、年龄分级未分级、面包屑是游戏名', async ({ page }) => {
    await page.goto('/games/730')
    await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')
    const meta = page.locator('.head-meta')
    // 批次4：品类改为「英文 中文」并排（`Action 动作 · Free To Play 免费游玩`）
    await expect(meta).toContainText('Action 动作 · Free To Play 免费游玩')
    await expect(meta).not.toContainText('Action,Free To Play')
    const crumb = page.locator('.crumb')
    await expect(crumb).not.toContainText('appid')
    await expect(crumb).toContainText('Counter-Strike 2')
    const age = page.locator('.extra-item', { hasText: '年龄分级' })
    await expect(age).toContainText('未分级')
    await expect(age).not.toContainText('0')
  })

  test('C4 全站：.mono 元素文本不含中文（四个路由）', async ({ page }) => {
    const check = async (url, waitFn) => {
      await page.goto(url)
      await waitFn()
      await page.waitForTimeout(200)
      const bad = await page.locator('.mono').evaluateAll((els) =>
        els.map((el) => el.innerText || '').filter((t) => /[\u4e00-\u9fff]/.test(t))
      )
      expect(bad, `mono with Chinese on ${url}: ${JSON.stringify(bad)}`).toEqual([])
    }
    await check('/', async () => {
      await expect(page.locator('.kpi-value').first()).toHaveText('5,000')
      await expect(page.locator('.rank-list li')).toHaveCount(10)
    })
    await check('/games', async () => {
      await expect(page.locator('.el-table__row').first()).toBeVisible()
    })
    await check('/games/730', async () => {
      await expect(page.locator('.head .page-title')).toHaveText('Counter-Strike 2')
      await expect(page.locator('.sim-card')).toHaveCount(10)
    })
    await check('/preference', async () => {
      await expect(page.locator('.field-row .field-val')).toBeVisible()
    })
    await check('/reviews', async () => {
      await expect(page.locator('.gauge-value')).toContainText('+0.527')
    })
  })

  test('C5 偏好页：note-bar 无接口实现术语；结果卡 reason 不重复标签', async ({ page }) => {
    await page.goto('/preference')
    const nb = page.locator('.note-bar')
    for (const w of ['score_breakdown', '422', 'positive_rate', 'owners_mid']) {
      await expect(nb).not.toContainText(w)
    }
    await expect(nb).toContainText('综合得分 = 0.5 × 标签匹配')
    await page.getByRole('button', { name: '独立精品 · ≤$20 · ≥90%' }).click()
    const reason = page.locator('.rec-card').first().locator('.rec-reason')
    await expect(reason).toBeVisible()
    await expect(reason).not.toContainText(/^匹配标签：/)
    // 品类逗号换成「 · 」
    await expect(page.locator('.rec-card').first()).toContainText('·')
  })

  test('C6 1280×800：口碑页不横向滚动，预测卡不越出外框', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 })
    await page.goto('/reviews')
    await expect(page.locator('.pred-card')).toHaveCount(2)
    const sw = await page.evaluate(() => document.documentElement.scrollWidth)
    expect(sw).toBeLessThanOrEqual(1280)
    const ok = await page.evaluate(() => {
      const card = document.querySelector('.pred-card')
      const outer = card && card.closest('.block')
      if (!card || !outer) return false
      return card.getBoundingClientRect().right <= outer.getBoundingClientRect().right + 0.5
    })
    expect(ok).toBe(true)
  })

  test('C7 连接失败文案不暴露 uvicorn / 端口', async ({ page }) => {
    await page.route(/\/api\/analytics\/overview$/, (route) => route.abort('failed'))
    await page.goto('/')
    const alert = page.locator('.el-alert').first()
    await expect(alert).toContainText('无法连接到服务')
    await expect(alert).not.toContainText('uvicorn')
    await expect(alert).not.toContainText('8000')
  })
})
