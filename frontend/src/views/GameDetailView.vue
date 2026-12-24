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
          <span v-if="game.metacritic" class="tag-chip cyan" title="Metacritic 媒体评分">媒体分 {{ game.metacritic }}</span>
          <span v-if="game.uses_ai === 1" class="tag-chip amber" title="开发商在 Steam 商店页披露使用 AI">AI 使用披露</span>
        </div>
        <div class="tag-row">
          <span v-for="t in game.tags" :key="t" class="tag-chip">{{ t }}</span>
        </div>
        <div v-if="game.categories_list && game.categories_list.length" class="cat-row">
          <span class="faint">类别：</span>
          <span v-for="c in game.categories_list" :key="c" class="tag-chip">{{ c }}</span>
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
        <div class="stat-k">玩家拥有量中值</div>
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

    <!-- 扩展示意：v2/v3 字段 -->
    <div v-if="game" class="card extra card-extra">
      <div class="extra-item"><span class="extra-k">DLC 数量</span><b class="num">{{ game.dlc_count ?? 0 }}</b></div>
      <div class="extra-item"><span class="extra-k">成就</span><b class="num">{{ game.achievements ?? '—' }}</b></div>
      <div class="extra-item"><span class="extra-k">语言数</span><b class="num">{{ game.languages_count ?? '—' }}</b></div>
      <div class="extra-item"><span class="extra-k">年龄分级</span><b class="num">{{ game.required_age ?? '—' }}</b></div>
      <div class="extra-item">
        <span class="extra-k">平台</span>
        <span class="platforms">
          <span v-if="game.windows" class="tag-chip cyan">Windows</span>
          <span v-if="game.mac" class="tag-chip cyan">macOS</span>
          <span v-if="game.linux" class="tag-chip cyan">Linux</span>
        </span>
      </div>
      <div class="extra-item" v-if="game.website">
        <span class="extra-k">官网</span>
        <a :href="game.website" target="_blank" rel="noopener" class="ext-link">访问官网 ↗</a>
      </div>
    </div>

    <div v-if="game && game.about_the_game" class="card about card-extra">
      <div class="about-title">游戏简介 <span class="faint">about_the_game · 商店页英文原文</span></div>
      <div class="about-text" :class="{ open: aboutOpen }">{{ game.about_the_game }}</div>
      <div v-if="game.about_the_game.length > 260" class="about-toggle">
        <el-button size="small" text @click="aboutOpen = !aboutOpen">{{ aboutOpen ? '收起' : '展开全部' }}</el-button>
      </div>
    </div>

    <div v-if="game && game.uses_ai === 1 && game.ai_disclosure" class="card ai-disclosure card-extra">
      <div class="about-title">AI 使用披露 <span class="faint">来自 Steam 商店页 uses_ai=1</span></div>
      <div class="ai-text">{{ game.ai_disclosure }}</div>
    </div>

    <!-- 相似推荐 -->
    <div class="section-head" v-if="game">
      <h2>相似游戏 Top 10</h2>
      <span class="faint">标签 TF-IDF 余弦相似 · 排除自身 · score 为相似度</span>
      <label class="diversify-switch">
        <span class="faint">更多样</span>
        <el-switch v-model="diversify" size="small" @change="loadSimilar" />
      </label>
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
          <div class="tag-row" v-if="(s.shared_tags || s.common_tags || []).length">
            <span v-for="t in s.shared_tags || s.common_tags" :key="t" class="tag-chip cyan">{{ t }}</span>
          </div>
          <div class="sim-reason">{{ s.reason }}</div>
        </div>
        <div class="sim-score">
          <div class="num score-num">{{ Number(s.score).toFixed(3) }}</div>
          <div class="faint score-cap">{{ diversify ? '相似度（已重排）' : '相似度' }}</div>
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
const diversify = ref(false)
const aboutOpen = ref(false)

async function loadSimilar() {
  const s = await api.similar(appid.value, 10, diversify.value)
  if (s.ok) {
    similar.value = s.data.items
    simError.value = ''
  } else {
    simError.value = s.message
  }
}

async function load(aid) {
  loading.value = true
  error.value = ''
  game.value = null
  similar.value = []
  simError.value = ''
  aboutOpen.value = false

  const [g, s] = await Promise.all([api.gameDetail(aid), api.similar(aid, 10, diversify.value)])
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

  // 是否在 100 款有评论样本的游戏里（决定是否显示"看评论口碑"入口）
  const rg = await api.reviewGames(100)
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
.crumb { display: flex; align-items: center; gap: 8px; font-size: 13px; margin-bottom: 12px; }
.alert { margin-bottom: 14px; }

.head {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  padding: 20px 22px;
}
.head-main { min-width: 0; }
.head-meta { color: var(--ink-dim); font-size: 13px; display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 10px; align-items: center; }
.head-side { display: flex; gap: 24px; flex: none; }
.score-block, .price-block { text-align: right; }
.score-value { font-size: 36px; font-weight: 700; color: var(--cyan); line-height: 1.1; }
.price-value { font-size: 30px; font-weight: 600; color: var(--ink); line-height: 1.1; }
.score-label { font-size: 12px; color: var(--ink-faint); margin-top: 4px; }
.cat-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; align-items: center; font-size: 12px; }

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 12px 0 10px;
}
.stat { padding: 12px 14px; }
.stat-k { font-size: 13px; color: var(--ink-dim); }
.stat-v { font-size: 23px; font-weight: 600; line-height: 1.5; }
.stat-h { font-size: 12px; color: var(--ink-faint); }

.card-extra { padding: 12px 16px; margin-bottom: 10px; }
.extra { display: flex; flex-wrap: wrap; gap: 8px 24px; align-items: center; }
.extra-item { display: inline-flex; align-items: baseline; gap: 8px; font-size: 13px; }
.extra-k { color: var(--ink-dim); }
.extra-item b { color: var(--ink); font-weight: 600; font-size: 15px; }
.platforms { display: inline-flex; gap: 4px; }
.ext-link { font-size: 13px; }

.about-title { font-size: 14px; font-weight: 600; margin-bottom: 6px; }
.about-title .faint { font-weight: 400; font-size: 12px; }
.about-text { font-size: 13px; color: var(--ink-dim); line-height: 1.7; white-space: pre-line; max-height: 78px; overflow: hidden; position: relative; }
.about-text.open { max-height: none; }
.about-toggle { margin-top: 4px; }
.about-toggle .el-button { padding: 0; height: auto; }

.ai-disclosure { border-color: rgba(242, 185, 92, 0.35); }
.ai-text { font-size: 13px; color: var(--ink-dim); line-height: 1.7; }

.section-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin: 18px 0 10px;
  gap: 10px;
}
.section-head h2 { font-size: 17px; margin: 0; font-weight: 600; }
.section-head .faint { font-size: 13px; }
.diversify-switch { display: inline-flex; align-items: center; gap: 6px; margin-left: auto; }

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
.sim-rank { color: var(--ink-faint); font-size: 12px; padding-top: 2px; }
.sim-body { flex: 1; min-width: 0; }
.sim-name { font-weight: 600; font-size: 15px; }
.sim-meta { display: flex; gap: 6px; font-size: 12px; margin: 2px 0 6px; }
.sim-reason { font-size: 13px; color: var(--ink-dim); margin-top: 6px; }
.sim-score { text-align: right; flex: none; }
.score-num { color: var(--amber); font-size: 17px; font-weight: 600; }
.score-cap { font-size: 11px; }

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
