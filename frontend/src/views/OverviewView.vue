<template>
  <div class="page overview">
    <div class="page-head">
      <div>
        <div class="eyebrow">MARKET OVERVIEW · 01</div>
        <h1 class="page-title">Steam 游戏市场观测台</h1>
        <p class="page-sub">
          5,000 款游戏、462 个标签、7 个价格带的分布一览。所有好评率为全量口径（games.positive_rate），数据快照 2026-12-20。
        </p>
      </div>
      <router-link to="/games">
        <el-button type="primary" plain>进入游戏库 →</el-button>
      </router-link>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

    <!-- KPI 条 -->
    <section class="kpi-grid" v-loading="loading">
      <div class="kpi card" v-for="k in kpis" :key="k.label">
        <div class="kpi-label">{{ k.label }}</div>
        <div class="kpi-value num">{{ k.value }}</div>
        <div class="kpi-hint">{{ k.hint }}</div>
      </div>
    </section>

    <!-- 图表区 -->
    <section class="grid">
      <div class="card span-7">
        <div class="card-title">
          <span>热门标签 Top 15</span>
          <small>覆盖游戏数 · 柱顶为平均好评率</small>
        </div>
        <ChartBox :option="tagOption" height="360px" />
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>好评率分布</span>
          <small>5 档 · 区间计数</small>
        </div>
        <ChartBox :option="rateOption" height="360px" />
      </div>

      <div class="card span-7">
        <div class="card-title">
          <span>价格带分布</span>
          <small>7 档固定顺序 · 柱=游戏数，折线=平均好评率</small>
        </div>
        <ChartBox :option="priceOption" height="320px" />
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>Top 10 品类</span>
          <small>一个游戏可计入多个品类</small>
        </div>
        <ChartBox :option="genreOption" height="320px" />
      </div>

      <div class="card span-7">
        <div class="card-title">
          <span>发行年份趋势</span>
          <small>1997–2026 · 柱=游戏数，折线=平均好评率</small>
        </div>
        <ChartBox :option="yearOption" height="300px" />
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>榜单 Top 10</span>
          <el-radio-group v-model="topBy" size="small" @change="loadTop">
            <el-radio-button value="reviews">按评论数</el-radio-button>
            <el-radio-button value="positive_rate">按好评率</el-radio-button>
            <el-radio-button value="ccu">按在线</el-radio-button>
          </el-radio-group>
        </div>
        <ul class="rank-list">
          <li v-for="(g, i) in topGames" :key="g.appid">
            <span class="rank-idx mono">{{ String(i + 1).padStart(2, '0') }}</span>
            <router-link :to="`/games/${g.appid}`" class="rank-name">{{ g.name }}</router-link>
            <span class="rank-meta mono">
              <template v-if="topBy === 'reviews'">{{ compact(g.reviews_total) }} 评</template>
              <template v-else-if="topBy === 'positive_rate'">{{ pct(g.positive_rate) }}</template>
              <template v-else>{{ compact(g.ccu) }} 在线</template>
            </span>
          </li>
        </ul>
      </div>
    </section>

    <div class="note-bar">
      <span><b>口径</b>：好评率 = positive / (positive + negative)，无评论为空；价格单位为美元，0 为免费。</span>
      <span><b>标签</b>：库内无精确「Roguelike」，请用 Rogue-like / Action Roguelike 等真实标签。</span>
      <span><b>时间</b>：游戏数据为 2026-12-20 快照，价格与在线人数会随时间变化。</span>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { palette, axisStyle, tooltipStyle, baseGrid, baseTextStyle } from '../charts/theme'
import { compact, hours, num, pct } from '../utils/format'

const loading = ref(true)
const error = ref('')

const overview = ref(null)
const tags = ref([])
const price = ref([])
const rate = ref([])
const year = ref([])
const topGames = ref([])
const topBy = ref('reviews')

const kpis = computed(() => {
  const o = overview.value
  if (!o) return Array.from({ length: 6 }, () => ({ label: '—', value: '—', hint: ' ' }))
  const freeRatio = o.total_games ? o.free_games / o.total_games : 0
  return [
    { label: '游戏总数', value: num(o.total_games), hint: `${o.year_min}–${o.year_max} 年发行` },
    { label: '标签总数', value: num(o.total_tags), hint: '标签-游戏关系 95,130 条' },
    { label: '平均好评率', value: pct(o.avg_positive_rate), hint: '全量口径 · 加权前均值' },
    { label: '平均价格', value: `$${Number(o.avg_price).toFixed(2)}`, hint: `免费 ${num(o.free_games)} 款 · 付费 ${num(o.paid_games)} 款` },
    { label: '平均游玩时长', value: hours(o.avg_playtime_minutes), hint: 'average_forever 均值' },
    { label: '免费游戏占比', value: pct(freeRatio), hint: `${num(o.free_games)} / ${num(o.total_games)}` },
  ]
})

const tagOption = computed(() => {
  const rows = [...tags.value].slice(0, 15).reverse()
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, left: 8, right: 56, top: 8, bottom: 8 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const r = rows[p[0].dataIndex]
        return `<b>${r.tag}</b><br/>覆盖游戏：${num(r.games)} 款<br/>平均好评率：${pct(r.avg_positive_rate)}`
      },
    },
    xAxis: { type: 'value', ...axisStyle() },
    yAxis: {
      type: 'category',
      data: rows.map((r) => r.tag),
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 11 } }),
    },
    series: [
      {
        type: 'bar',
        data: rows.map((r) => r.games),
        barWidth: 10,
        itemStyle: {
          borderRadius: [0, 3, 3, 0],
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 1, y2: 0,
            colorStops: [
              { offset: 0, color: 'rgba(91, 200, 245, 0.35)' },
              { offset: 1, color: 'rgba(91, 200, 245, 0.95)' },
            ],
          },
        },
        label: {
          show: true,
          position: 'right',
          formatter: (p) => pct(rows[p.dataIndex].avg_positive_rate, 0),
          color: palette.amber,
          fontSize: 10,
          fontFamily: 'monospace',
        },
      },
    ],
  }
})

const rateOption = computed(() => ({
  textStyle: baseTextStyle,
  grid: { ...baseGrid, top: 26 },
  tooltip: { ...tooltipStyle('axis'), formatter: (p) => `<b>${p[0].name}</b><br/>${num(p[0].value)} 款` },
  xAxis: { type: 'category', data: rate.value.map((r) => r.bucket), ...axisStyle() },
  yAxis: { type: 'value', ...axisStyle() },
  series: [
    {
      type: 'bar',
      barWidth: '42%',
      data: rate.value.map((r, i) => ({
        value: r.games,
        itemStyle: {
          borderRadius: [3, 3, 0, 0],
          color: ['#f2706a', '#e08a64', '#f2b95c', '#8fcf8e', '#5bc8f5'][i] || palette.cyan,
          opacity: 0.9,
        },
      })),
      label: { show: true, position: 'top', color: palette.ink, fontFamily: 'monospace', fontSize: 10 },
    },
  ],
}))

const priceOption = computed(() => {
  const rows = price.value
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, top: 36 },
    legend: { data: ['游戏数', '平均好评率'], right: 0, top: 0, textStyle: { color: palette.dim, fontSize: 11 } },
    tooltip: { ...tooltipStyle('axis') },
    xAxis: { type: 'category', data: rows.map((r) => r.band), ...axisStyle() },
    yAxis: [
      { type: 'value', name: '款', nameTextStyle: { color: palette.dim }, ...axisStyle() },
      {
        type: 'value',
        name: '好评率',
        min: 0.6,
        max: 1,
        axisLabel: { color: palette.dim, formatter: (v) => `${Math.round(v * 100)}%` },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '游戏数',
        type: 'bar',
        barWidth: '40%',
        data: rows.map((r) => r.games),
        itemStyle: { borderRadius: [3, 3, 0, 0], color: 'rgba(91, 200, 245, 0.75)' },
      },
      {
        name: '平均好评率',
        type: 'line',
        yAxisIndex: 1,
        connectNulls: false,
        data: rows.map((r) => r.avg_positive_rate),
        itemStyle: { color: palette.amber },
        lineStyle: { width: 2 },
        symbolSize: 6,
      },
    ],
  }
})

const genreOption = computed(() => {
  const rows = [...(overview.value?.top_genres || [])].slice(0, 10).reverse()
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, right: 52 },
    tooltip: { ...tooltipStyle('axis') },
    xAxis: { type: 'value', ...axisStyle() },
    yAxis: {
      type: 'category',
      data: rows.map((r) => r.genre),
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 11 } }),
    },
    series: [
      {
        type: 'bar',
        data: rows.map((r) => r.games),
        barWidth: 10,
        itemStyle: { borderRadius: [0, 3, 3, 0], color: 'rgba(167, 139, 250, 0.85)' },
        label: { show: true, position: 'right', color: palette.dim, fontSize: 10, fontFamily: 'monospace' },
      },
    ],
  }
})

const yearOption = computed(() => {
  const rows = year.value
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, top: 36 },
    legend: { data: ['游戏数', '平均好评率'], right: 0, top: 0, textStyle: { color: palette.dim, fontSize: 11 } },
    tooltip: { ...tooltipStyle('axis') },
    xAxis: { type: 'category', data: rows.map((r) => r.year), axisLabel: { color: palette.dim, fontSize: 10 }, ...axisStyle() },
    yAxis: [
      { type: 'value', name: '款', nameTextStyle: { color: palette.dim }, ...axisStyle() },
      {
        type: 'value',
        name: '好评率',
        min: 0.6,
        max: 1,
        axisLabel: { color: palette.dim, formatter: (v) => `${Math.round(v * 100)}%` },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '游戏数',
        type: 'bar',
        barWidth: '55%',
        data: rows.map((r) => r.games),
        itemStyle: { color: 'rgba(91, 200, 245, 0.55)', borderRadius: [2, 2, 0, 0] },
      },
      {
        name: '平均好评率',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        showSymbol: false,
        data: rows.map((r) => r.avg_positive_rate),
        lineStyle: { width: 2, color: palette.amber },
        itemStyle: { color: palette.amber },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(242, 185, 92, 0.18)' },
              { offset: 1, color: 'rgba(242, 185, 92, 0)' },
            ],
          },
        },
      },
    ],
  }
})

async function load() {
  loading.value = true
  error.value = ''
  const [o, t, pr, rt, y] = await Promise.all([
    api.overview(),
    api.tags(15),
    api.price(),
    api.positiveRate(),
    api.year(),
  ])
  if (!o.ok) {
    error.value = o.message
    loading.value = false
    return
  }
  overview.value = o.data
  tags.value = t.ok ? t.data : []
  price.value = pr.ok ? pr.data : []
  rate.value = rt.ok ? rt.data : []
  year.value = y.ok ? y.data : []
  await loadTop()
  loading.value = false
}

async function loadTop() {
  const r = await api.topGames(10, topBy.value)
  topGames.value = r.ok ? r.data : []
}

onMounted(load)
</script>

<style scoped>
.alert { margin-bottom: 14px; }

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.kpi { padding: 12px 14px; }
.kpi-label { font-size: 12px; color: var(--ink-dim); letter-spacing: 0.03em; }
.kpi-value { font-size: 22px; font-weight: 600; color: var(--ink); line-height: 1.35; margin: 2px 0; }
.kpi-hint { font-size: 11px; color: var(--ink-faint); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 12px;
}
.span-7 { grid-column: span 7; }
.span-5 { grid-column: span 5; }

.rank-list { list-style: none; margin: 0; padding: 0; }
.rank-list li {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 5px 0;
  border-bottom: 1px dashed var(--line);
  font-size: 12px;
}
.rank-list li:last-child { border-bottom: none; }
.rank-idx { color: var(--ink-faint); font-size: 10px; width: 20px; flex: none; }
.rank-name { color: var(--ink); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rank-name:hover { color: var(--cyan); text-decoration: none; }
.rank-meta { color: var(--amber); font-size: 11px; flex: none; }

@media (max-width: 1100px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .span-7, .span-5 { grid-column: span 12; }
}
@media (max-width: 640px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
