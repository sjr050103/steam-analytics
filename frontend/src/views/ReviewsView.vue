<template>
  <div class="page reviews">
    <div class="page-head">
      <div>
        <div class="eyebrow">REVIEWS &amp; PREDICTION · 04</div>
        <h1 class="page-title">口碑与预测</h1>
        <p class="page-sub">
          选一款有评论样本的游戏：左边看<b>抽样 500 条评论</b>的情感分布、评论长度分布、好评/差评关键词与 10 个差评主题；右边看 LightGBM 的<b>综合预测</b>与<b>发售前预测</b>（两个模型，特征不同，数值不同属正常）。
        </p>
      </div>
    </div>

    <!-- 选择器 -->
    <div class="card picker">
      <div class="picker-label">
        <span class="eyebrow">SELECT GAME</span>
        <span class="faint">有评论样本的 100 款游戏 · 每款抽样 500 条</span>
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
          v-for="g in pickerOptions"
          :key="g.appid"
          :label="optionLabel(g)"
          :value="g.appid"
        />
      </el-select>
      <span v-if="currentMeta" class="picker-meta">
        <span class="mono">{{ currentMeta.appid }}</span>
        <span class="faint">·</span>
        <span>总体好评率（全量口径）</span>
        <b class="mono cyan-text">{{ pct(currentMeta.positive_rate) }}</b>
      </span>
      <router-link v-if="review" class="picker-detail-link" :to="`/games/${currentAppid}`">查看该游戏详情 →</router-link>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

    <!-- 404 空态：游戏本身不存在 -->
    <div v-if="notFound" class="card empty-card">
      <div class="empty-title">没有找到这款游戏的评论数据</div>
      <div class="faint">这款游戏（编号 {{ currentAppid }}）没有进入 100 款评论样本；请从上方重新选择。</div>
    </div>

    <!-- 200 空样本：游戏存在但无评论样本（如 730） -->
    <div v-else-if="review && !hasSample" class="card empty-card">
      <div class="empty-title">{{ review.name }} 暂无评论样本</div>
      <div class="faint">该游戏暂无评论样本，请从上方选择一款有评论样本的游戏。</div>
      <div class="empty-link">
        <router-link :to="`/games/${currentAppid}`">查看 {{ review.name }} 详情 →</router-link>
      </div>
    </div>

    <template v-else>
      <div class="grid" v-loading="loading">
        <!-- 行1左：评论口碑（情感分布 + 平均情感分） -->
        <section class="card block span-7">
          <div class="block-head">
            <span class="eyebrow">REPUTATION</span>
            <h2>评论口碑 <small>抽样 500 条评论</small></h2>
            <p class="block-desc">
              <template v-if="review">
                <b>{{ review.name }}</b> · 好评 {{ review.sentiment_distribution.positive }} · 差评
                {{ review.sentiment_distribution.negative }}（来自玩家真实推荐票）
              </template>
            </p>
            <CaliberNote>
              <p>评论样本：100 款游戏各抽样 500 条（review_summary，date=all）；好评 / 差评来自 reviews.voted_up（1 = 推荐，0 = 不推荐）。</p>
              <p>抽样：100 款合计看，评论越长好评率越低（&lt;50 字 91.7% → 500 字以上 79.3%）；单款方向可不同，只描述差异、不推断因果。</p>
              <p>措辞：只写「疑似复读 / 模板污染 / 样本偏差」，不写「刷评 / 水军」。</p>
              <p>情感分与主题：VADER 词典法（−1～+1），与玩家推荐的一致率 74.0%（宽松 75.2%，n=50,000），仅供参考；差评口径以玩家是否推荐为准。主题是差评样本内 NMF 聚类（K=10），不是全量评论占比，单款可能只有部分主题有样本（如 Terraria 5/10）。</p>
              <p>差评关键词：TF-IDF 提取（review_summary.negative_keywords），count 恒为 1，按数组顺序展示，不代表权重排序。</p>
            </CaliberNote>
          </div>

          <div class="mini-grid">
            <div class="mini">
              <div class="mini-cap">情感分布（抽样 500 条）</div>
              <div class="sent-nums">
                <span class="gain">好评 {{ review?.sentiment_distribution?.positive ?? '—' }}</span>
                <span class="faint">/</span>
                <span class="loss">差评 {{ review?.sentiment_distribution?.negative ?? '—' }}</span>
                <span class="faint sent-total" v-if="review">共 {{ (review.sentiment_distribution.positive + review.sentiment_distribution.negative) }} 条</span>
              </div>
              <ChartBox :option="sentimentOption" height="180px" />
            </div>
            <div class="mini">
              <div class="mini-cap">平均情感分（VADER compound 均值）</div>
              <div class="gauge">
                <div class="gauge-value num" :class="scoreClass">{{ fmtScore(review?.avg_sentiment_score) }}</div>
                <div class="gauge-track">
                  <div class="gauge-mid"></div>
                  <div class="gauge-dot" :style="{ left: scorePos }"></div>
                </div>
                <div class="gauge-scale"><span>-1 负面</span><span>0</span><span>+1 正面</span></div>
                <div class="gauge-note faint">
                  情感分基于 VADER 词典法，与玩家推荐的一致率 {{ agreementText }}，<b class="warn">仅供参考</b>；差评以玩家是否推荐为准。
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 行1右：评论长度分布 -->
        <section class="card block span-5">
          <div class="block-head">
            <span class="eyebrow">LENGTH</span>
            <h2>评论长度分布 <small>4 档（按字符数）· 柱=条数 · 折线=该档抽样好评率</small></h2>
          </div>
          <div class="len-buckets" v-if="review?.length_distribution?.length">
            <span v-for="b in review.length_distribution" :key="b.bucket" class="len-bucket">
              <b>{{ b.bucket }}</b> {{ b.reviews }} 条
              <i class="faint">{{ b.positive_rate === null || b.positive_rate === undefined ? '—' : (b.positive_rate * 100).toFixed(1) + '%' }}</i>
            </span>
          </div>
          <ChartBox :option="lengthOption" height="240px" data-chart="length" />
        </section>

        <!-- 行2（整宽）：好评率档位预测 -->
        <section class="card block span-12">
          <div class="block-head">
            <span class="eyebrow">PREDICTION</span>
            <h2>好评率档位预测 <small>LightGBM · 综合模型（全特征 76 维）+ 发售前模型（90 维）</small></h2>
            <p class="block-desc">
              目标定义：好评率 ≥ 80% 记为「{{ TIER_NAME }}」（基准率 72.3%，3,614/5,000 达标）；判定阈值 0.5：档位概率 ≥ 50% 判为特别好评档。左为<b>综合预测</b>（含发售后指标：游玩时长 / 在线 / 拥有量 / 价格等，适合事后复盘）；右为<b>发售前预测</b>（仅价格 / 类型 / 标签 / 年份 / 成就 / 平台 / 开发商历史口碑等，适合回答「上线前能不能预判」）。
            </p>
            <CaliberNote>
              <p>模型：LightGBM 二分类。全特征 76 维：CV AUC 0.8137 / 留出 0.8247；发售前 90 维：CV AUC 0.8048 / 时间外 0.7882。</p>
              <p>目标 y = 1 if positive_rate ≥ 0.8 else 0，正类 3,614 / 5,000（72.28%）；档位按 decision_threshold 0.5 判定，threshold 0.8 只是正类定义。</p>
              <p>概率校准（严格留出）：Brier 0.1437 / ECE 0.0373；概率是模型估计，不是事实或承诺。</p>
            </CaliberNote>
          </div>

          <div v-if="predict" class="pred-grid">
            <div class="pred-card">
              <div class="pred-tag">综合预测 <span class="faint">全特征 76 维</span></div>
              <div class="pred-kicker">档位概率</div>
              <div class="pred-value num">{{ pct(predict.probability) }}</div>
              <div class="pred-cap">预测为「{{ TIER_NAME }}」的概率</div>
              <el-progress
                :percentage="Math.round(predict.probability * 1000) / 10"
                :stroke-width="10"
                :show-text="false"
                :color="predict.predicted_class === 1 ? '#5bc8f5' : '#f2b95c'"
              />
              <div class="pred-threshold faint">
                目标：好评率 ≥ 80% 记为正类 · 判定阈值 {{ predict.decision_threshold ?? 0.5 }}（档位概率 ≥ 50% 判为特别好评档）
              </div>
              <div class="pred-label">
                <span class="tag-chip" :class="predict.predicted_class === 1 ? 'cyan' : 'amber'">
                  {{ tierLabel(predict.label) }}
                </span>
              </div>
            </div>

            <div class="pred-card">
              <div class="pred-tag">发售前预测 <span class="faint">仅发售前可得信息 · 90 维</span></div>
              <template v-if="predict.pre_release">
                <div class="pred-kicker">档位概率</div>
                <div class="pred-value num" :class="{ pre: predict.pre_release.predicted_class !== predict.predicted_class }">
                  {{ pct(predict.pre_release.probability) }}
                </div>
                <div class="pred-cap">发售前（无在线/游玩时长）预测为「{{ TIER_NAME }}」的概率</div>
                <el-progress
                  :percentage="Math.round(predict.pre_release.probability * 1000) / 10"
                  :stroke-width="10"
                  :show-text="false"
                  :color="predict.pre_release.predicted_class === 1 ? '#5bc8f5' : '#f2b95c'"
                />
                <div class="pred-threshold faint">
                  目标：好评率 ≥ 80% 记为正类 · 判定阈值 {{ predict.pre_release.decision_threshold ?? 0.5 }}（档位概率 ≥ 50% 判为特别好评档）
                </div>
                <div class="pred-label">
                  <span class="tag-chip" :class="predict.pre_release.predicted_class === 1 ? 'cyan' : 'amber'">
                    {{ tierLabel(predict.pre_release.label) }}
                  </span>
                </div>
              </template>
              <template v-else>
                <div class="pred-value num dim">—</div>
                <div class="pred-cap">发售前模型未加载</div>
              </template>
            </div>
          </div>

          <div v-if="predict" class="pred-explain">
            档位概率是模型估计，不是事实或承诺，也 ≠ 预测好评率。
          </div>
        </section>

        <!-- 行3左：差评主题 -->
        <section class="card block span-7">
          <div class="block-head">
            <span class="eyebrow">TOPICS</span>
            <h2>差评主题占比 <small>Top 10 · 仅显示有样本的主题 · 按占比降序 · 差评样本内占比</small></h2>
          </div>
          <ChartBox v-if="hasTopics" :option="topicsOption" height="300px" />
          <div v-else class="trend-empty">
            <div class="trend-icon">∅</div>
            <div>
              <div class="trend-title">暂无差评主题</div>
              <div class="faint trend-text">抽样 500 条评论里没有差评（或差评太少），暂无可分析的主题。</div>
            </div>
          </div>
        </section>

        <!-- 行3右：特征重要性 -->
        <section class="card block span-5">
          <div class="block-head">
            <span class="eyebrow">FEATURES</span>
            <h2>特征重要性 Top 10 <small>综合模型 · Top 10 内归一 · 和为 1 · 对同一模型所有游戏相同</small></h2>
          </div>
          <ChartBox :option="importanceOption" height="320px" data-chart="importance" />
        </section>

        <!-- 行4（整宽）：评论关键词 -->
        <section class="card block span-12">
          <div class="block-head">
            <span class="eyebrow">KEYWORDS</span>
            <h2>评论关键词 <small>好评 Top 10 · 差评 Top 10</small></h2>
          </div>
          <div class="kw-grid">
            <div class="kw-panel">
              <div class="kw-cap pos">好评 Top 10</div>
              <div class="kw-list">
                <span v-for="(k, i) in review?.positive_keywords || []" :key="'pos-' + k + i" class="kw-chip pos">
                  <span class="kw-idx mono">{{ String(i + 1).padStart(2, '0') }}</span>{{ k }}
                </span>
                <span v-if="!review?.positive_keywords?.length" class="faint">暂无关键词</span>
              </div>
            </div>
            <div class="kw-panel">
              <div class="kw-cap neg">差评 Top 10 <span class="faint">按数组顺序展示</span></div>
              <div class="kw-list">
                <span v-for="(k, i) in review?.top_keywords || []" :key="k.keyword + i" class="kw-chip">
                  <span class="kw-idx mono">{{ String(i + 1).padStart(2, '0') }}</span>{{ k.keyword }}
                </span>
                <span v-if="!review?.top_keywords?.length" class="faint">暂无关键词</span>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div class="card redline">
        <b>口径红线</b>：本页评论为抽样 500 条/款；抽样好评率与全量好评率平均差 4.27 百分点（最大 −31.45，Batman™: Arkham Knight）。只描述差异，不推断因果。
      </div>

      <!-- 真实评论样本 -->
      <div class="card block samples" v-if="review && hasSample">
        <div class="block-head">
          <span class="eyebrow">VOICES</span>
          <h2>玩家怎么说 <small>真实评论样本 · 抽样 500 条内</small></h2>
        </div>
        <div class="sample-grid" v-if="samples">
          <div class="sample-col">
            <div class="sample-title pos">好评样本（抽样中 {{ samples.positive_total }} 条 · 展示 3 条）</div>
            <div v-for="s in samples.positive" :key="s.review_id" class="sample-item">
              <span class="tag-chip green">好评</span>
              <span class="sample-text">{{ s.text }}</span>
            </div>
            <div v-if="!samples.positive.length" class="faint">暂无好评样本</div>
          </div>
          <div class="sample-col">
            <div class="sample-title neg">差评样本（抽样中 {{ samples.negative_total }} 条 · 展示 3 条）</div>
            <div v-for="s in samples.negative" :key="s.review_id" class="sample-item">
              <span class="tag-chip red">差评</span>
              <span class="sample-text">{{ s.text }}</span>
            </div>
            <div v-if="!samples.negative.length" class="faint">暂无差评样本</div>
          </div>
        </div>
        <div v-else class="faint">加载评论样本…</div>
        <div class="faint sample-note">样本来自「抽样 500 条评论」，不代表全部评论；评论文本为英文原文。</div>
      </div>

      <div class="note-bar">
        <span><b>抽样 vs 全量</b>：100 款游戏的抽样评论好评率与全量好评率平均绝对偏差 4.27 百分点（最大 Batman™: Arkham Knight −31.45 百分点），抽样好评率仅用于评论内部对比。</span>
        <span><b>模板/重复</b>：原始评论中模板 15.75%、重复冗余行 14.95%，入库样本已剔除；只能写「疑似复读/样本偏差」。</span>
        <span><b>快照</b>：游戏数据为 2026-12-20 快照；评论样本 100 款 × 500 条。</span>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import CaliberNote from '../components/CaliberNote.vue'
import { palette, axisStyle, tooltipStyle, baseGrid, baseTextStyle } from '../charts/theme'
import { compact, num, pct } from '../utils/format'
import { featureZh, tierLabel, TIER_NAME } from '../utils/labels'

const route = useRoute()
const router = useRouter()

const gamesLoading = ref(true)
const loading = ref(false)
const error = ref('')
const notFound = ref(false)
let loadSeq = 0

const reviewGames = ref([])
const currentAppid = ref(null)
const review = ref(null)
const predict = ref(null)
const samples = ref(null)

const currentMeta = computed(() => reviewGames.value.find((g) => g.appid === currentAppid.value) || null)

// 选择器选项：若当前 appid 不在 100 款样本内（730 空样本 / 999999 不存在），
// 注入一条只用于回显的临时选项，避免选择框显示裸数字（BUG-10）。
const pickerOptions = computed(() => {
  const list = reviewGames.value
  const aid = currentAppid.value
  if (aid === null || aid === undefined || list.some((g) => g.appid === aid)) return list
  const label = review.value?.name
    ? `${review.value.name}（暂无样本）`
    : `appid ${aid}（未找到）`
  return [{ appid: aid, _temp: true, _label: label }, ...list]
})

function optionLabel(g) {
  if (g._temp) return g._label
  return `${g.name} · 样本 ${g.reviews} 条 · 总体好评率 ${pct(g.positive_rate)}`
}

const hasSample = computed(() => {
  const d = review.value?.sentiment_distribution
  return !!d && (d.positive + d.negative) > 0
})

const hasTopics = computed(() => (review.value?.topics || []).some((t) => t.share > 0))

const agreementText = computed(() => {
  const v = review.value?.vader_agreement
  if (!v) return '74.0%（宽松 75.2%，n=50,000）'
  return `${(v.strict_accuracy * 100).toFixed(1)}%（宽松 ${(v.lenient_accuracy * 100).toFixed(1)}%，n=${num(v.n)}）`
})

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
    legend: { bottom: 0, textStyle: { color: palette.dim, fontSize: 12 }, itemWidth: 10, itemHeight: 10 },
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

// U7：长度分布折线 tooltip 统一成百分比 1 位小数（不再出现 0.xxxx 裸小数）
function lengthTooltip(params) {
  if (!Array.isArray(params) || !params.length) return ''
  const head = params[0].axisValueLabel || params[0].name || ''
  const lines = params.map((p) => {
    const v = p.value
    const isRate = String(p.seriesName || '').includes('好评率')
    const val = v === null || v === undefined ? '—' : isRate ? `${(Number(v) * 100).toFixed(1)}%` : `${Number(v)} 条`
    return `${p.marker || ''}${p.seriesName}：${val}`
  })
  return `<b>${head}</b><br/>${lines.join('<br/>')}`
}

const lengthOption = computed(() => {
  const rows = review.value?.length_distribution || []
  const rates = rows.map((r) => r.positive_rate).filter((v) => v !== null && v !== undefined)
  const minRate = rates.length ? Math.min(...rates) : 0.5
  const yMin = Math.max(0, Math.floor((minRate - 0.05) * 10) / 10)
  return {
    textStyle: baseTextStyle,
    // top 48 + 图例居中：右 y 轴名「好评率」在右上角，图例放 right:0 会和它叠字
    grid: { ...baseGrid, top: 48 },
    legend: { data: ['评论条数', '该档抽样好评率'], top: 0, left: 'center', textStyle: { color: palette.dim, fontSize: 12 } },
    tooltip: { ...tooltipStyle('axis'), formatter: lengthTooltip },
    xAxis: { type: 'category', data: rows.map((r) => r.bucket), ...axisStyle() },
    yAxis: [
      { type: 'value', name: '条', nameTextStyle: { color: palette.dim, padding: [0, 0, 0, -20] }, ...axisStyle() },
      {
        type: 'value',
        name: '好评率',
        nameTextStyle: { color: palette.dim },
        min: yMin,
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
        label: { show: true, position: 'top', color: palette.ink, fontSize: 11, fontFamily: 'monospace' },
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
          fontSize: 10,
          fontFamily: 'monospace',
        },
      },
    ],
  }
})

const topicsOption = computed(() => {
  const rows = [...(review.value?.topics || [])].filter((t) => t.share > 0).reverse()
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, right: 56, left: 8 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const r = rows[p[0].dataIndex]
        return `<b>${r.name}</b><br/>占比 ${(r.share * 100).toFixed(1)}%<br/>代表词：${(r.top_words || []).slice(0, 5).join('、')}`
      },
    },
    xAxis: { type: 'value', axisLabel: { color: palette.dim, formatter: (v) => `${v}%` }, ...axisStyle() },
    yAxis: {
      type: 'category',
      data: rows.map((r) => r.name),
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 12 } }),
    },
    series: [
      {
        type: 'bar',
        barWidth: 12,
        data: rows.map((r) => Math.round(r.share * 1000) / 10),
        itemStyle: {
          borderRadius: [0, 3, 3, 0],
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 1, y2: 0,
            colorStops: [
              { offset: 0, color: 'rgba(242, 112, 106, 0.35)' },
              { offset: 1, color: 'rgba(242, 112, 106, 0.9)' },
            ],
          },
        },
        label: { show: true, position: 'right', formatter: (p) => `${p.value}%`, color: palette.dim, fontSize: 11, fontFamily: 'monospace' },
      },
    ],
  }
})

const importanceOption = computed(() => {
  const rows = [...(predict.value?.feature_importance || [])].reverse()
  const labels = rows.map((r) => featureZh(r.feature))
  return {
    textStyle: baseTextStyle,
    grid: { ...baseGrid, right: 60 },
    tooltip: {
      ...tooltipStyle('axis'),
      formatter: (p) => {
        const r = rows[p[0].dataIndex]
        return `<b>${featureZh(r.feature)}</b>（${r.feature}）<br/>重要性 ${r.importance}`
      },
    },
    xAxis: { type: 'value', ...axisStyle() },
    yAxis: {
      type: 'category',
      data: labels,
      ...axisStyle({ axisLabel: { color: palette.ink, fontSize: 12 } }),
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
        label: { show: true, position: 'right', formatter: (p) => Number(p.value).toFixed(3), color: palette.dim, fontSize: 11, fontFamily: 'monospace' },
      },
    ],
  }
})

async function load(aid) {
  const my = ++loadSeq
  loading.value = true
  error.value = ''
  notFound.value = false
  review.value = null
  predict.value = null
  samples.value = null

  const [r, p, s] = await Promise.all([
    api.reviews(aid),
    api.predict(aid),
    api.reviewSamples(aid, 3),
  ])
  if (my !== loadSeq) return
  loading.value = false

  if (!r.ok) {
    if (r.code === 404) {
      notFound.value = true
    } else {
      error.value = r.message.replace(/^参数错误：/, '')
    }
  } else {
    review.value = r.data
  }
  if (p.ok) predict.value = p.data
  if (s.ok) samples.value = s.data
}

function onPick(aid) {
  router.replace({ query: { appid: aid } })
  load(aid)
}

onMounted(async () => {
  gamesLoading.value = true
  const rg = await api.reviewGames(100)
  gamesLoading.value = false
  if (!rg.ok) {
    error.value = rg.message
    return
  }
  reviewGames.value = rg.data

  // URL 带 appid 时直接加载（即使不在 100 款内：730 走 200 空态、不存在的走 404 空态）
  const rawQuery = route.query.appid
  const fromQuery = Number(rawQuery)
  let aid
  if (Number.isInteger(fromQuery) && fromQuery > 0) {
    aid = fromQuery
  } else if (reviewGames.value.some((g) => g.appid === 105600)) {
    aid = 105600
  } else {
    aid = reviewGames.value[0]?.appid ?? null
  }
  currentAppid.value = aid
  // BUG-21：非法 appid（如 ?appid=abc）回退后，把地址栏也规范化成实际加载的 appid
  if (aid !== null && rawQuery !== undefined && String(rawQuery) !== String(aid)) {
    router.replace({ query: { ...route.query, appid: aid } })
  }
  if (aid !== null) load(aid)
})

// keep-alive 下从其他页面带 ?appid= 回到本页时，按 query 重新加载（BUG-18 配套）
watch(
  () => route.query.appid,
  (q) => {
    if (route.path !== '/reviews') return
    const n = Number(q)
    if (Number.isInteger(n) && n > 0 && n !== currentAppid.value) {
      currentAppid.value = n
      load(n)
    }
  }
)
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
.picker-label .faint { font-size: 13px; }
.picker-select { width: 420px; max-width: 100%; }
.picker-meta { display: inline-flex; gap: 6px; align-items: baseline; font-size: 13px; margin-left: auto; flex-wrap: wrap; }
.cyan-text { color: var(--cyan); font-size: 15px; }
.picker-detail-link { font-size: 13px; white-space: nowrap; }
.empty-link { margin-top: 10px; font-size: 13px; }
.alert { margin-bottom: 12px; }
.warn { color: var(--amber); font-weight: 500; }

/* 12 列网格（与市场总览同一套版式：行内卡片等高、左右对齐） */
.grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 12px;
  align-items: stretch;
}
.span-7 { grid-column: span 7; }
.span-5 { grid-column: span 5; }
.span-12 { grid-column: span 12; }
.grid > .block { padding: 16px 18px; }

.block { padding: 18px 20px; }
.block-head { margin-bottom: 12px; }
.block-head h2 { font-size: 19px; margin: 2px 0 4px; font-weight: 600; }
.block-head h2 small { font-size: 13px; color: var(--ink-faint); font-weight: 400; margin-left: 6px; }
.block-desc { font-size: 13px; color: var(--ink-dim); margin: 0; }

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
.mini-cap { font-size: 13px; color: var(--ink-dim); display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.mini-cap .faint { font-size: 13px; }
.mini.full { margin-bottom: 10px; }

.sent-nums { display: flex; align-items: baseline; gap: 6px; font-size: 13px; margin: 2px 0 0; }
.sent-nums .gain { color: var(--green); }
.sent-nums .loss { color: var(--red); }
.sent-total { margin-left: auto; font-size: 13px; }

.len-buckets { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; color: var(--ink-dim); margin: 4px 0 2px; }
.len-bucket b { color: var(--ink); font-weight: 500; }
.len-bucket i { font-style: normal; margin-left: 4px; }

.gauge { padding-top: 8px; }.gauge-value { font-size: 36px; font-weight: 700; line-height: 1.2; }
.gauge-track { position: relative; height: 4px; border-radius: 2px; background: linear-gradient(90deg, rgba(242,112,106,.55), rgba(154,184,208,.3) 50%, rgba(111,208,140,.55)); margin: 10px 0 4px; }
.gauge-mid { position: absolute; left: 50%; top: -3px; width: 1px; height: 10px; background: var(--line-strong); }
.gauge-dot { position: absolute; top: -5px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%; background: var(--ink); border: 2px solid var(--cyan); box-sizing: border-box; }
.gauge-scale { display: flex; justify-content: space-between; font-size: 13px; color: var(--ink-faint); }
.gauge-note { font-size: 13px; margin-top: 8px; line-height: 1.5; }

.kw-list { display: flex; flex-wrap: wrap; gap: 6px; padding: 10px 0 4px; }
.kw-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.kw-panel { border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; background: rgba(10, 18, 27, 0.35); min-width: 0; }
.kw-panel .kw-list { padding: 6px 0 0; }
.kw-cap { font-size: 13px; color: var(--ink-dim); display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.kw-cap.pos { color: var(--green); }
.kw-cap.neg { color: var(--red); }
.kw-cap .faint { font-size: 13px; }
.kw-chip {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  padding: 2px 10px;
  border-radius: 999px;
  border: 1px solid rgba(242, 112, 106, 0.35);
  background: rgba(242, 112, 106, 0.06);
  color: var(--ink);
  font-size: 13px;
}
.kw-chip.pos { border-color: rgba(111, 208, 140, 0.4); background: rgba(111, 208, 140, 0.06); }
.kw-chip.pos .kw-idx { color: var(--green); }
.kw-idx { font-size: 13px; color: var(--red); }

.trend-empty {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 14px 12px;
  border: 1px dashed var(--line-strong);
  border-radius: 8px;
  margin-top: 6px;
}
.trend-icon { font-size: 25px; color: var(--ink-faint); font-family: var(--mono); line-height: 1; }
.trend-title { font-weight: 600; font-size: 14px; }
.trend-text { font-size: 13px; line-height: 1.6; }

.redline {
  font-size: 13px;
  color: var(--ink-faint);
  line-height: 1.7;
  margin-top: 12px;
  padding: 10px 16px;
}
.redline b { color: var(--amber); font-weight: 500; }

.pred-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 8px; }
.pred-card { border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; background: rgba(10, 18, 27, 0.35); min-width: 0; }
.pred-label .tag-chip { white-space: normal; line-height: 1.5; }
.pred-tag { font-size: 13px; color: var(--ink-dim); margin-bottom: 2px; }
.pred-tag .faint { font-size: 13px; }
.pred-kicker { font-size: 13px; color: var(--ink-dim); font-weight: 600; letter-spacing: 0.04em; margin-top: 2px; }
.pred-value { font-size: 36px; font-weight: 700; color: var(--cyan); line-height: 1.15; }
.pred-value.pre { color: var(--amber); }
.pred-cap { font-size: 13px; color: var(--ink-faint); margin-bottom: 6px; }
.pred-threshold { font-size: 13px; margin-top: 5px; }
.pred-label { margin-top: 8px; }
.pred-explain { font-size: 13px; color: var(--ink-dim); line-height: 1.7; margin-bottom: 10px; }

.samples { margin-top: 12px; }
.sample-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.sample-title { font-size: 13px; font-weight: 600; margin-bottom: 6px; }
.sample-title.pos { color: var(--green); }
.sample-title.neg { color: var(--red); }
.sample-item { display: flex; gap: 8px; align-items: flex-start; padding: 8px 10px; border: 1px solid var(--line); border-radius: 8px; margin-bottom: 8px; background: rgba(10, 18, 27, 0.3); }
.sample-text { font-size: 13px; color: var(--ink-dim); line-height: 1.6; word-break: break-word; }
.sample-note { font-size: 13px; margin-top: 6px; }

.empty-card { padding: 26px; }
.empty-title { font-weight: 600; margin-bottom: 4px; }

@media (max-width: 1000px) {
  .span-7, .span-5 { grid-column: span 12; }
  .pred-grid { grid-template-columns: 1fr; }
  .sample-grid { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .mini-grid { grid-template-columns: 1fr; }
}
</style>
