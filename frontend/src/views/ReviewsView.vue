<template>
  <div class="page reviews">
    <div class="page-head">
      <div>
        <div class="eyebrow">REVIEWS &amp; PREDICTION · 04</div>
        <h1 class="page-title">口碑与预测</h1>
        <p class="page-sub">
          选一款有评论的游戏：左边看<b>抽样 500 条评论</b>的情感与差评主题（VADER + TF-IDF），右边看 LightGBM 的好评率档位预测与特征重要性。
        </p>
      </div>
    </div>

    <!-- 选择器 -->
    <div class="card picker">
      <div class="picker-label">
        <span class="eyebrow">SELECT GAME</span>
        <span class="faint">有评论的 30 款游戏 · 每款抽样 500 条</span>
      </div>
      <el-select
        v-model="currentAppid"
        filterable
        placeholder="选择游戏（可按名称搜索）"
        class="picker-select"
        :loading="gamesLoading"
        @change="onPick"
      >
        <el-option
          v-for="g in reviewGames"
          :key="g.appid"
          :label="`${g.name} · 评论 ${g.reviews} · 总体好评率 ${pct(g.positive_rate)}`"
          :value="g.appid"
        />
      </el-select>
      <span v-if="currentMeta" class="picker-meta">
        <span class="mono">{{ currentMeta.appid }}</span>
        <span class="faint">·</span>
        <span>总体好评率（全量口径）</span>
        <b class="mono cyan-text">{{ pct(currentMeta.positive_rate) }}</b>
      </span>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

    <!-- 404 空态 -->
    <div v-if="notFound" class="card empty-card">
      <div class="empty-title">没有找到这款游戏的评论数据</div>
      <div class="faint">appid {{ currentAppid }} 不在 30 款有评论的游戏里；请从上方下拉重新选择。</div>
    </div>

    <template v-else>
      <div class="split" v-loading="loading">
        <!-- ============ 左：评论口碑 ============ -->
        <section class="card block">
          <div class="block-head">
            <span class="eyebrow">REPUTATION</span>
            <h2>评论口碑 <small>抽样 500 条评论</small></h2>
            <p class="block-desc">
              <template v-if="review">
                <b>{{ review.name }}</b> · 好评 {{ review.sentiment_distribution.positive }} · 差评
                {{ review.sentiment_distribution.negative }}（来自 reviews.voted_up，真实推荐票）
              </template>
            </p>
          </div>

          <div class="mini-grid">
            <div class="mini">
              <div class="mini-cap">情感分布（抽样 500 条）</div>
              <ChartBox :option="sentimentOption" height="200px" />
            </div>
            <div class="mini">
              <div class="mini-cap">平均情感分（VADER compound 均值）</div>
              <div class="gauge">
                <div class="gauge-value num" :class="scoreClass">{{ review ? fmtScore(review.avg_sentiment_score) : '—' }}</div>
                <div class="gauge-track">
                  <div class="gauge-mid"></div>
                  <div class="gauge-dot" :style="{ left: scorePos }"></div>
                </div>
                <div class="gauge-scale mono"><span>-1 负面</span><span>0</span><span>+1 正面</span></div>
                <div class="gauge-note faint">
                  来自 review_summary.sentiment_score；取值 [-1, 1]，与上方 voted_up 口径不同（反讽/玩梗可能不一致）。
                </div>
              </div>
            </div>
          </div>

          <div class="mini full">
            <div class="mini-cap">
              评论长度分布（4 档，按字符数）
              <span class="faint">柱=条数 · 折线=该档抽样好评率</span>
            </div>
            <ChartBox :option="lengthOption" height="240px" />
          </div>

          <div class="mini full">
            <div class="mini-cap">
              差评关键词 Top 10（TF-IDF · 来自 review_summary.negative_keywords）
              <span class="faint">count 恒为 1，按数组顺序展示，不代表权重排序</span>
            </div>
            <div class="kw-list">
              <span v-for="(k, i) in review?.top_keywords || []" :key="k.keyword + i" class="kw-chip">
                <span class="kw-idx mono">{{ String(i + 1).padStart(2, '0') }}</span>{{ k.keyword }}
              </span>
              <span v-if="!review?.top_keywords?.length" class="faint">暂无关键词</span>
            </div>
          </div>

          <div class="mini full">
            <div class="mini-cap">评论量趋势 <span class="faint">trend 字段</span></div>
            <div class="trend-empty">
              <div class="trend-icon">∅</div>
              <div>
                <div class="trend-title">暂无时间维度数据</div>
                <div class="faint trend-text">
                  trend 恒为 []：评论数据无时间戳（timestamp 全为 NULL），无法按日/月聚合；时间趋势待有带时间戳的数据后再做。
                </div>
              </div>
            </div>
          </div>

          <div class="redline">
            <b>口径红线</b>：本页评论模块为「抽样 500 条」口径；游戏总体好评率一律以全量 games.positive_rate 为准（上方选择器旁已标）。长评样本中差评占比更高（&lt;50字 92.23% → 500字+ 81.74%），只描述差异、不推断因果；措辞只用「疑似复读/模板污染/样本偏差」，不写「刷评/水军」。
          </div>
        </section>

        <!-- ============ 右：好评率预测 ============ -->
        <section class="card block">
          <div class="block-head">
            <span class="eyebrow">PREDICTION</span>
            <h2>好评率档位预测 <small>LightGBM · 5 折 CV AUC 0.8137 / 留出 0.8247</small></h2>
            <p class="block-desc">
              目标：positive_rate ≥ 0.8 记为正类「高口碑」；76 维特征（价格 / 游玩时长 / 在线 / 销量 / 年份 / genres 多热 / tags 多热），不使用 positive、negative、positive_rate（防泄漏）。
            </p>
          </div>

          <div v-if="predict" class="pred-top">
            <div class="pred-prob">
              <div class="pred-value num">{{ pct(predict.probability) }}</div>
              <div class="pred-cap">预测为「高口碑」的概率</div>
              <el-progress
                :percentage="Math.round(predict.probability * 1000) / 10"
                :stroke-width="10"
                :show-text="false"
                :color="predict.predicted_class === 1 ? '#5bc8f5' : '#f2b95c'"
              />
              <div class="pred-threshold faint mono">阈值 {{ predict.threshold }}（即好评率 80%）</div>
            </div>
            <div class="pred-label">
              <span class="tag-chip" :class="predict.predicted_class === 1 ? 'cyan' : 'amber'">
                {{ predict.label }}（predicted_class = {{ predict.predicted_class }}）
              </span>
              <div class="faint pred-name">{{ predict.name }}</div>
            </div>
          </div>

          <div class="mini full">
            <div class="mini-cap">
              特征重要性 Top 10 <span class="faint">全局归一化（和为 1）· 对同一模型所有游戏相同</span>
            </div>
            <ChartBox :option="importanceOption" height="320px" />
          </div>
        </section>
      </div>

      <div class="note-bar">
        <span><b>抽样 vs 全量</b>：30 款游戏的抽样评论好评率与全量好评率平均绝对偏差 4.94pp（最大 CoD BO3 −28.72pp），抽样好评率仅用于评论内部对比。</span>
        <span><b>模板/重复</b>：原始评论中模板 15.75%、重复冗余行 14.95%，入库样本已剔除；只能写「疑似复读/样本偏差」。</span>
        <span><b>快照</b>：游戏数据为 2026-12-20 快照。</span>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { palette, axisStyle, tooltipStyle, baseGrid, baseTextStyle } from '../charts/theme'
import { compact, pct } from '../utils/format'

const route = useRoute()
const router = useRouter()

const gamesLoading = ref(true)
const loading = ref(false)
const error = ref('')
const notFound = ref(false)

const reviewGames = ref([])
const currentAppid = ref(null)
const review = ref(null)
const predict = ref(null)

const currentMeta = computed(() => reviewGames.value.find((g) => g.appid === currentAppid.value) || null)

function fmtScore(v) {
  if (v === null || v === undefined) return '—'
  const n = Number(v)
  return (n >= 0 ? '+' : '') + n.toFixed(3)
}

const scoreClass = computed(() => {
  const v = review.value?.avg_sentiment_score
  if (v === null || v === undefined) return ''
  return v >= 0.05 ? 'gain' : v <= -0.05 ? 'loss' : 'dim'
})

const scorePos = computed(() => {
  const v = review.value?.avg_sentiment_score ?? 0
  const p = Math.max(-1, Math.min(1, Number(v)))
  return `${((p + 1) / 2) * 100}%`
})

const sentimentOption = computed(() => {
  const d = review.value?.sentiment_distribution
  if (!d) return { series: [] }
  return {
    textStyle: baseTextStyle,
    tooltip: {
      ...tooltipStyle('item'),
      formatter: (p) => `<b>${p.name}</b><br/>${compact(p.value)} 条（${p.percent}%）`,
    },
    legend: { bottom: 0, textStyle: { color: palette.dim, fontSize: 11 }, itemWidth: 10, itemHeight: 10 },
    series: [
      {
        type: 'pie',
        radius: ['52%', '74%'],
        center: ['50%', '45%'],
        avoidLabelOverlap: true,
        label: { show: false },
        emphasis: { scale: false },
        data: [
          { name: '好评', value: d.positive, itemStyle: { color: palette.green } },
          { name: '差评', value: d.negative, itemStyle: { color: palette.red } },
        ],
      },
    ],
  }
})

const lengthOption = computed(() => {
  const rows = review.value?.length_distribution || []
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, top: 30 },
    legend: { data: ['评论条数', '该档抽样好评率'], right: 0, top: 0, textStyle: { color: palette.dim, fontSize: 11 } },
    tooltip: { ...tooltipStyle('axis') },
    xAxis: { type: 'category', data: rows.map((r) => r.bucket), ...axisStyle() },
    yAxis: [
      { type: 'value', name: '条', nameTextStyle: { color: palette.dim }, ...axisStyle() },
      {
        type: 'value',
        name: '好评率',
        min: 0.5,
        max: 1,
        axisLabel: { color: palette.dim, formatter: (v) => `${Math.round(v * 100)}%` },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '评论条数',
        type: 'bar',
        barWidth: '38%',
        data: rows.map((r) => r.reviews),
        itemStyle: { borderRadius: [3, 3, 0, 0], color: 'rgba(91, 200, 245, 0.72)' },
        label: { show: true, position: 'top', color: palette.ink, fontSize: 10, fontFamily: 'monospace' },
      },
      {
        name: '该档抽样好评率',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r) => r.positive_rate),
        itemStyle: { color: palette.amber },
        lineStyle: { width: 2 },
        symbolSize: 6,
        label: {
          show: true,
          formatter: (p) => (p.value === null || p.value === undefined ? '' : `${(p.value * 100).toFixed(1)}%`),
          color: palette.amber,
          fontSize: 9,
          fontFamily: 'monospace',
        },
      },
    ],
  }
})

const importanceOption = computed(() => {
  const rows = [...(predict.value?.feature_importance || [])].reverse()
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, right: 60 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => `<b>${rows[p[0].dataIndex].feature}</b><br/>重要性 ${rows[p[0].dataIndex].importance}`,
    },
    xAxis: { type: 'value', ...axisStyle() },
    yAxis: {
      type: 'category',
      data: rows.map((r) => r.feature),
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 11 } }),
    },
    series: [
      {
        type: 'bar',
        barWidth: 10,
        data: rows.map((r) => r.importance),
        itemStyle: {
          borderRadius: [0, 3, 3, 0],
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 1, y2: 0,
            colorStops: [
              { offset: 0, color: 'rgba(242, 185, 92, 0.35)' },
              { offset: 1, color: 'rgba(242, 185, 92, 0.95)' },
            ],
          },
        },
        label: { show: true, position: 'right', formatter: (p) => Number(p.value).toFixed(3), color: palette.dim, fontSize: 10, fontFamily: 'monospace' },
      },
    ],
  }
})

async function load(aid) {
  loading.value = true
  error.value = ''
  notFound.value = false
  review.value = null
  predict.value = null

  const [r, p] = await Promise.all([api.reviews(aid), api.predict(aid)])
  loading.value = false

  if (!r.ok) {
    if (r.code === 404) {
      notFound.value = true
    } else {
      error.value = r.message
    }
  } else {
    review.value = r.data
  }
  if (p.ok) predict.value = p.data
}

function onPick(aid) {
  router.replace({ query: { appid: aid } })
  load(aid)
}

onMounted(async () => {
  gamesLoading.value = true
  const rg = await api.reviewGames()
  gamesLoading.value = false
  if (!rg.ok) {
    error.value = rg.message
    return
  }
  reviewGames.value = rg.data

  const fromQuery = Number(route.query.appid)
  let aid = reviewGames.value.some((g) => g.appid === fromQuery) ? fromQuery : 105600
  if (!reviewGames.value.some((g) => g.appid === aid)) {
    aid = reviewGames.value[0]?.appid ?? null
  }
  currentAppid.value = aid
  if (aid !== null) load(aid)
})
</script>

<style scoped>
.picker {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  padding: 12px 16px;
  margin-bottom: 12px;
}
.picker-label { display: flex; flex-direction: column; gap: 2px; }
.picker-label .faint { font-size: 11px; }
.picker-select { width: 420px; max-width: 100%; }
.picker-meta { display: inline-flex; gap: 6px; align-items: baseline; font-size: 12px; margin-left: auto; flex-wrap: wrap; }
.cyan-text { color: var(--cyan); font-size: 14px; }

.alert { margin-bottom: 12px; }

.split {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
  gap: 12px;
  align-items: start;
}

.block { padding: 18px 20px; }
.block-head { margin-bottom: 12px; }
.block-head h2 { font-size: 18px; margin: 2px 0 4px; font-weight: 600; }
.block-head h2 small { font-size: 11px; color: var(--ink-faint); font-weight: 400; margin-left: 6px; }
.block-desc { font-size: 12px; color: var(--ink-dim); margin: 0; }

.mini-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.mini {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 10px 12px;
  background: rgba(10, 18, 27, 0.35);
  margin-bottom: 10px;
}
.mini-grid .mini { margin-bottom: 0; }
.mini-grid { margin-bottom: 10px; }
.mini-cap { font-size: 12px; color: var(--ink-dim); display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.mini-cap .faint { font-size: 10px; }
.mini.full { margin-bottom: 10px; }

.gauge { padding-top: 8px; }
.gauge-value { font-size: 34px; font-weight: 700; line-height: 1.2; }
.gauge-track { position: relative; height: 4px; border-radius: 2px; background: linear-gradient(90deg, rgba(242,112,106,.55), rgba(154,184,208,.3) 50%, rgba(111,208,140,.55)); margin: 10px 0 4px; }
.gauge-mid { position: absolute; left: 50%; top: -3px; width: 1px; height: 10px; background: var(--line-strong); }
.gauge-dot { position: absolute; top: -5px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%; background: var(--ink); border: 2px solid var(--cyan); box-sizing: border-box; }
.gauge-scale { display: flex; justify-content: space-between; font-size: 10px; color: var(--ink-faint); }
.gauge-note { font-size: 11px; margin-top: 8px; line-height: 1.5; }

.kw-list { display: flex; flex-wrap: wrap; gap: 6px; padding: 10px 0 4px; }
.kw-chip {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  padding: 2px 10px;
  border-radius: 999px;
  border: 1px solid rgba(242, 112, 106, 0.35);
  background: rgba(242, 112, 106, 0.06);
  color: var(--ink);
  font-size: 12px;
}
.kw-idx { font-size: 10px; color: var(--red); }

.trend-empty {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 14px 12px;
  border: 1px dashed var(--line-strong);
  border-radius: 8px;
  margin-top: 6px;
}
.trend-icon { font-size: 24px; color: var(--ink-faint); font-family: var(--mono); line-height: 1; }
.trend-title { font-weight: 600; font-size: 13px; }
.trend-text { font-size: 11px; line-height: 1.6; }

.redline {
  font-size: 11px;
  color: var(--ink-faint);
  line-height: 1.7;
  border-top: 1px dashed var(--line);
  padding-top: 10px;
  margin-top: 6px;
}
.redline b { color: var(--amber); font-weight: 500; }

.pred-top { display: flex; justify-content: space-between; gap: 16px; align-items: flex-end; margin-bottom: 12px; flex-wrap: wrap; }
.pred-prob { flex: 1; min-width: 220px; }
.pred-value { font-size: 40px; font-weight: 700; color: var(--cyan); line-height: 1.15; }
.pred-cap { font-size: 11px; color: var(--ink-faint); margin-bottom: 6px; }
.pred-threshold { font-size: 10px; margin-top: 5px; }
.pred-label { text-align: right; }
.pred-name { font-size: 12px; margin-top: 6px; }

.empty-card { padding: 26px; }
.empty-title { font-weight: 600; margin-bottom: 4px; }

@media (max-width: 1000px) {
  .split { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .mini-grid { grid-template-columns: 1fr; }
}
</style>
