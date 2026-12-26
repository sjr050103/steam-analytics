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
    await page.getByPlaceholder('搜索游戏名，如 Hades / Terraria').fill('hades')
    await page.getByRole('button', { name: '搜索' }).click()
    await expect(page.locator('.result-head')).toContainText('3')
    await expect(page.locator('.el-table__row').first()).toContainText('Hades')
    // Hades 行有 appid 与好评率
    await expect(page.locator('.el-table__row').first()).toContainText('1145360')
  })

  test('无结果时显示空态文案', async ({ page }) => {
    await page.goto('/games')
    await page.getByPlaceholder('搜索游戏名，如 Hades / Terraria').fill('zzzz-no-such-game')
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
    await page.getByPlaceholder('搜索游戏名，如 Hades / Terraria').fill('hades')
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
})
