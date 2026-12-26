<template>
  <div class="page overview">
    <div class="page-head">
      <div>
        <div class="eyebrow">MARKET OVERVIEW · 01</div>
        <h1 class="page-title">Steam 游戏市场观测台</h1>
        <p class="page-sub">
          {{ overview ? num(overview.total_games) : '—' }} 款游戏、{{ overview ? num(overview.total_tags) : '—' }} 个标签、7 个价格带的分布一览。所有好评率为全量口径，数据快照 2026-12-20。
          样本口径：全市场 156,468 款 → 按评论数取 Top 5,000（入库门槛 1,908 条），非全市场。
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
        <div class="kpi-value"><NumText :text="k.value" /></div>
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
          <small>覆盖游戏数 · 柱右端数值为平均好评率</small>
        </div>
        <ChartBox
          :option="tagOption"
          height="360px"
          :loading="chartLoading.tags"
          :error="chartError.tags"
          :empty="!chartLoading.tags && !chartError.tags && tags.length === 0"
          @retry="loadTags"
        />
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>好评率分布</span>
          <small>5 档 · 区间计数</small>
        </div>
        <ChartBox
          :option="rateOption"
          height="360px"
          :loading="chartLoading.rate"
          :error="chartError.rate"
          :empty="!chartLoading.rate && !chartError.rate && rate.length === 0"
          @retry="loadRate"
        />
      </div>

      <div class="card span-7">
        <div class="card-title">
          <span>价格带分布</span>
          <small>7 档固定顺序 · 柱=游戏数，折线=平均好评率</small>
        </div>
        <ChartBox
          :option="priceOption"
          height="320px"
          :loading="chartLoading.price"
          :error="chartError.price"
          :empty="!chartLoading.price && !chartError.price && price.length === 0"
          @retry="loadPrice"
        />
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
        <ChartBox
          :option="yearOption"
          height="300px"
          :loading="chartLoading.year"
          :error="chartError.year"
          :empty="!chartLoading.year && !chartError.year && year.length === 0"
          @retry="loadYear"
        />
        <div class="mini-note">2026 仅 14 款入库（全市场 34,261 款）。</div>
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
        <div v-if="topLoading" class="rank-state faint">榜单加载中…</div>
        <div v-if="topError" class="rank-state">
          <span>榜单加载失败：{{ topError }}</span>
          <button type="button" class="rank-retry" @click="loadTop">重试</button>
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
            <span class="rank-meta">
              <template v-if="topBy === 'reviews'"><NumText :text="compact(g.reviews_total)" /> 评</template>
              <template v-else-if="topBy === 'positive_rate'"><NumText :text="pct(g.positive_rate)" /></template>
              <template v-else><NumText :text="compact(g.ccu)" /> 在线</template>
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
          <small v-if="metacritic">Metacritic 5 档 · 仅 {{ num(metacritic.n) }} 款有媒体分的游戏（{{ pct(metacritic.coverage_rate) }}）</small>
          <small v-else>Metacritic 5 档</small>
        </div>
        <div class="mc-kpis" v-if="metacritic">
          <div class="mc-kpi"><span>样本</span><b class="num">{{ num(metacritic.n) }}</b></div>
          <div class="mc-kpi"><span>Pearson</span><b class="num">{{ metacritic.pearson }}</b></div>
          <div class="mc-kpi"><span>Spearman</span><b class="num">{{ metacritic.spearman }}</b></div>
          <div class="mc-kpi"><span>平均绝对差</span><b class="num">{{ Number(metacritic.mean_abs_diff_pp).toFixed(2) }}</b> 百分点</div>
        </div>
        <ChartBox
          :option="metacriticOption"
          height="280px"
          :loading="chartLoading.metacritic"
          :error="chartError.metacritic"
          :empty="!chartLoading.metacritic && !chartError.metacritic && !(metacritic && metacritic.buckets && metacritic.buckets.length)"
          @retry="loadMetacritic"
        />
        <div class="mini-note">
          媒体分越高、玩家好评率越高（正相关）<template v-if="metacritic">，但仅覆盖有 Metacritic 分数的 {{ num(metacritic.n) }} 款游戏</template>，<b>不代表全市场</b>。
        </div>
        <div class="divergence" v-if="metacritic">
          <div class="div-title">玩家 vs 媒体分歧 Top 10 <span class="faint">差值 = 玩家好评率×100 − 媒体分（单位：百分点）</span></div>
          <div class="div-row" v-for="d in metacritic.top_divergences" :key="d.appid">
            <router-link :to="`/games/${d.appid}`" class="div-name">{{ d.name }}</router-link>
            <span class="faint">媒体 {{ d.metacritic }}</span>
            <span :class="d.diff_pp >= 0 ? 'gain' : 'loss'">{{ diffPpText(d.diff_pp) }} 百分点</span>
          </div>
        </div>
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>发行商集中度</span>
          <small>按评论量份额（不是收入）</small>
        </div>
        <div class="mc-kpis mc-kpis--pub" v-if="publishers">
          <div class="mc-kpi"><span>发行商</span><b class="num">{{ num(publishers.total_publishers) }}</b></div>
          <div class="mc-kpi"><span>总评论</span><b><NumText :text="compact(publishers.total_reviews)" /></b></div>
          <div class="mc-kpi"><span title="CR5：评论量前 5 名发行商的份额合计">CR5</span><b class="num">{{ pct(publishers.cr5) }}</b></div>
          <div class="mc-kpi"><span title="CR10：评论量前 10 名发行商的份额合计">CR10</span><b class="num">{{ pct(publishers.cr10) }}</b></div>
          <div class="mc-kpi"><span title="CR20：评论量前 20 名发行商的份额合计">CR20</span><b class="num">{{ pct(publishers.cr20) }}</b></div>
          <div class="mc-kpi"><span title="HHI：份额平方和×10000，越低越分散（<1500 属低集中度）">HHI</span><b class="num">{{ publishers.hhi }}</b></div>
        </div>
        <ChartBox
          :option="publishersOption"
          height="300px"
          :loading="chartLoading.publishers"
          :error="chartError.publishers"
          :empty="!chartLoading.publishers && !chartError.publishers && !(publishers && publishers.top_publishers && publishers.top_publishers.length)"
          @retry="loadPublishers"
        />
        <div class="mini-note" v-if="publishers">
          HHI {{ publishers.hhi }} &lt; 1500 属<b>低集中度</b>，不是垄断；{{ publishers.top_publishers?.[0]?.publisher }} 一家占 {{ pct(publishers.top_publishers?.[0]?.share) }}，前 20 占 {{ pct(publishers.cr20) }}。
          CR5 / CR10 / CR20 = 评论量前 5 / 10 / 20 名发行商的份额合计。不含发行商为空的 22 款（约 0.5%）；多发行商按整串计为 1 家。
        </div>
      </div>

      <div class="card span-5">
        <div class="card-title">
          <span>AI 使用披露</span>
          <small v-if="ai">Steam 商店页 AI 披露 · {{ ai.ai_disclosure.disclosed }} / {{ num(ai.ai_disclosure.total_games) }}</small>
          <small v-else>Steam 商店页 AI 披露</small>
        </div>
        <div class="mc-kpis" v-if="ai">
          <div class="mc-kpi"><span>披露</span><b class="num">{{ ai.ai_disclosure.disclosed }}</b></div>
          <div class="mc-kpi"><span>占比</span><b class="num">{{ pct(ai.ai_disclosure.share) }}</b></div>
          <div class="mc-kpi"><span>披露组平均好评率</span><b class="num">{{ pct(ai.ai_disclosure.review_rate.disclosed.avg_positive_rate) }}</b></div>
          <div class="mc-kpi"><span>未披露组</span><b class="num">{{ pct(ai.ai_disclosure.review_rate.not_disclosed.avg_positive_rate) }}</b></div>
        </div>
        <ChartBox
          :option="aiOption"
          height="280px"
          :loading="chartLoading.ai"
          :error="chartError.ai"
          :empty="!chartLoading.ai && !chartError.ai && !ai"
          @retry="loadAi"
        />
        <div class="mini-note" v-if="ai">
          披露组平均好评率 {{ pct(ai.ai_disclosure.review_rate.disclosed.avg_positive_rate) }} vs 未披露组 {{ pct(ai.ai_disclosure.review_rate.not_disclosed.avg_positive_rate) }}，但品类结构、均价不同，<b>只能说明相关，不能解释为因果</b><template v-if="aiYearNote">；{{ aiYearNote }}（2025 / 2026 样本少）</template>。
        </div>
      </div>

      <div class="card span-7">
        <div class="card-title">
          <span>AI 披露率 × 逐年</span>
          <small v-if="ai && aiLastYear">披露率 = 披露数 / 当年游戏数 · {{ aiLastYear.year }} 年仅 {{ aiLastYear.games }} 款样本</small>
          <small v-else>披露率 = 披露数 / 当年游戏数</small>
        </div>
        <ChartBox
          :option="aiYearOption"
          height="300px"
          :loading="chartLoading.ai"
          :error="chartError.ai"
          :empty="!chartLoading.ai && !chartError.ai && !ai"
          @retry="loadAi"
        />
      </div>
    </section>

    <div class="note-bar">
      <span><b>口径</b>：好评率 = positive / (positive + negative)，无评论为空；价格单位为美元（USD），0 为免费。</span>
      <span><b>标签</b>：库内无精确「Roguelike」，请用 Rogue-like / Action Roguelike 等真实标签。</span>
      <span><b>时间</b>：游戏数据为 2026-12-20 快照，价格与在线人数会随时间变化。</span>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import NumText from '../components/NumText.vue'
import { palette, axisStyle, tooltipStyle, baseGrid, baseTextStyle } from '../charts/theme'
import { compact, hours, num, pct } from '../utils/format'
import { tagZhText, tagZh, genreZhText, genreZh } from '../utils/labels'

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

// U10：7 个子接口各自独立的加载 / 失败态（单卡失败不影响其他卡与结论）
const chartLoading = reactive({ tags: true, price: true, rate: true, year: true, metacritic: true, publishers: true, ai: true })
const chartError = reactive({ tags: '', price: '', rate: '', year: '', metacritic: '', publishers: '', ai: '' })
const topLoading = ref(false)
const topError = ref('')
let topSeq = 0
// 标签-游戏关系条数 = 462 个标签各自覆盖游戏数之和（来自 /api/analytics/tags 接口，不写死）
const tagRelationCount = computed(() => tags.value.reduce((s, t) => s + (Number(t.games) || 0), 0))

const aiYearNote = computed(() => {
  const by = ai.value?.ai_disclosure?.by_year || []
  const tail = by.filter((r) => r.year >= 2024)
  if (!tail.length) return ''
  return tail.map((r) => `${r.year} 年 ${r.games} 款`).join('、')
})
// 分歧差值显示：2 位小数 + 负号统一 U+2212
function diffPpText(v) {
  if (v === null || v === undefined) return '—'
  const n = Number(v)
  const s = Math.abs(n).toFixed(2)
  return n >= 0 ? `+${s}` : `−${s}`
}
const aiLastYear = computed(() => {
  const by = ai.value?.ai_disclosure?.by_year || []
  return by.length ? by[by.length - 1] : null
})

// U7：折线 tooltip 统一成百分比 1 位小数（不再出现 0.8523 裸小数）
function pctMixTooltip(params) {
  if (!Array.isArray(params) || !params.length) return ''
  const head = params[0].axisValueLabel || params[0].name || ''
  const lines = params.map((p) => {
    const v = p.value
    const val = v === null || v === undefined ? '—' : String(p.seriesName || '').includes('好评率')
      ? `${(Number(v) * 100).toFixed(1)}%`
      : Number(v).toLocaleString('zh-CN')
    return `${p.marker || ''}${p.seriesName}：${val}`
  })
  return `<b>${head}</b><br/>${lines.join('<br/>')}`
}

// 首屏核心发现（BUG-17）：3–4 句短结论，数字全部从已加载的接口数据取，不写死
const findings = computed(() => {
  const o = overview.value
  if (!o) return []
  const list = []
  list.push(`<b>${num(o.total_games)}</b> 款游戏平均好评率 <b>${pct(o.avg_positive_rate)}</b>，均价 <b>$${Number(o.avg_price).toFixed(2)}</b>、平均游玩 <b>${hours(o.avg_playtime_minutes)}</b>`)
  const pub = publishers.value
  if (pub && pub.top_publishers && pub.top_publishers.length) {
    const top = pub.top_publishers[0]
    list.push(`${top.publisher} 评论份额 <b>${pct(top.share)}</b>、CR5 <b>${pct(pub.cr5)}</b>、HHI <b>${pub.hhi}</b>（低集中度，非垄断）`)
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
          fontSize: 12,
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
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 12 } }),
    },
    series: [
      {
        type: 'bar',
        barWidth: 10,
        data: rows.map((r) => Math.round(r.share * 1000) / 10),
        itemStyle: { borderRadius: [0, 3, 3, 0], color: 'rgba(167, 139, 250, 0.85)' },
        label: { show: true, position: 'right', formatter: (p) => `${p.value}%`, color: palette.dim, fontSize: 12, fontFamily: 'monospace' },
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
          fontSize: 12,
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
    xAxis: { type: 'category', data: rows.map((r) => r.year), axisLabel: { color: palette.dim, fontSize: 12 }, ...axisStyle() },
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
          fontSize: 12,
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
    { label: '标签总数', value: num(o.total_tags), hint: `标签-游戏关系 ${num(tagRelationCount.value)} 条` },
    { label: '平均好评率', value: pct(o.avg_positive_rate), hint: '全量口径 · 样本均值' },
    { label: '平均价格（USD）', value: `$${Number(o.avg_price).toFixed(2)}`, hint: `免费 ${num(o.free_games)} · 付费 ${num(o.paid_games)}` },
    { label: '平均游玩时长', value: hours(o.avg_playtime_minutes), hint: '全量口径' },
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
        return `<b>${tagZhText(r.tag)}</b><br/>覆盖游戏：${num(r.games)} 款<br/>平均好评率：${pct(r.avg_positive_rate)}`
      },
    },
    xAxis: { type: 'value', ...axisStyle() },
    yAxis: {
      type: 'category',
      data: rows.map((r) => tagZhText(r.tag)),
      // 英文主色（ink）+ 中文浅色（dim），两种文字有区分度
      ...axisStyle({
        axisLabel: {
          width: 185,
          overflow: 'truncate',
          formatter: (v) => {
            const r = rows.find((x) => tagZhText(x.tag) === v)
            if (!r) return v
            const z = tagZh(r.tag)
            return z ? `{en|${r.tag}}{zh| ${z}}` : `{en|${r.tag}}`
          },
          rich: {
            en: { color: palette.ink, fontSize: 12 },
            zh: { color: palette.dim, fontSize: 12 },
          },
        },
      }),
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
          fontSize: 12,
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
      label: { show: true, position: 'top', color: palette.ink, fontFamily: 'monospace', fontSize: 12 },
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
    tooltip: { ...tooltipStyle('axis'), formatter: pctMixTooltip },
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
          fontSize: 12,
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
      data: rows.map((r) => genreZhText(r.genre)),
      ...axisStyle({
        axisLabel: {
          width: 220,
          overflow: 'truncate',
          formatter: (v) => {
            const r = rows.find((x) => genreZhText(x.genre) === v)
            if (!r) return v
            const z = genreZh(r.genre)
            return z ? `{en|${r.genre}}{zh| ${z}}` : `{en|${r.genre}}`
          },
          rich: {
            en: { color: palette.ink, fontSize: 12 },
            zh: { color: palette.dim, fontSize: 12 },
          },
        },
      }),
    },
    series: [
      {
        type: 'bar',
        data: rows.map((r) => r.games),
        barWidth: 10,
        itemStyle: { borderRadius: [0, 3, 3, 0], color: 'rgba(167, 139, 250, 0.85)' },
        label: { show: true, position: 'right', color: palette.dim, fontSize: 12, fontFamily: 'monospace' },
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
    tooltip: { ...tooltipStyle('axis'), formatter: pctMixTooltip },
    xAxis: { type: 'category', data: rows.map((r) => r.year), axisLabel: { color: palette.dim, fontSize: 12 }, ...axisStyle() },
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

function errMsg(r) {
  return (r && r.message ? r.message : '请求失败').replace(/^参数错误：/, '')
}

async function loadTags() {
  chartLoading.tags = true
  chartError.tags = ''
  const r = await api.tags(500)
  chartLoading.tags = false
  if (!r.ok) {
    chartError.tags = errMsg(r)
    return
  }
  tags.value = r.data
}

async function loadPrice() {
  chartLoading.price = true
  chartError.price = ''
  const r = await api.price()
  chartLoading.price = false
  if (!r.ok) {
    chartError.price = errMsg(r)
    return
  }
  price.value = r.data
}

async function loadRate() {
  chartLoading.rate = true
  chartError.rate = ''
  const r = await api.positiveRate()
  chartLoading.rate = false
  if (!r.ok) {
    chartError.rate = errMsg(r)
    return
  }
  rate.value = r.data
}

async function loadYear() {
  chartLoading.year = true
  chartError.year = ''
  const r = await api.year()
  chartLoading.year = false
  if (!r.ok) {
    chartError.year = errMsg(r)
    return
  }
  year.value = r.data
}

async function loadMetacritic() {
  chartLoading.metacritic = true
  chartError.metacritic = ''
  const r = await api.metacritic()
  chartLoading.metacritic = false
  if (!r.ok) {
    chartError.metacritic = errMsg(r)
    return
  }
  metacritic.value = r.data
}

async function loadPublishers() {
  chartLoading.publishers = true
  chartError.publishers = ''
  const r = await api.publishers()
  chartLoading.publishers = false
  if (!r.ok) {
    chartError.publishers = errMsg(r)
    return
  }
  publishers.value = r.data
}

async function loadAi() {
  chartLoading.ai = true
  chartError.ai = ''
  const r = await api.aiInsight()
  chartLoading.ai = false
  if (!r.ok) {
    chartError.ai = errMsg(r)
    return
  }
  ai.value = r.data
}

const CHART_KEYS = ['tags', 'price', 'rate', 'year', 'metacritic', 'publishers', 'ai']

async function load() {
  loading.value = true
  error.value = ''
  const o = await api.overview()
  if (!o.ok) {
    error.value = errMsg(o)
    loading.value = false
    CHART_KEYS.forEach((k) => {
      chartLoading[k] = false
    })
    return
  }
  overview.value = o.data
  loading.value = false
  // 其余 7 个子接口各自独立加载：任一失败只影响自己那张卡（U10）
  loadTags()
  loadPrice()
  loadRate()
  loadYear()
  loadMetacritic()
  loadPublishers()
  loadAi()
  loadTop()
}

async function loadTop() {
  const my = ++topSeq
  topLoading.value = true
  topError.value = ''
  const r = await api.topGames(10, topBy.value)
  if (my !== topSeq) return
  topLoading.value = false
  if (!r.ok) {
    topError.value = errMsg(r)
    return
  }
  topGames.value = r.data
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
.kpi-value { font-size: 24px; font-weight: 600; color: var(--ink); line-height: 1.35; margin: 2px 0; white-space: nowrap; }
.kpi-hint { font-size: 13px; color: var(--ink-dim); white-space: normal; overflow: visible; text-overflow: clip; line-height: 1.5; }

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
.rank-idx { color: var(--ink-faint); font-size: 13px; width: 20px; flex: none; }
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
  font-size: 13px;
}
.rank-name { color: var(--ink); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rank-name:hover { color: var(--cyan); text-decoration: none; }
.rank-meta { color: var(--amber); font-size: 13px; flex: none; }
.rank-state { display: flex; align-items: center; gap: 10px; font-size: 13px; color: var(--ink-dim); margin-bottom: 6px; }
.rank-retry { border: 1px solid var(--line-strong); background: transparent; color: var(--ink); border-radius: 5px; padding: 1px 8px; font-size: 13px; cursor: pointer; }
.rank-retry:hover { color: var(--cyan); border-color: rgba(91, 200, 245, 0.55); }

.section-head { display: flex; justify-content: space-between; align-items: baseline; margin: 22px 0 10px; gap: 10px; flex-wrap: wrap; }
.section-head h2 { font-size: 18px; margin: 0; font-weight: 600; }
.section-head .faint { font-size: 13px; }
.mc-kpis { display: flex; flex-wrap: wrap; gap: 6px 20px; margin-bottom: 6px; }
.mc-kpis--pub { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 12px; }
.mc-kpi { display: inline-flex; align-items: baseline; gap: 6px; font-size: 13px; color: var(--ink-dim); }
.mc-kpi b { color: var(--ink); font-size: 16px; font-weight: 600; }
.mini-note { font-size: 13px; color: var(--ink-dim); line-height: 1.6; margin-top: 6px; }
.mini-note b { color: var(--amber); font-weight: 500; }
.divergence { margin-top: 10px; border-top: 1px dashed var(--line); padding-top: 8px; }
.div-title { font-size: 13px; color: var(--ink-dim); margin-bottom: 4px; }
.div-title .faint { font-size: 13px; }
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
