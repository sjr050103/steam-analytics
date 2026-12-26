<template>
  <div class="page detail">
    <div class="crumb">
      <router-link to="/games">← 游戏库</router-link>
      <span class="faint">/</span>
      <span class="faint">{{ game?.name || '游戏详情' }}</span>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" class="alert" />

    <!-- U11：加载占位（不依赖 game，避免首屏 / 切换游戏时整页白屏） -->
    <div v-if="loading && !game" class="card detail-skeleton" aria-label="游戏详情加载中">
      <div class="sk sk-title"></div>
      <div class="sk sk-line" style="width: 42%"></div>
      <div class="sk sk-line" style="width: 68%"></div>
      <div class="sk sk-line" style="width: 55%"></div>
      <div class="faint sk-text">正在加载游戏详情…</div>
    </div>

    <div v-if="game" class="head card" v-loading="loading">
      <div class="head-main">
        <h1 class="page-title">{{ game.name }}</h1>
        <div class="head-meta">
          <template v-for="(p, i) in metaParts" :key="i">
            <span v-if="i > 0" class="faint">·</span>
            <span v-if="p.chip" class="tag-chip" :class="p.chip" :title="p.title">{{ p.text }}</span>
            <span v-else :class="{ mono: p.mono }"><GenreList v-if="p.raw" :raw="p.raw" /><template v-else>{{ p.text }}</template></span>
          </template>
        </div>
        <div class="tag-row">
          <span v-for="t in game.tags" :key="t" class="tag-chip">{{ t }}<span v-if="tagZh(t)" class="zh">{{ ' ' + tagZh(t) }}</span></span>
        </div>
        <div v-if="game.categories_list && game.categories_list.length" class="cat-row">
          <span class="faint">类别：</span>
          <span v-for="c in game.categories_list" :key="c" class="tag-chip">
            <template v-if="c.startsWith('#category_')">{{ categoryZh(c) || c.replace('#category_', '').replace(/_/g, ' ') }}</template>
            <template v-else>{{ c }}<span v-if="categoryZh(c)" class="zh">{{ ' ' + categoryZh(c) }}</span></template>
          </span>
        </div>
      </div>
      <div class="head-side">
        <div class="score-block">
          <div class="score-value num">{{ pct(game.positive_rate) }}</div>
          <div class="score-label">全量好评率</div>
        </div>
        <div class="price-block">
          <div class="price-value" :class="{ num: game.price !== 0 }">{{ usd(game.price) }}</div>
          <div class="score-label">
            <template v-if="game.price === 0">价格</template>
            <template v-else-if="game.discount > 0">原价 ${{ game.initial_price }} · 折扣 {{ game.discount }}%</template>
            <template v-else>当前售价</template>
          </div>
        </div>
      </div>
    </div>

    <!-- v3.7 插图：轮播式滚动展示（封面 + 最多 3 张截图；5 秒自动切换，可手动） -->
    <div
      v-if="game && mediaSlides.length"
      class="card media-card carousel"
      :data-index="slideIndex"
      @mouseenter="carouselHover = true"
      @mouseleave="carouselHover = false"
      @focusin="carouselHover = true"
      @focusout="carouselHover = false"
    >
      <div class="carousel-viewport">
        <div class="carousel-track" :style="{ transform: `translateX(-${slideIndex * 100}%)` }">
          <div v-for="(s, i) in mediaSlides" :key="s.key" class="carousel-slide">
            <img
              v-if="s.src && !slideBroken[i]"
              :src="s.src"
              :alt="s.alt"
              decoding="async"
              referrerpolicy="no-referrer"
              @error="slideBroken[i] = true"
            />
            <div v-else class="media-banner--placeholder" :aria-label="s.alt">{{ (game.name || '?').slice(0, 1) }}</div>
            <span class="carousel-tag">{{ s.tag }}</span>
          </div>
        </div>

        <template v-if="mediaSlides.length > 1">
          <button type="button" class="carousel-arrow prev" aria-label="上一张" @click="prevSlide">‹</button>
          <button type="button" class="carousel-arrow next" aria-label="下一张" @click="nextSlide">›</button>
          <div class="carousel-count mono">{{ slideIndex + 1 }} / {{ mediaSlides.length }}</div>
          <div class="carousel-dots">
            <button
              v-for="(s, i) in mediaSlides"
              :key="'dot-' + s.key"
              type="button"
              class="carousel-dot"
              :class="{ active: i === slideIndex }"
              :aria-label="`第 ${i + 1} 张`"
              :aria-current="i === slideIndex ? 'true' : 'false'"
              @click="goSlide(i)"
            ></button>
          </div>
        </template>
      </div>
    </div>

    <div v-if="game" class="stat-grid">
      <div class="card stat">
        <div class="stat-k">评论总数</div>
        <div class="stat-v"><NumText :text="compact(game.reviews_total)" /></div>
        <div class="stat-h">好评 {{ compact(game.positive) }} · 差评 {{ compact(game.negative) }}</div>
      </div>
      <div class="card stat">
        <div class="stat-k">玩家拥有量中值</div>
        <div class="stat-v"><NumText :text="compact(game.owners_mid)" /></div>
        <div class="stat-h">{{ compact(game.owners_min) }}–{{ compact(game.owners_max) }}</div>
      </div>
      <div class="card stat">
        <div class="stat-k">当前在线</div>
        <div class="stat-v"><NumText :text="compact(game.ccu)" /></div>
        <div class="stat-h">2026-12-20 快照</div>
      </div>
      <div class="card stat">
        <div class="stat-k">平均游玩时长</div>
        <div class="stat-v"><NumText :text="hours(game.average_forever)" /></div>
        <div class="stat-h">中位 {{ hours(game.median_forever) }}</div>
      </div>
    </div>

    <!-- 口碑预测（BUG-12）：调 /api/predict，展示综合/发售前两档「档位概率」 -->
    <div v-if="game && prediction" class="card pred-summary">
      <div class="pred-head">
        <span class="pred-title">口碑预测 · 特别好评档</span>
        <span class="faint">目标：好评率 ≥ 80% 记为正类；档位概率 ≥ 50% 判为特别好评档；基准率 72.3%（3,614/5,000）</span>
      </div>
      <div class="pred-row">
        <div class="pred-item">
          <span class="pred-k">综合预测 · 档位概率</span>
          <b class="pred-v num">{{ pct(prediction.probability) }}</b>
          <span class="tag-chip" :class="prediction.predicted_class === 1 ? 'cyan' : 'amber'">{{ tierLabel(prediction.label) }}</span>
        </div>
        <div class="pred-item" v-if="prediction.pre_release">
          <span class="pred-k">发售前预测 · 档位概率</span>
          <b class="pred-v num">{{ pct(prediction.pre_release.probability) }}</b>
          <span class="tag-chip" :class="prediction.pre_release.predicted_class === 1 ? 'cyan' : 'amber'">{{ tierLabel(prediction.pre_release.label) }}</span>
        </div>
        <router-link v-if="hasReview" class="pred-link" :to="`/reviews?appid=${game.appid}`">查看评论口碑 →</router-link>
        <span v-else class="pred-link pred-link--off">该游戏暂无评论样本</span>
      </div>
      <div class="pred-note faint">档位概率 ≠ 预测好评率</div>
    </div>

    <!-- 扩展示意：v2/v3 字段 -->
    <div v-if="game" class="card extra card-extra">
      <div class="extra-item"><span class="extra-k">DLC 数量</span><b class="num">{{ game.dlc_count ?? '—' }}</b></div>
      <div class="extra-item"><span class="extra-k">成就</span><b class="num">{{ game.achievements ?? '—' }}</b></div>
      <div class="extra-item"><span class="extra-k">语言数</span><b class="num">{{ game.languages_count ?? '—' }}</b></div>
      <div class="extra-item"><span class="extra-k">年龄分级</span><b :class="{ num: !!game.required_age }">{{ game.required_age ? game.required_age : '未分级' }}</b></div>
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
      <div class="about-title">游戏简介 <span class="faint">商店页原文（英文）</span></div>
      <div class="about-text" :class="{ open: aboutOpen }">{{ game.about_the_game }}</div>
      <div v-if="game.about_the_game.length > 260" class="about-toggle">
        <el-button size="small" text @click="aboutOpen = !aboutOpen">{{ aboutOpen ? '收起' : '展开全部' }}</el-button>
      </div>
    </div>

    <div v-if="game && game.uses_ai === 1 && game.ai_disclosure" class="card ai-disclosure card-extra">
      <div class="about-title">AI 使用披露 <span class="faint">来自 Steam 商店页的 AI 披露</span></div>
      <div class="ai-text">{{ game.ai_disclosure }}</div>
    </div>

    <!-- 相似推荐 -->
    <div class="section-head" v-if="game">
      <h2>相似游戏 Top 10</h2>
      <span class="faint">标签相似度（余弦）· 已排除自身 · 数值为相似度</span>
      <label class="diversify-switch">
        <span class="faint">更多样</span>
        <el-switch v-model="diversify" size="small" @change="loadSimilar" />
      </label>
    </div>
    <div v-if="simTip" class="sim-tip">{{ simTip }}</div>
    <div v-if="loading && !similar.length" class="faint sim-loading">相似推荐加载中…</div>
    <div v-if="simError" class="card empty-card">
      <div class="empty-title">相似推荐暂不可用</div>
      <div class="faint">{{ simError }}</div>
    </div>
    <div v-else class="sim-grid" v-loading="simLoading">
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
            <span :class="s.price === 0 ? 'gain' : 'mono'">{{ usd(s.price) }}</span>
            <span class="faint">·</span>
            <span class="mono">{{ s.release_year || '—' }}</span>
            <span class="faint">·</span>
            <span class="mono gain">{{ pct(s.positive_rate) }}</span>
          </div>
          <div class="tag-row" v-if="(s.shared_tags || s.common_tags || []).length">
            <span v-for="t in s.shared_tags || s.common_tags" :key="t" class="tag-chip cyan">{{ t }}<span v-if="tagZh(t)" class="zh">{{ ' ' + tagZh(t) }}</span></span>
          </div>
          <div class="sim-reason" v-if="!(s.shared_tags || s.common_tags || []).length">{{ s.reason }}</div>
        </div>
        <div class="sim-score">
          <div class="num score-num">{{ Number(s.score).toFixed(3) }}</div>
          <div class="faint score-cap">{{ diversify ? '相似度（已重排）' : '相似度' }}</div>
        </div>
      </router-link>
    </div>

    <div v-if="game" class="quick-row">
      <router-link :to="`/preference`"><el-button plain size="small">去偏好推荐 →</el-button></router-link>
      <router-link v-if="hasReview" :to="`/reviews?appid=${game.appid}`"><el-button plain size="small">看这款游戏的评论口碑 →</el-button></router-link>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api'
import { compact, hours, pct, usd } from '../utils/format'
import { tierLabel, tagZh, categoryZh } from '../utils/labels'
import GenreList from '../components/GenreList.vue'
import NumText from '../components/NumText.vue'

const route = useRoute()
const appid = ref(route.params.appid)

const loading = ref(true)
const error = ref('')
const game = ref(null)
const similar = ref([])
const simError = ref('')
const simLoading = ref(false)
const simTip = ref('')
let simSeq = 0
const hasReview = ref(false)
const diversify = ref(false)
const aboutOpen = ref(false)
const prediction = ref(null)
let loadSeq = 0
let reviewGamesPromise = null

// —— v3.7 插图轮播：封面 + 最多 3 张截图，5 秒自动滚动，可手动切换 ——
const slideIndex = ref(0)
const slideBroken = reactive({})
const carouselHover = ref(false)
const AUTOPLAY_MS = 5000
let autoTimer = null

// U15：头部元信息分项（开发/发行加标签、同只显一次；空字段连同分隔符不渲染，避免孤悬「· ·」）
const developerLine = computed(() => {
  const g = game.value
  if (!g) return ''
  const d = (g.developer || '').trim().replace(/,/g, '、')
  const p = (g.publisher || '').trim().replace(/,/g, '、')
  if (d && p) return d === p ? `开发 / 发行 ${d}` : `开发 ${d} · 发行 ${p}`
  if (d) return `开发 ${d}`
  if (p) return `发行 ${p}`
  return ''
})

const metaParts = computed(() => {
  const g = game.value
  if (!g) return []
  const parts = []
  if (developerLine.value) parts.push({ text: developerLine.value })
  if (g.release_year) parts.push({ text: `${g.release_year} 年` })
  if (g.genres) parts.push({ raw: g.genres })
  if (g.metacritic) parts.push({ text: `媒体分 ${g.metacritic}`, chip: 'cyan', title: 'Metacritic 媒体评分' })
  if (g.uses_ai === 1) parts.push({ text: 'AI 使用披露', chip: 'amber', title: '开发商在 Steam 商店页披露使用 AI' })
  return parts
})

const mediaSlides = computed(() => {
  const g = game.value
  if (!g) return []
  const slides = [{ key: 'banner', src: g.header_image || '', alt: g.name, tag: '封面' }]
  ;(g.screenshots || []).forEach((src, i) => {
    slides.push({ key: `shot-${i}`, src, alt: `${g.name} 截图 ${i + 1}`, tag: `截图 ${i + 1}` })
  })
  return slides
})

function nextSlide() {
  const n = mediaSlides.value.length
  if (n) slideIndex.value = (slideIndex.value + 1) % n
}
function prevSlide() {
  const n = mediaSlides.value.length
  if (n) slideIndex.value = (slideIndex.value - 1 + n) % n
}
function goSlide(i) {
  slideIndex.value = i
}
function resetSlideBroken() {
  Object.keys(slideBroken).forEach((k) => delete slideBroken[k])
}
function stopAuto() {
  if (autoTimer) {
    clearInterval(autoTimer)
    autoTimer = null
  }
}
function startAuto() {
  stopAuto()
  if (mediaSlides.value.length <= 1) return
  autoTimer = setInterval(() => {
    if (carouselHover.value || document.hidden) return
    slideIndex.value = (slideIndex.value + 1) % mediaSlides.value.length
  }, AUTOPLAY_MS)
}

// 切换游戏（slides 重新生成）时从第 1 张开始并重新计时
watch(
  () => mediaSlides.value.length,
  (n) => {
    slideIndex.value = 0
    if (n > 1) startAuto()
    else stopAuto()
  }
)
onBeforeUnmount(stopAuto)

// BUG-15：100 款评论样本游戏列表只拉一次并缓存（切换游戏不重复请求）
function getReviewGames() {
  if (!reviewGamesPromise) {
    reviewGamesPromise = api.reviewGames(100).then((r) => {
      if (!r.ok) reviewGamesPromise = null
      return r
    })
  }
  return reviewGamesPromise
}

async function loadSimilar() {
  const my = ++simSeq
  simLoading.value = true
  simTip.value = ''
  const s = await api.similar(appid.value, 10, diversify.value)
  if (my !== simSeq) return
  simLoading.value = false
  if (s.ok) {
    similar.value = s.data.items
    simError.value = ''
  } else {
    // U11：失败保留旧推荐，只给轻提示（不整块替换）
    simTip.value = `相似推荐刷新失败，已保留上次结果：${s.message}`
  }
}

async function load(aid) {
  const my = ++loadSeq
  ++simSeq
  simLoading.value = false
  simTip.value = ''
  loading.value = true
  error.value = ''
  game.value = null
  similar.value = []
  simError.value = ''
  aboutOpen.value = false
  prediction.value = null
  slideIndex.value = 0
  resetSlideBroken()
  hasReview.value = false

  const g = await api.gameDetail(aid)
  if (my !== loadSeq) return
  loading.value = false

  if (!g.ok) {
    if (g.code === 404) {
      error.value = `游戏 ${aid} 不存在（404）`
    } else if (g.code === 422) {
      error.value = '游戏编号格式不正确，请从游戏库进入'
    } else {
      error.value = g.message.replace(/^参数错误：/, '')
    }
    return
  }
  game.value = g.data

  // 相似推荐 / 预测各自异步加载：不阻塞详情首屏（predict 首次冷加载在 Windows 上可能 >10s）
  api.similar(aid, 10, diversify.value).then((s) => {
    if (my !== loadSeq) return
    if (s.ok) {
      similar.value = s.data.items
      simError.value = ''
    } else {
      simError.value = s.message
    }
  })
  api.predict(aid).then((p) => {
    if (my === loadSeq && p.ok) prediction.value = p.data
  })

  // 是否在 100 款有评论样本的游戏里（决定是否显示"看评论口碑"入口）
  const rg = await getReviewGames()
  if (my !== loadSeq) return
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

/* U11：加载骨架（不依赖 game） */
.detail-skeleton { padding: 20px 22px; margin-bottom: 12px; }
.sk { border-radius: 6px; background: linear-gradient(90deg, rgba(154,184,208,0.10) 25%, rgba(154,184,208,0.20) 37%, rgba(154,184,208,0.10) 63%); background-size: 400% 100%; animation: sk-shine 1.4s ease infinite; }
.sk-title { height: 30px; width: 46%; margin-bottom: 14px; }
.sk-line { height: 14px; margin-bottom: 10px; }
.sk-text { font-size: 13px; margin-top: 4px; }
@keyframes sk-shine { 0% { background-position: 100% 0; } 100% { background-position: 0 0; } }

.sim-tip { margin: 8px 0 10px; padding: 6px 12px; border: 1px solid rgba(242, 185, 92, 0.4); border-radius: 6px; color: var(--amber); font-size: 13px; }
.sim-loading { margin: 8px 0 10px; font-size: 13px; }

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
.score-label { font-size: 13px; color: var(--ink-faint); margin-top: 4px; }
.cat-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; align-items: center; font-size: 13px; }

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 12px 0 10px;
}
.stat { padding: 12px 14px; }
.stat-k { font-size: 13px; color: var(--ink-dim); }
.stat-v { font-size: 23px; font-weight: 600; line-height: 1.5; }
.stat-h { font-size: 13px; color: var(--ink-faint); }

.card-extra { padding: 12px 16px; margin-bottom: 10px; }

.media-card { padding: 12px 14px; margin-bottom: 10px; }

/* v3.7 插图轮播 */
.carousel-viewport {
  position: relative;
  width: 100%;
  max-width: 860px;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 8px;
  background: #12212e;
  /* 居中对齐：轮播框在卡片内水平居中 */
  margin: 0 auto;
}
.carousel-track {
  display: flex;
  height: 100%;
  transition: transform 0.45s cubic-bezier(0.22, 0.61, 0.36, 1);
  will-change: transform;
}
.carousel-slide {
  position: relative;
  flex: 0 0 100%;
  height: 100%;
  overflow: hidden;
}
.carousel-slide img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.media-banner--placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--ink-faint);
  font-family: var(--mono);
  font-size: 44px;
  border: 1px dashed var(--line-strong);
  border-radius: 8px;
  background: #12212e;
}
.carousel-tag {
  position: absolute;
  left: 12px;
  top: 10px;
  font-size: 13px;
  color: var(--ink);
  background: rgba(10, 18, 27, 0.68);
  padding: 2px 7px;
  border-radius: 4px;
  pointer-events: none;
}
.carousel-count {
  position: absolute;
  right: 12px;
  top: 10px;
  font-size: 13px;
  color: var(--ink-dim);
  background: rgba(10, 18, 27, 0.68);
  padding: 2px 7px;
  border-radius: 4px;
  pointer-events: none;
}
.carousel-arrow {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  width: 34px;
  height: 34px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  border: 1px solid rgba(154, 184, 208, 0.35);
  background: rgba(10, 18, 27, 0.72);
  color: var(--ink);
  font-size: 24px;
  line-height: 1;
  cursor: pointer;
  padding: 0;
  transition: color 0.15s, border-color 0.15s, background 0.15s;
}
.carousel-arrow:hover { color: var(--cyan); border-color: rgba(91, 200, 245, 0.6); background: rgba(10, 18, 27, 0.9); }
.carousel-arrow.prev { left: 10px; }
.carousel-arrow.next { right: 10px; }
.carousel-dots {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 10px;
  display: flex;
  justify-content: center;
  gap: 6px;
}
.carousel-dot {
  width: 8px;
  height: 8px;
  border-radius: 4px;
  border: none;
  padding: 0;
  background: rgba(255, 255, 255, 0.38);
  cursor: pointer;
  transition: width 0.2s, background 0.2s;
}
.carousel-dot.active { width: 20px; background: var(--cyan); }

.pred-summary { padding: 12px 16px; margin-bottom: 10px; }
.pred-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 12px; margin-bottom: 8px; }
.pred-title { font-size: 14px; font-weight: 600; }
.pred-head .faint { font-size: 13px; }
.pred-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 26px; }
.pred-item { display: inline-flex; align-items: baseline; gap: 8px; }
.pred-k { font-size: 13px; color: var(--ink-dim); }
.pred-v { font-size: 20px; font-weight: 700; color: var(--cyan); }
.pred-link { margin-left: auto; font-size: 13px; }
.pred-note { font-size: 13px; margin-top: 6px; }
.extra { display: flex; flex-wrap: wrap; gap: 8px 24px; align-items: center; }
.extra-item { display: inline-flex; align-items: baseline; gap: 8px; font-size: 13px; }
.extra-k { color: var(--ink-dim); }
.extra-item b { color: var(--ink); font-weight: 600; font-size: 15px; }
.platforms { display: inline-flex; gap: 4px; }
.ext-link { font-size: 13px; }

.about-title { font-size: 14px; font-weight: 600; margin-bottom: 6px; }
.about-title .faint { font-weight: 400; font-size: 13px; }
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
.sim-rank { color: var(--ink-faint); font-size: 13px; padding-top: 2px; }
.sim-body { flex: 1; min-width: 0; }
.sim-name { font-weight: 600; font-size: 15px; }
.sim-meta { display: flex; gap: 6px; font-size: 13px; margin: 2px 0 6px; }
.sim-reason { font-size: 13px; color: var(--ink-dim); margin-top: 6px; }
.sim-score { text-align: right; flex: none; }
.score-num { color: var(--amber); font-size: 17px; font-weight: 600; }
.score-cap { font-size: 13px; }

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
