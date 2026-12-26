<template>
  <div class="page preference">
    <div class="page-head">
      <div>
        <div class="eyebrow">PREFERENCE RECOMMENDER · 03</div>
        <h1 class="page-title">偏好推荐</h1>
        <p class="page-sub">
          选标签、给价格区间和最低好评率，按 0.5×标签匹配 + 0.3×好评率 + 0.2×拥有量 打分，返回 Top 20 并说明理由。
        </p>
      </div>
    </div>

    <div class="layout">
      <!-- 左：条件表单 -->
      <aside class="card form">
        <div class="card-title"><span>推荐条件</span><small>全部可选</small></div>

        <div class="field">
          <label>标签（命中任意一个即可）</label>
          <el-select
            v-model="form.tags"
            multiple
            :multiple-limit="5"
            filterable
            collapse-tags
            collapse-tags-tooltip
            :max-collapse-tags="4"
            placeholder="选择 1–5 个标签"
            class="full"
          >
            <el-option v-for="t in tagOptions" :key="t.tag" :label="`${tagZhText(t.tag)}（${t.games}）`" :value="t.tag">
              {{ t.tag }}<span v-if="tagZh(t.tag)" class="zh">{{ ' ' + tagZh(t.tag) }}</span>（{{ t.games }}）
            </el-option>
          </el-select>
          <div class="field-hint">最多选 5 个标签（OR 关系）；共 462 个真实标签，无精确「Roguelike」，请选 Rogue-like / Action Roguelike 等。</div>
          <div v-if="form.tags.length === 0" class="field-hint">未选标签：点「获取推荐」会回退到全站热门（不做标签匹配）。</div>
        </div>

        <div class="field">
          <label>价格区间（美元）</label>
          <div class="price-row">
            <el-input-number v-model="form.price_min" :min="0" :max="200" :step="5" controls-position="right" placeholder="最低" />
            <span class="faint">—</span>
            <el-input-number v-model="form.price_max" :min="0" :max="200" :step="5" controls-position="right" placeholder="最高" />
          </div>
        </div>

        <div class="field">
          <div class="field-row">
            <label>最低好评率</label>
            <span class="field-val" :class="{ mono: form.minRatePct > 0 }">{{ form.minRatePct > 0 ? `≥ ${form.minRatePct}%` : '不限' }}</span>
          </div>
          <el-slider v-model="form.minRatePct" :min="0" :max="100" :step="5" :format-tooltip="(v) => `${v}%`" />
          <div class="field-hint">不设 = 不限；打开下方开关只看免费游戏。</div>
        </div>

        <div class="field inline">
          <label>仅免费游戏</label>
          <el-switch v-model="form.free_only" />
        </div>

        <div class="field">
          <label>返回条数</label>
          <el-input-number v-model="form.top" :min="1" :max="100" :step="5" controls-position="right" />
        </div>

        <div class="form-actions">
          <el-button type="primary" :loading="loading" @click="submit">获取推荐</el-button>
          <el-button plain @click="preset">重置</el-button>
        </div>

        <div class="presets">
          <div class="presets-title">快捷组合</div>
          <el-button size="small" plain @click="applyPreset('rogue')">Rogue 系 · ≤$30 · ≥80%</el-button>
          <el-button size="small" plain @click="applyPreset('indie')">独立精品 · ≤$20 · ≥90%</el-button>
          <el-button size="small" plain @click="applyPreset('free')">免费多人</el-button>
        </div>
      </aside>

      <!-- 右：结果 -->
      <section class="results">
        <div class="result-head">
          <div v-if="result">
            <span class="eyebrow">RESULT</span>
            <div class="result-title">
              <b class="num">{{ result.total_candidates }}</b> 款候选
              <span class="faint">→</span>
              取前 <b class="num">{{ result.items.length }}</b>
            </div>
          </div>
          <div v-else class="faint result-title">设置条件后点击「获取推荐」</div>
          <div class="faint">按得分降序</div>
        </div>

        <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

        <div v-loading="loading">
          <div v-if="result && result.items.length === 0" class="card empty-card">
            <div class="empty-title">没有符合条件的游戏</div>
            <div class="faint">试试放宽价格区间、去掉标签或降低最低好评率。</div>
          </div>

          <div v-for="(r, i) in result?.items || []" :key="r.appid" class="card rec-card">
            <div class="rec-rank mono">{{ String(i + 1).padStart(2, '0') }}</div>
            <div class="rec-body">
              <div class="rec-top">
                <router-link :to="`/games/${r.appid}`" class="rec-name">{{ r.name }}</router-link>
                <span class="mono faint rec-id">{{ r.appid }}</span>
                <span v-if="r.release_year" class="faint">· {{ r.release_year }}</span>
                <span class="faint">· <GenreList v-if="r.genres" :raw="r.genres" /></span>
              </div>
              <div class="rec-tags">
                <span v-for="t in r.matched_tags" :key="t" class="tag-chip cyan">{{ t }}<span v-if="tagZh(t)" class="zh">{{ ' ' + tagZh(t) }}</span></span>
                <span v-if="!r.matched_tags.length" class="tag-chip">无标签命中</span>
              </div>
              <div class="rec-reason">{{ reasonText(r) }}</div>
              <div class="rec-break" v-if="r.score_breakdown">
                <div class="break-bar" :title="breakTitle(r.score_breakdown)">
                  <span class="b-tag" :style="{ width: barW(r.score_breakdown, 'tag_match') }"></span>
                  <span class="b-rate" :style="{ width: barW(r.score_breakdown, 'positive_rate') }"></span>
                  <span class="b-own" :style="{ width: barW(r.score_breakdown, 'owners') }"></span>
                </div>
                <div class="break-legend">
                  <span><i class="dot tag"></i>标签匹配 权重 50% · 贡献 {{ fmt3(r.score_breakdown.tag_match) }}</span>
                  <span><i class="dot rate"></i>好评率 权重 30% · 贡献 {{ fmt3(r.score_breakdown.positive_rate) }}</span>
                  <span><i class="dot own"></i>拥有量 权重 20% · 贡献 {{ fmt3(r.score_breakdown.owners) }}</span>
                </div>
              </div>
            </div>
            <div class="rec-side">
              <div class="rec-num num">{{ Number(r.score).toFixed(3) }}</div>
              <div class="rec-cap">综合得分</div>
              <div class="rec-facts">
                <span :class="r.price === 0 ? 'gain' : 'mono'">{{ usd(r.price) }}</span>
                <span class="mono gain">{{ pct(r.positive_rate) }}</span>
                <span class="dim">{{ compact(r.owners_mid) }} 玩家拥有</span>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>

    <div class="note-bar">
      <span><b>打分</b>：综合得分 = 0.5 × 标签匹配 + 0.3 × 好评率 + 0.2 × 玩家拥有量；三项加权贡献见每张卡片的色条，合计 ≈ 综合得分。</span>
      <span><b>口径</b>：标签匹配 = 命中标签数 ÷ 已选标签数（多选为「或」关系，命中任意一个即算）；好评率为全量好评率；玩家拥有量为 SteamSpy 区间估算中值，拥有量得分按 log₁₀(拥有量+1) ÷ log₁₀(库内最高拥有量+1) 折成 0–1。</span>
      <span><b>注意</b>：标签选 1–5 个；最低价不能高于最高价；价格单位为美元（USD），0 为免费。</span>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { compact, pct, usd } from '../utils/format'
import { tagZh, tagZhText } from '../utils/labels'
import GenreList from '../components/GenreList.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const error = ref('')
const result = ref(null)
const tagOptions = ref([])
let submitSeq = 0

const form = reactive({
  tags: [],
  price_min: null,
  price_max: null,
  minRatePct: 0,
  free_only: false,
  top: 20,
})

function fmt3(v) {
  return v === null || v === undefined ? '0' : Number(v).toFixed(3)
}

/** 三段堆叠条（3.3）：按三项贡献值之和归一，三段加起来正好占满 100% */
function barW(b, key) {
  const keys = ['tag_match', 'positive_rate', 'owners']
  const vals = keys.map((k) => Math.max(0, Number(b && b[k]) || 0))
  const sum = vals.reduce((s, v) => s + v, 0)
  if (!sum) return '0%'
  return `${(vals[keys.indexOf(key)] / sum) * 100}%`
}

function breakTitle(b) {
  return `标签匹配 权重 50% · 贡献 ${fmt3(b.tag_match)}；好评率 权重 30% · 贡献 ${fmt3(b.positive_rate)}；拥有量 权重 20% · 贡献 ${fmt3(b.owners)}`
}

function buildBody() {
  const body = { top: form.top, free_only: form.free_only }
  if (form.tags.length) body.tags = form.tags
  if (form.price_min !== null && form.price_min !== undefined) body.price_min = form.price_min
  if (form.price_max !== null && form.price_max !== undefined) body.price_max = form.price_max
  if (form.minRatePct > 0) body.min_positive_rate = form.minRatePct / 100
  return body
}

function buildQuery() {
  const q = {}
  if (form.tags.length) q.tags = form.tags.join(',')
  if (form.price_min !== null && form.price_min !== undefined) q.price_min = String(form.price_min)
  if (form.price_max !== null && form.price_max !== undefined) q.price_max = String(form.price_max)
  if (form.minRatePct > 0) q.min_rate = String(form.minRatePct)
  if (form.free_only) q.free_only = '1'
  if (form.top !== 20) q.top = String(form.top)
  return q
}

// U17：条件写进 URL query（刷新 / 分享可还原）
function syncQuery() {
  const q = buildQuery()
  const cur = route.query
  const keys = new Set([...Object.keys(q), ...Object.keys(cur)])
  let same = true
  for (const k of keys) {
    if (String(q[k] ?? '') !== String(cur[k] ?? '')) {
      same = false
      break
    }
  }
  if (!same) router.replace({ path: '/preference', query: q })
}

function readQueryToForm() {
  const q = route.query
  const s = (v) => (typeof v === 'string' ? v : Array.isArray(v) ? String(v[0] ?? '') : '')
  const tags = s(q.tags)
  form.tags = tags ? tags.split(',').filter(Boolean) : []
  const pmin = s(q.price_min)
  const pmax = s(q.price_max)
  form.price_min = pmin !== '' && Number.isFinite(Number(pmin)) ? Number(pmin) : null
  form.price_max = pmax !== '' && Number.isFinite(Number(pmax)) ? Number(pmax) : null
  const mr = Number(s(q.min_rate))
  form.minRatePct = Number.isFinite(mr) && s(q.min_rate) !== '' ? Math.min(100, Math.max(0, mr)) : 0
  form.free_only = s(q.free_only) === '1' || s(q.free_only) === 'true'
  const rawTop = s(q.top)
  const tp = Number(rawTop)
  form.top = rawTop !== '' && Number.isInteger(tp) ? Math.min(100, Math.max(1, tp)) : 20
  return Object.keys(q).length > 0
}

// 结果卡理由：上面已有 matched_tags 药丸，reason 前缀「匹配标签：…；」重复 → 展示时去掉（P0-7）
function reasonText(r) {
  if (!r) return ''
  const reason = r.reason || ''
  return r.matched_tags && r.matched_tags.length ? reason.replace(/^匹配标签：[^；]*；/, '') : reason
}

async function submit() {
  // 最低价 > 最高价：前端先拦下，不把后端 422 的字段名文案暴露给用户
  if (
    form.price_min !== null && form.price_min !== undefined &&
    form.price_max !== null && form.price_max !== undefined &&
    form.price_min > form.price_max
  ) {
    error.value = '最低价不能高于最高价'
    result.value = null
    return
  }
  syncQuery()
  const my = ++submitSeq
  loading.value = true
  error.value = ''
  const r = await api.preference(buildBody())
  if (my !== submitSeq) return
  loading.value = false
  if (!r.ok) {
    error.value = r.message.replace(/^参数错误：/, '')
    result.value = null
    return
  }
  result.value = r.data
}

function clearForm() {
  form.tags = []
  form.price_min = null
  form.price_max = null
  form.minRatePct = 0
  form.free_only = false
  form.top = 20
  error.value = ''
  result.value = null
}

function preset() {
  clearForm()
  if (Object.keys(route.query).length) router.replace({ path: '/preference', query: {} })
}

function applyPreset(kind) {
  clearForm()
  if (kind === 'rogue') {
    form.tags = ['Rogue-like', 'Action Roguelike', 'Rogue-lite']
    form.price_max = 30
    form.minRatePct = 80
  } else if (kind === 'indie') {
    form.tags = ['Indie']
    form.price_max = 20
    form.minRatePct = 90
  } else if (kind === 'free') {
    form.tags = ['Multiplayer', 'Free to Play']
    form.free_only = true
  }
  submit()
}

onMounted(async () => {
  const r = await api.tags(500)
  if (r.ok) tagOptions.value = r.data
  // URL 带条件（刷新 / 分享链接）→ 还原表单并自动请求
  if (readQueryToForm()) submit()
})
</script>

<style scoped>
.layout {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}
.form { position: sticky; top: 70px; padding: 16px; }
.field { margin-bottom: 14px; }
.field > label { display: block; font-size: 13px; color: var(--ink-dim); margin-bottom: 5px; }
.field-row { display: flex; justify-content: space-between; align-items: baseline; }
.field-row > label { font-size: 13px; color: var(--ink-dim); margin-bottom: 5px; }
.field-val { font-size: 13px; color: var(--cyan); font-family: var(--mono); }
.field.inline { display: flex; justify-content: space-between; align-items: center; }
.field.inline > label { margin-bottom: 0; }
.field-hint { font-size: 13px; color: var(--ink-faint); margin-top: 4px; line-height: 1.5; }
.full { width: 100%; }
.price-row { display: flex; align-items: center; gap: 6px; }
.price-row .el-input-number { flex: 1; }

.form-actions { display: flex; gap: 8px; margin: 6px 0 16px; }
.presets { border-top: 1px dashed var(--line); padding-top: 12px; display: flex; flex-wrap: wrap; gap: 6px; }
.presets-title { width: 100%; font-size: 13px; color: var(--ink-dim); margin-bottom: 2px; }
.presets .el-button { margin-left: 0; }

.result-head { display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 10px; gap: 10px; }
.result-title { font-size: 14px; }
.result-title b { color: var(--cyan); font-size: 17px; }
.alert { margin-bottom: 10px; }

.rec-card { display: flex; gap: 12px; align-items: flex-start; margin-bottom: 8px; padding: 12px 16px; }
.rec-rank { color: var(--ink-faint); font-size: 13px; padding-top: 3px; }
.rec-body { flex: 1; min-width: 0; }
.rec-top { font-size: 14px; display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
.rec-name { font-weight: 600; font-size: 16px; color: var(--ink); }
.rec-name:hover { color: var(--cyan); text-decoration: none; }
.rec-id { font-size: 13px; }
.rec-tags { display: flex; flex-wrap: wrap; gap: 5px; margin: 5px 0; }
.rec-reason { font-size: 13px; color: var(--ink-dim); }
.rec-side { text-align: right; flex: none; }
.rec-num { color: var(--amber); font-size: 22px; font-weight: 600; line-height: 1.2; }
.rec-cap { font-size: 13px; color: var(--ink-faint); }
.rec-facts { display: flex; flex-direction: column; gap: 2px; font-size: 13px; margin-top: 6px; }

.rec-break { margin-top: 8px; max-width: 420px; }
.break-bar { display: flex; height: 6px; border-radius: 3px; overflow: hidden; background: rgba(154, 184, 208, 0.12); }
.break-bar span { display: block; height: 100%; }
.break-bar .b-tag { background: #5bc8f5; }
.break-bar .b-rate { background: #f2b95c; }
.break-bar .b-own { background: #a78bfa; }
.break-legend { display: flex; flex-wrap: wrap; gap: 2px 12px; font-size: 13px; color: var(--ink-faint); margin-top: 4px; }
.break-legend .dot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; margin-right: 4px; vertical-align: 1px; }
.dot.tag { background: #5bc8f5; }
.dot.rate { background: #f2b95c; }
.dot.own { background: #a78bfa; }

.empty-card { padding: 26px; text-align: center; }
.empty-title { font-weight: 600; margin-bottom: 4px; }

@media (max-width: 900px) {
  .layout { grid-template-columns: 1fr; }
  .form { position: static; }
}
</style>
