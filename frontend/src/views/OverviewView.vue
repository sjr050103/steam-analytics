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

    <!-- 核心发现（BUG-17）：首屏给结论，数字从接口取 -->
    <section v-if="findings.length" class="card findings" aria-label="核心发现">
      <div class="findings-head">
        <span class="eyebrow">KEY FINDINGS</span>
        <a href="#insights" class="findings-link">查看市场洞察 ↓</a>
      </div>
      <ul class="findings-list">
        <li v-for="(f, i) in findings" :key="i" v-html="f"></li>
      </ul>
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
            <img
              v-if="g.header_image && !brokenCovers[g.appid]"
              :src="g.header_image"
              :alt="g.name"
              loading="lazy"
              decoding="async"
              referrerpolicy="no-referrer"
              class="rank-cover"
              @error="brokenCovers[g.appid] = true"
            />
            <span v-else class="rank-cover rank-cover--placeholder" :aria-label="g.name">{{ (g.name || '?').slice(0, 1) }}</span>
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

    <!-- ===== 市场洞察（v2/v3 新增接口）===== -->
    <div class="section-head" id="insights">
      <h2>市场洞察</h2>
      <span class="faint">媒体评分 · 发行商集中度 · AI 披露（相关不等于因果）</span>
    </div>

    <section class="grid">
      <div class="card span-7">
        <div class="card-title">
          <span>媒体评分 vs 玩家口碑</span>
          <small>Metacritic 5 档 · 仅 1930 款有媒体分的游戏（38.6%）</small>
        </div>
        <div class="mc-kpis" v-if="metacritic">
          <div class="mc-kpi"><span>样本</span><b class="num">{{ num(metacritic.n) }}</b></div>
          <div class="mc-kpi"><span>Pearson</span><b class="num">{{ metacritic.pearson }}</b></div>
          <div class="mc-kpi"><span>Spearman</span><b class="num">{{ metacritic.spearman }}</b></div>
          <div class="mc-kpi"><span>平均绝对差</span><b class="num">{{ metacritic.mean_abs_diff_pp }}pp</b></div>
        </div>
        <ChartBox :option="metacriticOption" height="280px" />
        <div class="mini-note">
          媒体分越高、玩家好评率越高（正相关），但仅覆盖有 Metacritic 分数的 1930 款游戏，<b>不代表全市场</b>。
        </div>
        <div class="divergence" v-if="metacritic">
          <div class="div-title">玩家 vs 媒体分歧 Top 10 <span class="faint">diff_pp = 玩家好评率×100 − 媒体分</span></div>
          <div class="div-row" v-for="d in metacritic.top_divergences" :key="d.appid">
            <router-link :to="`/games/${d.appid}`" class="div-name">{{ d.name }}</router-link>
            <span class="mono faint">媒体 {{ d.metacritic }}</span>
            <span class="mono" :class="d.diff_pp >= 0 ? 'gain' : 'loss'">{{ d.diff_pp >= 0 ? '+' : '' }}{{ d.diff_pp }}pp</span>
          </div>
        </div>
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>发行商集中度</span>
          <small>按评论量份额（不是收入）</small>
        </div>
        <div class="mc-kpis" v-if="publishers">
          <div class="mc-kpi"><span>发行商</span><b class="num">{{ num(publishers.total_publishers) }}</b></div>
          <div class="mc-kpi"><span>总评论</span><b class="num">{{ compact(publishers.total_reviews) }}</b></div>
          <div class="mc-kpi"><span>CR5</span><b class="num">{{ pct(publishers.cr5) }}</b></div>
          <div class="mc-kpi"><span>CR10</span><b class="num">{{ pct(publishers.cr10) }}</b></div>
          <div class="mc-kpi"><span>CR20</span><b class="num">{{ pct(publishers.cr20) }}</b></div>
          <div class="mc-kpi"><span>HHI</span><b class="num">{{ publishers.hhi }}</b></div>
        </div>
        <ChartBox :option="publishersOption" height="300px" />
        <div class="mini-note">
          HHI 228.2 &lt; 1500 属<b>低集中度</b>，不是垄断；Valve 一家占 12.5%，前 20 占 41.8%。
        </div>
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>AI 使用披露</span>
          <small>Steam 商店页 uses_ai=1 · 109 / 5000 = 2.18%</small>
        </div>
        <div class="mc-kpis" v-if="ai">
          <div class="mc-kpi"><span>披露</span><b class="num">{{ ai.ai_disclosure.disclosed }}</b></div>
          <div class="mc-kpi"><span>占比</span><b class="num">{{ pct(ai.ai_disclosure.share) }}</b></div>
          <div class="mc-kpi"><span>披露组平均好评率</span><b class="num">{{ pct(ai.ai_disclosure.review_rate.disclosed.avg_positive_rate) }}</b></div>
          <div class="mc-kpi"><span>未披露组</span><b class="num">{{ pct(ai.ai_disclosure.review_rate.not_disclosed.avg_positive_rate) }}</b></div>
        </div>
        <ChartBox :option="aiOption" height="280px" />
        <div class="mini-note">
          披露组平均好评率略低（0.8066 vs 0.8437），但品类结构、均价不同，<b>只能描述相关，不能写成「AI 导致好评率低」</b>；2025 年 n=194、2026 年 n=14 样本少。
        </div>
      </div>

      <div class="card span-7">
        <div class="card-title">
          <span>AI 披露 × 逐年 / 品类</span>
          <small>披露率 = disclosed / games · 2026 年仅 14 款样本</small>
        </div>
        <ChartBox :option="aiYearOption" height="300px" />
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
import { computed, onMounted, reactive, ref } from 'vue'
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
const metacritic = ref(null)
const publishers = ref(null)
const ai = ref(null)
const brokenCovers = reactive({})

// 首屏核心发现（BUG-17）：3–4 句短结论，数字全部从已加载的接口数据取，不写死
const findings = computed(() => {
  const o = overview.value
  if (!o) return []
  const list = []
  list.push(`<b>${num(o.total_games)}</b> 款游戏平均好评率 <b>${pct(o.avg_positive_rate)}</b>，均价 <b>$${Number(o.avg_price).toFixed(2)}</b>、平均游玩 <b>${hours(o.avg_playtime_minutes)}</b>`)
  const pub = publishers.value
  if (pub && pub.top_publishers && pub.top_publishers.length) {
    const top = pub.top_publishers[0]
    list.push(`Valve 评论份额 <b>${pct(top.share)}</b>、CR5 <b>${pct(pub.cr5)}</b>、HHI <b>${pub.hhi}</b>（低集中度，非垄断）`)
  }
  const mc = metacritic.value
  if (mc) {
    list.push(`媒体分与玩家口碑 Pearson <b>${mc.pearson}</b>（仅 ${num(mc.n)} 款有媒体分，中度相关、不外推）`)
  }
  const a = ai.value
  if (a && a.ai_disclosure) {
    list.push(`AI 使用披露 <b>${pct(a.ai_disclosure.share)}</b>（${a.ai_disclosure.disclosed} 款，仅相关非因果）`)
  }
  return list
})

const metacriticOption = computed(() => {
  const rows = metacritic.value?.buckets || []
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, top: 26 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const r = rows[p[0].dataIndex]
        return `<b>媒体分 ${r.metacritic_band}</b><br/>n = ${num(r.n)} 款<br/>平均好评率 ${pct(r.avg_positive_rate)}`
      },
    },
    xAxis: { type: 'category', data: rows.map((r) => r.metacritic_band), ...axisStyle() },
    yAxis: {
      type: 'value',
      min: 0.5,
      max: 1,
      axisLabel: { color: palette.dim, formatter: (v) => `${Math.round(v * 100)}%` },
      ...axisStyle(),
    },
    series: [
      {
        type: 'bar',
        barWidth: '42%',
        data: rows.map((r) => r.avg_positive_rate),
        itemStyle: {
          borderRadius: [3, 3, 0, 0],
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(91, 200, 245, 0.95)' },
              { offset: 1, color: 'rgba(91, 200, 245, 0.3)' },
            ],
          },
        },
        label: {
          show: true,
          position: 'top',
          formatter: (p) => `${pct(rows[p.dataIndex].avg_positive_rate, 1)}\nn=${rows[p.dataIndex].n}`,
          color: palette.ink,
          fontSize: 11,
          fontFamily: 'monospace',
          lineHeight: 13,
        },
      },
    ],
  }
})

const publishersOption = computed(() => {
  const rows = [...(publishers.value?.top_publishers || [])].slice(0, 10).reverse()
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, left: 8, right: 56, top: 8, bottom: 8 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const r = rows[p[0].dataIndex]
        return `<b>${r.publisher}</b><br/>评论份额 ${pct(r.share, 2)}<br/>${num(r.games)} 款 · ${compact(r.reviews)} 条评论`
      },
    },
    xAxis: { type: 'value', axisLabel: { color: palette.dim, formatter: (v) => `${v}%` }, ...axisStyle() },
    yAxis: {
      type: 'category',
      data: rows.map((r) => r.publisher),
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 11 } }),
    },
    series: [
      {
        type: 'bar',
        barWidth: 10,
        data: rows.map((r) => Math.round(r.share * 1000) / 10),
        itemStyle: { borderRadius: [0, 3, 3, 0], color: 'rgba(167, 139, 250, 0.85)' },
        label: { show: true, position: 'right', formatter: (p) => `${p.value}%`, color: palette.dim, fontSize: 11, fontFamily: 'monospace' },
      },
    ],
  }
})

const aiOption = computed(() => {
  const d = ai.value?.ai_disclosure
  if (!d) return {}
  const r = d.review_rate
  return {
    textStyle: baseTextStyle,
    // top 40：柱顶两行标签（好评率 + n）需要空间，否则被裁切
    grid: { ...baseGrid, top: 40 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const it = p[0]
        const row = it.name === '已披露' ? r.disclosed : r.not_disclosed
        return `<b>${it.name}</b>（n=${num(row.n)}）<br/>平均好评率 ${pct(row.avg_positive_rate)}<br/>中位 ${pct(row.median_positive_rate)}<br/>均价 $${row.avg_price}`
      },
    },
    xAxis: { type: 'category', data: ['已披露', '未披露'], ...axisStyle() },
    yAxis: { type: 'value', min: 0.5, max: 1, axisLabel: { color: palette.dim, formatter: (v) => `${Math.round(v * 100)}%` }, ...axisStyle() },
    series: [
      {
        type: 'bar',
        barWidth: '38%',
        data: [
          { value: r.disclosed.avg_positive_rate, itemStyle: { color: 'rgba(242, 185, 92, 0.9)', borderRadius: [3, 3, 0, 0] } },
          { value: r.not_disclosed.avg_positive_rate, itemStyle: { color: 'rgba(91, 200, 245, 0.8)', borderRadius: [3, 3, 0, 0] } },
        ],
        label: {
          show: true,
          position: 'top',
          distance: 4,
          formatter: (p) => `${pct(p.value, 1)}\nn=${p.dataIndex === 0 ? r.disclosed.n : r.not_disclosed.n}`,
          color: palette.ink,
          fontSize: 10,
          fontFamily: 'monospace',
          lineHeight: 12,
        },
      },
    ],
  }
})

const aiYearOption = computed(() => {
  const rows = [...(ai.value?.ai_disclosure?.by_year || [])].filter((r) => r.year >= 2015).sort((a, b) => a.year - b.year)
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, top: 48, bottom: 4 },
    // 图例居中偏左，避免与右 y 轴名「披露率」在右上角重叠
    legend: { data: ['当年游戏数', '披露率'], top: 0, left: 'center', textStyle: { color: palette.dim, fontSize: 12 } },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const r = rows[p[0].dataIndex]
        return `<b>${r.year} 年</b><br/>游戏 ${num(r.games)} 款 · 披露 ${r.disclosed} 款<br/>披露率 ${pct(r.share, 2)}`
      },
    },
    xAxis: { type: 'category', data: rows.map((r) => r.year), axisLabel: { color: palette.dim, fontSize: 11 }, ...axisStyle() },
    yAxis: [
      { type: 'value', name: '款', nameTextStyle: { color: palette.dim, padding: [0, 0, 0, -20] }, ...axisStyle() },
      {
        type: 'value',
        name: '披露率',
        nameTextStyle: { color: palette.dim },
        axisLabel: { color: palette.dim, formatter: (v) => `${Math.round(v * 100)}%` },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '当年游戏数',
        type: 'bar',
        barWidth: '50%',
        data: rows.map((r) => r.games),
        itemStyle: { color: 'rgba(154, 184, 208, 0.35)', borderRadius: [2, 2, 0, 0] },
      },
      {
        name: '披露率',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r) => r.share),
        itemStyle: { color: palette.amber },
        lineStyle: { width: 2 },
        symbolSize: 5,
        // 0 值不显示标签（2015–2022 基本为 0，否则一排 0.0% 串在一起）；间距拉开
        label: {
          show: true,
          position: 'top',
          distance: 4,
          formatter: (p) => (p.value > 0 ? pct(p.value, 1) : ''),
          color: palette.amber,
          fontSize: 10,
          fontFamily: 'monospace',
        },
      },
    ],
  }
})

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
    // 右侧留出 64px 给「84%」好评率标签；顶部留 26px 给图例/标题，避免与 y 轴长标签相撞
    grid: { ...baseGrid, left: 8, right: 64, top: 26, bottom: 8, containLabel: true },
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
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 12, width: 110, overflow: 'truncate' } }),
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
          distance: 4,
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
      label: { show: true, position: 'top', color: palette.ink, fontFamily: 'monospace', fontSize: 11 },
    },
  ],
}))

const priceOption = computed(() => {
  const rows = price.value
  return {
    textStyle: baseTextStyle,
    // top 48 + 图例居中：右 y 轴名「好评率」在右上角，图例再放 right:0 会和它叠字
    grid: { ...baseGrid, top: 48 },
    legend: { data: ['游戏数', '平均好评率'], top: 0, left: 'center', textStyle: { color: palette.dim, fontSize: 12 } },
    tooltip: { ...tooltipStyle('axis') },
    xAxis: { type: 'category', data: rows.map((r) => r.band), ...axisStyle() },
    yAxis: [
      { type: 'value', name: '款', nameTextStyle: { color: palette.dim, padding: [0, 0, 0, -20] }, ...axisStyle() },
      {
        type: 'value',
        name: '好评率',
        nameTextStyle: { color: palette.dim },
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
        label: {
          show: true,
          position: 'top',
          distance: 4,
          formatter: (p) => (p.value === null || p.value === undefined ? '' : `${(p.value * 100).toFixed(1)}%`),
          color: palette.amber,
          fontSize: 10,
          fontFamily: 'monospace',
        },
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
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 12 } }),
    },
    series: [
      {
        type: 'bar',
        data: rows.map((r) => r.games),
        barWidth: 10,
        itemStyle: { borderRadius: [0, 3, 3, 0], color: 'rgba(167, 139, 250, 0.85)' },
        label: { show: true, position: 'right', color: palette.dim, fontSize: 11, fontFamily: 'monospace' },
      },
    ],
  }
})

const yearOption = computed(() => {
  const rows = year.value
  return {
    textStyle: baseTextStyle,
    // 同价格带图：图例居中，避开右上角 y 轴名「好评率」
    grid: { ...baseGrid, top: 48 },
    legend: { data: ['游戏数', '平均好评率'], top: 0, left: 'center', textStyle: { color: palette.dim, fontSize: 12 } },
    tooltip: { ...tooltipStyle('axis') },
    xAxis: { type: 'category', data: rows.map((r) => r.year), axisLabel: { color: palette.dim, fontSize: 11 }, ...axisStyle() },
    yAxis: [
      { type: 'value', name: '款', nameTextStyle: { color: palette.dim, padding: [0, 0, 0, -20] }, ...axisStyle() },
      {
        type: 'value',
        name: '好评率',
        nameTextStyle: { color: palette.dim },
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
  const [o, t, pr, rt, y, mc, pub, a] = await Promise.all([
    api.overview(),
    api.tags(15),
    api.price(),
    api.positiveRate(),
    api.year(),
    api.metacritic(),
    api.publishers(),
    api.aiInsight(),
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
  metacritic.value = mc.ok ? mc.data : null
  publishers.value = pub.ok ? pub.data : null
  ai.value = a.ok ? a.data : null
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
.kpi-label { font-size: 13px; color: var(--ink-dim); letter-spacing: 0.03em; }
.kpi-value { font-size: 24px; font-weight: 600; color: var(--ink); line-height: 1.35; margin: 2px 0; }
.kpi-hint { font-size: 12px; color: var(--ink-faint); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.findings { padding: 12px 16px; margin-bottom: 12px; }
.findings-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; gap: 10px; }
.findings-link { font-size: 13px; }
.findings-list { margin: 0; padding-left: 18px; font-size: 13px; color: var(--ink-dim); line-height: 1.75; }
.findings-list b { color: var(--cyan); font-weight: 600; }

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
  font-size: 13px;
}
.rank-list li:last-child { border-bottom: none; }
.rank-idx { color: var(--ink-faint); font-size: 11px; width: 20px; flex: none; }
.rank-cover {
  width: 42px;
  height: 20px;
  flex: none;
  object-fit: cover;
  border-radius: 3px;
  background: #12212e;
  align-self: center;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--ink-faint);
  font-family: var(--mono);
  font-size: 11px;
}
.rank-name { color: var(--ink); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rank-name:hover { color: var(--cyan); text-decoration: none; }
.rank-meta { color: var(--amber); font-size: 12px; flex: none; }

.section-head { display: flex; justify-content: space-between; align-items: baseline; margin: 22px 0 10px; gap: 10px; flex-wrap: wrap; }
.section-head h2 { font-size: 18px; margin: 0; font-weight: 600; }
.section-head .faint { font-size: 13px; }
.mc-kpis { display: flex; flex-wrap: wrap; gap: 6px 20px; margin-bottom: 6px; }
.mc-kpi { display: inline-flex; align-items: baseline; gap: 6px; font-size: 12px; color: var(--ink-dim); }
.mc-kpi b { color: var(--ink); font-size: 16px; font-weight: 600; }
.mini-note { font-size: 12px; color: var(--ink-faint); line-height: 1.6; margin-top: 6px; }
.mini-note b { color: var(--amber); font-weight: 500; }
.divergence { margin-top: 10px; border-top: 1px dashed var(--line); padding-top: 8px; }
.div-title { font-size: 13px; color: var(--ink-dim); margin-bottom: 4px; }
.div-title .faint { font-size: 11px; }
.div-row { display: flex; align-items: baseline; gap: 10px; padding: 3px 0; font-size: 13px; }
.div-name { flex: 1; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.div-name:hover { color: var(--cyan); text-decoration: none; }

@media (max-width: 1100px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .span-7, .span-5 { grid-column: span 12; }
}
@media (max-width: 640px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  /* BUG-20：小屏允许 KPI 提示换行，不再截断 */
  .kpi-hint { white-space: normal; overflow: visible; text-overflow: clip; line-height: 1.5; }
}
</style>
