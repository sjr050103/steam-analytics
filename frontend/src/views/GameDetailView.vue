<template>
  <div class="page detail">
    <div class="crumb">
      <router-link to="/games">← 游戏库</router-link>
      <span class="faint">/</span>
      <span class="mono faint">appid {{ appid }}</span>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

    <div v-if="game" class="head card" v-loading="loading">
      <div class="head-main">
        <h1 class="page-title">{{ game.name }}</h1>
        <div class="head-meta">
          <span>{{ game.developer || '—' }}<template v-if="game.publisher"> · {{ game.publisher }}</template></span>
          <span class="faint">·</span>
          <span>{{ game.release_year }} 年</span>
          <span class="faint">·</span>
          <span class="mono">{{ game.genres }}</span>
        </div>
        <div class="tag-row">
          <span v-for="t in game.tags" :key="t" class="tag-chip">{{ t }}</span>
        </div>
      </div>
      <div class="head-side">
        <div class="score-block">
          <div class="score-value num">{{ pct(game.positive_rate) }}</div>
          <div class="score-label">全量好评率</div>
        </div>
        <div class="price-block">
          <div class="price-value num">{{ usd(game.price) }}</div>
          <div class="score-label">
            <template v-if="game.discount > 0">原价 ${{ game.initial_price }} · 折扣 {{ game.discount }}%</template>
            <template v-else>现价（美元）</template>
          </div>
        </div>
      </div>
    </div>

    <div v-if="game" class="stat-grid">
      <div class="card stat">
        <div class="stat-k">评论总数</div>
        <div class="stat-v num">{{ compact(game.reviews_total) }}</div>
        <div class="stat-h">好评 {{ compact(game.positive) }} · 差评 {{ compact(game.negative) }}</div>
      </div>
      <div class="card stat">
        <div class="stat-k">销量区间中值</div>
        <div class="stat-v num">{{ compact(game.owners_mid) }}</div>
        <div class="stat-h">{{ compact(game.owners_min) }} – {{ compact(game.owners_max) }}</div>
      </div>
      <div class="card stat">
        <div class="stat-k">当前在线</div>
        <div class="stat-v num">{{ compact(game.ccu) }}</div>
        <div class="stat-h">2026-12-20 快照</div>
      </div>
      <div class="card stat">
        <div class="stat-k">平均游玩时长</div>
        <div class="stat-v num">{{ hours(game.average_forever) }}</div>
        <div class="stat-h">中位 {{ hours(game.median_forever) }}</div>
      </div>
    </div>

    <!-- 相似推荐 -->
    <div class="section-head" v-if="game">
      <h2>相似游戏 Top 10</h2>
      <span class="faint">标签 TF-IDF 余弦相似 · 排除自身 · score 为相似度</span>
    </div>
    <div v-if="simError" class="card empty-card">
      <div class="empty-title">相似推荐暂不可用</div>
      <div class="faint">{{ simError }}</div>
    </div>
    <div v-else class="sim-grid">
      <router-link
        v-for="(s, i) in similar"
        :key="s.appid"
        :to="`/games/${s.appid}`"
        class="card sim-card"
      >
        <div class="sim-rank mono">{{ String(i + 1).padStart(2, '0') }}</div>
        <div class="sim-body">
          <div class="sim-name">{{ s.name }}</div>
          <div class="sim-meta">
            <span class="mono">{{ usd(s.price) }}</span>
            <span class="faint">·</span>
            <span class="mono">{{ s.release_year || '—' }}</span>
            <span class="faint">·</span>
            <span class="mono gain">{{ pct(s.positive_rate) }}</span>
          </div>
          <div class="tag-row">
            <span v-for="t in s.common_tags" :key="t" class="tag-chip cyan">{{ t }}</span>
          </div>
          <div class="sim-reason">{{ s.reason }}</div>
        </div>
        <div class="sim-score">
          <div class="num score-num">{{ Number(s.score).toFixed(3) }}</div>
          <div class="faint score-cap">相似度</div>
        </div>
      </router-link>
    </div>

    <div v-if="game" class="quick-row">
      <router-link :to="`/preference`"><el-button plain size="small">去偏好推荐 →</el-button></router-link>
      <router-link :to="`/reviews?appid=${game.appid}`"><el-button plain size="small" v-if="hasReview">看这款游戏的评论口碑 →</el-button></router-link>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { compact, hours, pct, usd } from '../utils/format'

const route = useRoute()
const appid = ref(route.params.appid)

const loading = ref(true)
const error = ref('')
const game = ref(null)
const similar = ref([])
const simError = ref('')
const hasReview = ref(false)

async function load(aid) {
  loading.value = true
  error.value = ''
  game.value = null
  similar.value = []
  simError.value = ''

  const [g, s] = await Promise.all([api.gameDetail(aid), api.similar(aid, 10)])
  loading.value = false

  if (!g.ok) {
    error.value = g.code === 404 ? `游戏 ${aid} 不存在（404）` : g.message
    return
  }
  game.value = g.data

  if (s.ok) {
    similar.value = s.data.items
  } else {
    simError.value = s.message
  }

  // 是否在 30 款有评论的游戏里（决定是否显示"看评论口碑"入口）
  const rg = await api.reviewGames()
  if (rg.ok) hasReview.value = rg.data.some((x) => String(x.appid) === String(aid))
}

onMounted(() => load(appid.value))
watch(
  () => route.params.appid,
  (v) => {
    if (v && v !== appid.value) {
      appid.value = v
      load(v)
    }
  }
)
</script>

<style scoped>
.crumb { display: flex; align-items: center; gap: 8px; font-size: 12px; margin-bottom: 12px; }
.alert { margin-bottom: 14px; }

.head {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  padding: 20px 22px;
}
.head-main { min-width: 0; }
.head-meta { color: var(--ink-dim); font-size: 12px; display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 10px; }
.head-side { display: flex; gap: 24px; flex: none; }
.score-block, .price-block { text-align: right; }
.score-value { font-size: 34px; font-weight: 700; color: var(--cyan); line-height: 1.1; }
.price-value { font-size: 28px; font-weight: 600; color: var(--ink); line-height: 1.1; }
.score-label { font-size: 11px; color: var(--ink-faint); margin-top: 4px; }

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 12px 0 24px;
}
.stat { padding: 12px 14px; }
.stat-k { font-size: 12px; color: var(--ink-dim); }
.stat-v { font-size: 21px; font-weight: 600; line-height: 1.5; }
.stat-h { font-size: 11px; color: var(--ink-faint); }

.section-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
}
.section-head h2 { font-size: 16px; margin: 0; font-weight: 600; }
.section-head .faint { font-size: 12px; }

.sim-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.sim-card {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  color: var(--ink);
  text-decoration: none;
  transition: border-color 0.15s, background 0.15s;
}
.sim-card:hover { border-color: rgba(91, 200, 245, 0.5); background: rgba(19, 34, 47, 0.9); text-decoration: none; }
.sim-rank { color: var(--ink-faint); font-size: 11px; padding-top: 2px; }
.sim-body { flex: 1; min-width: 0; }
.sim-name { font-weight: 600; font-size: 14px; }
.sim-meta { display: flex; gap: 6px; font-size: 11px; margin: 2px 0 6px; }
.sim-reason { font-size: 12px; color: var(--ink-dim); margin-top: 6px; }
.sim-score { text-align: right; flex: none; }
.score-num { color: var(--amber); font-size: 16px; font-weight: 600; }
.score-cap { font-size: 10px; }

.quick-row { display: flex; gap: 8px; margin-top: 18px; flex-wrap: wrap; }

.empty-card { padding: 22px; }
.empty-title { font-weight: 600; margin-bottom: 4px; }

@media (max-width: 860px) {
  .head { flex-direction: column; }
  .head-side { width: 100%; justify-content: flex-start; }
  .stat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .sim-grid { grid-template-columns: 1fr; }
}
</style>
