<template>
  <div class="page games">
    <div class="page-head">
      <div>
        <div class="eyebrow">GAME LIBRARY · 02</div>
        <h1 class="page-title">游戏库</h1>
        <p class="page-sub">共 5,000 款（按评论数取 Top 5,000，非全市场）：按关键词、标签、价格和好评率筛选；点击任意一行进入详情与相似推荐。</p>
      </div>
    </div>

    <!-- 筛选条 -->
    <div class="card filter-bar">
      <el-input
        v-model="filters.q"
        placeholder="搜索游戏名，如 Hades"
        clearable
        class="f-q"
        @keyup.enter="search(1)"
        @clear="search(1)"
      />
      <el-input-number v-model="filters.min_price" :min="0" :max="200" :step="1" placeholder="价格下限" controls-position="right" class="f-num" />
      <span class="f-dash">—</span>
      <el-input-number v-model="filters.max_price" :min="0" :max="200" :step="1" placeholder="价格上限" controls-position="right" class="f-num" />
      <el-select v-model="filters.min_score" placeholder="最低好评率" clearable class="f-score">
        <el-option label="不限" value="" />
        <el-option label="≥ 60%" value="0.6" />
        <el-option label="≥ 70%" value="0.7" />
        <el-option label="≥ 80%" value="0.8" />
        <el-option label="≥ 90%" value="0.9" />
      </el-select>
      <el-select v-model="filters.tag" placeholder="标签（真实标签）" clearable filterable class="f-tag">
        <el-option v-for="t in tagOptions" :key="t.tag" :label="`${tagZhText(t.tag)}（${t.games}）`" :value="t.tag">
          {{ t.tag }}<span v-if="tagZh(t.tag)" class="zh">{{ ' ' + tagZh(t.tag) }}</span>（{{ t.games }}）
        </el-option>
      </el-select>
      <el-button type="primary" :loading="loading" @click="search(1)">搜索</el-button>
      <el-button plain @click="reset">重置</el-button>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

    <!-- 结果表 -->
    <div class="card result-card" v-loading="loading">
      <div class="result-head">
        <span>
          共 <b class="num">{{ num(total) }}</b> 款
          <template v-if="hasFilter">（已应用筛选）</template>
        </span>
        <span class="faint">按评论总数降序 · 每页 {{ pageSize }} 条</span>
      </div>

      <!-- 150% 页面缩放时允许横向滚动，列内容不被裁半截（U9） -->
      <div class="table-scroll">
      <el-table
        :data="items"
        class="table"
        empty-text="没有符合条件的游戏，试试放宽筛选条件"
        @row-click="(row) => goDetail(row.appid)"
      >
        <el-table-column label="游戏" min-width="260">
          <template #default="{ row }">
            <div class="game-cell">
              <!-- key 绑 appid + 重试次数：翻页/重试都换新 <img> 元素（避免复用旧节点导致新封面不加载）；不用 lazy -->
              <img
                v-if="row.header_image && !brokenCovers[row.appid]"
                :key="`cover-${row.appid}-${coverRetry[row.appid] || 0}`"
                :src="coverSrc(row)"
                :alt="row.name"
                decoding="async"
                referrerpolicy="no-referrer"
                class="cover"
                @error="onCoverError(row)"
              />
              <span v-else :key="`ph-${row.appid}`" class="cover cover--placeholder" :aria-label="row.name">{{ (row.name || '?').slice(0, 1) }}</span>
              <span class="game-cell-text">
                <span class="name">{{ row.name }}</span>
                <span class="appid mono faint">{{ row.appid }}</span>
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="发行年份" prop="release_year" width="90" align="center" />
        <el-table-column label="价格（USD）" width="110" align="right">
          <template #default="{ row }">
            <span :class="row.price === 0 ? 'free' : 'mono'">{{ usd(row.price) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="好评率" width="170">
          <template #default="{ row }">
            <div class="rate-cell">
              <el-progress
                :percentage="pctNum(row.positive_rate)"
                :stroke-width="6"
                :show-text="false"
                :color="rateColor(row.positive_rate)"
              />
              <span class="mono rate-text">{{ pct(row.positive_rate) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="评论总数" width="110" align="right">
          <template #default="{ row }">
            <NumText :text="compact(row.reviews_total)" />
          </template>
        </el-table-column>
        <el-table-column label="在线" width="90" align="right">
          <template #default="{ row }">
            <span class="dim"><NumText :text="compact(row.ccu)" /></span>
          </template>
        </el-table-column>
        <el-table-column label="品类" min-width="150">
          <template #default="{ row }">
            <span class="genres" :title="genreListZhText(row.genres)"><GenreList :raw="row.genres" /></span>
          </template>
        </el-table-column>
      </el-table>
      </div>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="prev, pager, next, jumper"
          background
          @current-change="search"
        />
      </div>
    </div>

    <div class="note-bar">
      <span><b>样本口径</b>：全市场 156,468 款 → 按评论数取 Top 5,000（入库门槛 1,908 条），非全市场。</span>
      <span><b>标签</b>：下拉为库内真实标签（共 462 个），无精确「Roguelike」。</span>
      <span><b>口径</b>：好评率为全量口径；评论总数为 positive + negative；价格单位为美元（USD）。</span>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api'
import { compact, num, pct, pctNum, usd } from '../utils/format'
import { tagZhText, tagZh, genreListZhText } from '../utils/labels'
import GenreList from '../components/GenreList.vue'
import NumText from '../components/NumText.vue'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const error = ref('')
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const tagOptions = ref([])
const brokenCovers = reactive({})
// 封面偶发加载失败（Steam CDN 抖动）时自动重试：0 → 1 → 2 次，仍失败才显示占位
const coverRetry = reactive({})

function coverSrc(row) {
  const n = coverRetry[row.appid] || 0
  if (!n || !row.header_image) return row.header_image
  // 加一个重试参数，避免命中浏览器缓存里的失败结果
  return `${row.header_image}${row.header_image.includes('?') ? '&' : '?'}_retry=${n}`
}

function onCoverError(row) {
  const n = coverRetry[row.appid] || 0
  if (n < 2) {
    // 延迟后换 key 重建 <img> 重新请求
    setTimeout(() => {
      coverRetry[row.appid] = n + 1
    }, 600 + n * 800)
  } else {
    brokenCovers[row.appid] = true
  }
}

const filters = reactive({
  q: '',
  tag: '',
  min_price: null,
  max_price: null,
  min_score: '',
})

// 3.2：只反映「已实际搜索」的条件，未点搜索前的输入改动不显示「（已应用筛选）」
const applied = ref({ q: '', tag: '', min_score: '', min_price: null, max_price: null })
const hasFilter = computed(() => {
  const a = applied.value
  return !!(a.q || a.tag || a.min_score !== '' || a.min_price !== null || a.max_price !== null)
})

function snapshotFilters() {
  applied.value = {
    q: filters.q.trim(),
    tag: filters.tag || '',
    min_score:
      filters.min_score === '' || filters.min_score === null || filters.min_score === undefined
        ? ''
        : String(filters.min_score),
    min_price: filters.min_price ?? null,
    max_price: filters.max_price ?? null,
  }
}

function rateColor(rate) {
  if (rate === null || rate === undefined) return '#5f7284'
  if (rate >= 0.9) return '#5bc8f5'
  if (rate >= 0.8) return '#6fd08c'
  if (rate >= 0.6) return '#f2b95c'
  return '#f2706a'
}

// U17：筛选条件与页码写进 URL query（刷新 / 分享可还原）
function syncQuery(p) {
  const a = applied.value
  const q = {}
  if (a.q) q.q = a.q
  if (a.tag) q.tag = a.tag
  if (a.min_score !== '' && a.min_score !== null && a.min_score !== undefined) q.min_score = String(a.min_score)
  if (a.min_price !== null && a.min_price !== undefined) q.min_price = String(a.min_price)
  if (a.max_price !== null && a.max_price !== undefined) q.max_price = String(a.max_price)
  if (p > 1) q.page = String(p)
  const cur = route.query
  const keys = new Set([...Object.keys(q), ...Object.keys(cur)])
  let same = true
  for (const k of keys) {
    if (String(q[k] ?? '') !== String(cur[k] ?? '')) {
      same = false
      break
    }
  }
  if (!same) router.replace({ path: '/games', query: q })
}

function parseQueryToState() {
  const q = route.query
  const s = (v) => (typeof v === 'string' ? v : Array.isArray(v) ? String(v[0] ?? '') : '')
  filters.q = s(q.q)
  filters.tag = s(q.tag)
  filters.min_score = s(q.min_score)
  const pmin = s(q.min_price)
  const pmax = s(q.max_price)
  filters.min_price = pmin !== '' && Number.isFinite(Number(pmin)) ? Number(pmin) : null
  filters.max_price = pmax !== '' && Number.isFinite(Number(pmax)) ? Number(pmax) : null
  snapshotFilters()
  const pn = Number(s(q.page))
  return Number.isInteger(pn) && pn > 1 ? pn : 1
}

let searchSeq = 0
async function search(p = 1) {
  const my = ++searchSeq
  // 每次翻页 / 重新筛选清空封面失败/重试标记，给之前偶发加载失败的图一次重试机会
  for (const k of Object.keys(brokenCovers)) delete brokenCovers[k]
  for (const k of Object.keys(coverRetry)) delete coverRetry[k]
  // 只有第 1 页（点搜索 / 回车 / 重置）才刷新已应用条件快照；翻页沿用上次快照
  if (p === 1) snapshotFilters()
  syncQuery(p)
  const a = applied.value
  loading.value = true
  error.value = ''
  page.value = p
  const params = { page: p, page_size: pageSize }
  if (a.q) params.q = a.q
  if (a.tag) params.tag = a.tag
  if (a.min_score !== '' && a.min_score !== null && a.min_score !== undefined) {
    params.min_score = Number(a.min_score)
  }
  if (a.min_price !== null && a.min_price !== undefined) params.min_price = a.min_price
  if (a.max_price !== null && a.max_price !== undefined) params.max_price = a.max_price

  const r = await api.games(params)
  if (my !== searchSeq) return
  loading.value = false
  if (!r.ok) {
    error.value = r.message.replace(/^参数错误：/, '')
    items.value = []
    total.value = 0
    return
  }
  // 页码超出总页数（如手改 URL ?page=2 但只有 3 条）→ 回落到第 1 页
  const totalPages = Math.max(1, Math.ceil(r.data.total / pageSize))
  if (p > totalPages && p > 1) {
    page.value = 1
    return search(1)
  }
  items.value = r.data.items
  total.value = r.data.total
}

function reset() {
  filters.q = ''
  filters.tag = ''
  filters.min_price = null
  filters.max_price = null
  filters.min_score = ''
  search(1)
}

function goDetail(appid) {
  router.push(`/games/${appid}`)
}

async function loadTags() {
  const r = await api.tags(500)
  if (r.ok) tagOptions.value = r.data
}

onMounted(() => {
  loadTags()
  const p = parseQueryToState()
  search(p)
})
</script>

<style scoped>
.alert { margin-bottom: 14px; }

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px 14px;
  margin-bottom: 12px;
}
.f-q { width: 260px; }
.f-num { width: 120px; }
.f-score { width: 200px; }
.f-tag { width: 200px; }
.f-dash { color: var(--ink-faint); }

.result-card { padding: 12px 14px; }
.result-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--ink-dim);
}
.result-head b { color: var(--cyan); font-size: 15px; }

.table {
  --el-table-bg-color: transparent;
  --el-table-tr-bg-color: transparent;
  --el-table-header-bg-color: rgba(154, 184, 208, 0.05);
  --el-table-border-color: var(--line);
  --el-table-row-hover-bg-color: rgba(91, 200, 245, 0.07);
  --el-table-text-color: var(--ink);
}
.table :deep(.el-table__row) { cursor: pointer; }

.name { color: var(--ink); font-weight: 500; }
.appid { margin-left: 8px; font-size: 13px; }
.free { color: var(--green); }
.genres { font-size: 13px; }

.game-cell { display: flex; align-items: center; gap: 10px; }
.game-cell-text { display: flex; align-items: baseline; min-width: 0; }
.cover {
  width: 74px;
  height: 35px;
  flex: none;
  object-fit: cover;
  border-radius: 4px;
  background: #12212e;
  display: inline-block;
}
.cover--placeholder {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--ink-faint);
  font-family: var(--mono);
  font-size: 14px;
}

.rate-cell { display: flex; align-items: center; gap: 8px; }
.rate-cell .el-progress { flex: 1; min-width: 60px; }
.rate-text { font-size: 13px; color: var(--ink); width: 50px; text-align: right; }

/* U9：150% 缩放下表格横向滚动，列不被裁 */
.table-scroll { width: 100%; overflow-x: auto; }
.table { min-width: 1000px; }
.table :deep(.cell) { white-space: normal; word-break: break-word; }
.genres { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.pager { display: flex; justify-content: flex-end; padding-top: 10px; }
</style>
