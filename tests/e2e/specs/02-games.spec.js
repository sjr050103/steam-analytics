import { test, expect } from '../fixtures.js'

test.describe('P2 游戏库（搜索 / 筛选 / 分页）', () => {
  test('默认列表展示 5000 款，表格有数据', async ({ page }) => {
    await page.goto('/games')
    await expect(page).toHaveTitle(/游戏库/)
    await expect(page.getByRole('heading', { name: '游戏库', exact: true })).toBeVisible()
    await expect(page.locator('.result-head')).toContainText('5,000')
    await expect(page.locator('.el-table__row').first()).toBeVisible()
    await expect(page.locator('.el-table__row')).toHaveCount(20)
  })

  test('关键词搜索 hades → 出现 Hades 并在首行', async ({ page }) => {
    await page.goto('/games')
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('hades')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('3')
    await expect(page.locator('.el-table__row').first()).toContainText('Hades')
    // Hades 行有 appid 与好评率
    await expect(page.locator('.el-table__row').first()).toContainText('1145360')
  })

  test('无结果时显示空态文案', async ({ page }) => {
    await page.goto('/games')
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('zzzz-no-such-game')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('0')
    await expect(page.getByText('没有符合条件的游戏')).toBeVisible()
  })

  test('最低好评率筛选：选择 ≥90% 后结果减少', async ({ page }) => {
    await page.goto('/games')
    await expect(page.locator('.result-head')).toContainText('5,000')
    await page.locator('.f-score .el-select__wrapper').click()
    await page.getByRole('option', { name: '≥ 90%' }).click()
    await page.getByRole('button', { name: '搜索' }).click()
    // 好评率 ≥ 0.9 的游戏约 3600 多款，不应再是 5000
    await expect(page.locator('.result-head')).not.toContainText('5,000')
  })

  test('重置后回到全量', async ({ page }) => {
    await page.goto('/games')
    await page.getByPlaceholder('搜索游戏名，如 Hades').fill('hades')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('3')
    await page.locator('.filter-bar').getByRole('button', { name: '重置' }).click()
    await expect(page.locator('.result-head')).toContainText('5,000')
  })

  test('点击行进入详情页', async ({ page }) => {
    await page.goto('/games')
    await page.locator('.el-table__row').first().click()
    await expect(page).toHaveURL(/\/games\/\d+$/)
    await expect(page.locator('.head .page-title')).toBeVisible()
  })

  test('分页第 2 页可切换', async ({ page }) => {
    await page.goto('/games')
    await page.locator('.el-pager li', { hasText: /^2$/ }).click()
    await expect(page.locator('.el-pager li.is-active')).toHaveText('2')
    await expect(page.locator('.el-table__row').first()).not.toContainText('Counter-Strike 2')
  })

  test('分页后封面图仍正常显示（第 2 页 20 张封面，无残留占位）', async ({ page }) => {
    await page.goto('/games')
    await expect(page.locator('.el-table__row')).toHaveCount(20)
    await expect(page.locator('.el-table__row img.cover')).toHaveCount(20)
    const src1 = await page.locator('.el-table__row img.cover').first().getAttribute('src')
    expect(src1).toMatch(/\/steam\/apps\//)

    await page.locator('.el-pager li', { hasText: /^2$/ }).click()
    await expect(page.locator('.el-pager li.is-active')).toHaveText('2')
    await expect(page.locator('.el-table__row')).toHaveCount(20)
    // 第 2 页：封面 <img> 全部换新（src 与第 1 页不同），且真的加载出来了
    const imgs = page.locator('.el-table__row img.cover')
    expect(await imgs.count()).toBeGreaterThanOrEqual(18)
    await expect
      .poll(
        async () =>
          imgs.evaluateAll((els) => els.filter((e) => e.complete && e.naturalWidth > 0).length),
        { timeout: 5000 }
      )
      .toBeGreaterThanOrEqual(18)
    const src2 = await imgs.first().getAttribute('src')
    expect(src2).toMatch(/\/steam\/apps\//)
    expect(src2).not.toBe(src1)
    // 切回第 1 页也正常（当前在第 2 页时，分页条第一项就是第 1 页）
    const firstPageLi = page.locator('.el-pager li').first()
    await expect(firstPageLi).toHaveText('1')
    await firstPageLi.click()
    await expect(page.locator('.el-pager li.is-active')).toHaveText('1')
    expect(await page.locator('.el-table__row img.cover').count()).toBeGreaterThanOrEqual(18)
  })

  test('封面偶发失败会自动重试（前 2 次 abort 后仍加载出来）', async ({ page }) => {
    let failed = 0
    await page.route(/steamstatic\.com/, async (route) => {
      if (failed < 2) {
        failed += 1
        return route.abort()
      }
      return route.fallback()
    })
    await page.goto('/games')
    await expect(page.locator('.el-table__row')).toHaveCount(20)
    await expect
      .poll(
        async () =>
          page
            .locator('.el-table__row img.cover')
            .evaluateAll((els) => els.filter((e) => e.complete && e.naturalWidth > 0).length),
        { timeout: 10000 }
      )
      .toBeGreaterThanOrEqual(18)
    expect(failed).toBe(2)
    await expect(page.locator('.el-table__row .cover--placeholder')).toHaveCount(0)
  })
})
