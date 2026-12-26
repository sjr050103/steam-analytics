<template>
  <div class="shell">
    <header class="topbar">
      <router-link to="/" class="brand">
        <svg class="brand-mark" viewBox="0 0 44 44" aria-hidden="true">
          <circle cx="22" cy="22" r="15" fill="none" stroke="currentColor" stroke-opacity=".45" stroke-width="1.5" />
          <circle cx="22" cy="22" r="8" fill="none" stroke="currentColor" stroke-opacity=".8" stroke-width="1.5" />
          <circle cx="22" cy="22" r="3.2" fill="#f2b95c" />
          <line x1="22" y1="22" x2="34" y2="10" stroke="#f2b95c" stroke-width="2" stroke-linecap="round" />
        </svg>
        <span class="brand-text">
          <span class="brand-name">Steam 游戏市场观测台</span>
          <span class="brand-sub">5,000 款游戏 · 100 款口碑样本（50,000 条评论）· 2026-12-20 快照</span>
        </span>
      </router-link>

      <nav class="nav" aria-label="主导航">
        <router-link
          v-for="item in navs"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ active: isActive(item) }"
        >
          <span class="nav-idx mono">{{ item.idx }}</span>
          <span>{{ item.label }}</span>
        </router-link>
      </nav>

      <!-- 页面缩放条（类 Word 缩放）：70%–150%，本地记忆 -->
      <div class="zoom-ctl" title="页面缩放（刷新后记住当前比例）">
        <button class="zoom-btn" type="button" aria-label="缩小" @click="stepZoom(-10)">−</button>
        <input
          class="zoom-range"
          type="range"
          min="70"
          max="150"
          step="5"
          :value="zoom"
          aria-label="页面缩放"
          @input="onRangeInput"
        />
        <button class="zoom-btn" type="button" aria-label="放大" @click="stepZoom(10)">+</button>
        <span class="zoom-label">缩放</span>
        <span class="zoom-val mono">{{ zoom }}%</span>
        <button class="zoom-btn zoom-reset" type="button" @click="resetZoom">重置</button>
      </div>
    </header>

    <main class="main">
      <router-view v-slot="{ Component }">
        <!-- BUG-18：缓存页面实例，浏览器后退时保留筛选条件与推荐结果 -->
        <keep-alive>
          <component :is="Component" />
        </keep-alive>
      </router-view>
    </main>

    <footer class="foot">
      <span>Steam 游戏市场观测台</span>
      <span>数据：FronkonGames 官方快照 + everyinfra 评论抽样 · 总体好评率一律为全量口径</span>
    </footer>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const navs = [
  { to: '/', label: '市场总览', idx: '01' },
  { to: '/games', label: '游戏库', idx: '02' },
  { to: '/preference', label: '偏好推荐', idx: '03' },
  { to: '/reviews', label: '口碑与预测', idx: '04' },
]

function isActive(item) {
  if (item.to === '/') return route.path === '/'
  return route.path === item.to || route.path.startsWith(item.to + '/')
}

// —— 页面缩放（70%–150%，step 5，localStorage 记忆）——
const ZOOM_KEY = 'steam-analytics.zoom'
const zoom = ref(100)

function applyZoom() {
  const v = Math.min(150, Math.max(70, Number(zoom.value) || 100))
  zoom.value = v
  document.documentElement.style.zoom = `${v}%`
  try {
    localStorage.setItem(ZOOM_KEY, String(v))
  } catch (e) {
    /* 隐私模式下忽略 */
  }
  // 通知 ECharts 重新计算容器尺寸
  window.dispatchEvent(new Event('resize'))
}

function stepZoom(delta) {
  zoom.value = Math.min(150, Math.max(70, zoom.value + delta))
  applyZoom()
}

function onRangeInput(e) {
  const v = Number(e.target.value)
  if (!Number.isFinite(v)) return
  zoom.value = Math.min(150, Math.max(70, v))
  applyZoom()
}

function resetZoom() {
  zoom.value = 100
  applyZoom()
}

onMounted(() => {
  let saved = null
  try {
    saved = Number(localStorage.getItem(ZOOM_KEY))
  } catch (e) {
    saved = null
  }
  if (saved >= 70 && saved <= 150) {
    zoom.value = saved
    applyZoom()
  }
})
</script>

<style scoped>
.shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 28px;
  background: rgba(10, 18, 27, 0.86);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line);
  flex-wrap: wrap;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  color: var(--ink);
  text-decoration: none;
}
.brand:hover { text-decoration: none; }
.brand-mark { width: 28px; height: 28px; color: var(--cyan); flex: none; }
.brand-text { display: flex; flex-direction: column; line-height: 1.25; }
.brand-name { font-size: 16px; font-weight: 600; letter-spacing: 0.02em; }
.brand-sub { font-size: 13px; color: var(--ink-dim); letter-spacing: 0.02em; }

.nav { display: flex; align-items: center; gap: 2px; flex-wrap: wrap; }
.nav-link {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 6px;
  color: var(--ink-dim);
  font-size: 14px;
  text-decoration: none;
  border: 1px solid transparent;
  transition: color 0.15s, background 0.15s, border-color 0.15s;
}
.nav-link:hover { color: var(--ink); background: rgba(91, 200, 245, 0.06); text-decoration: none; }
.nav-link.active {
  color: var(--cyan);
  background: rgba(91, 200, 245, 0.08);
  border-color: rgba(91, 200, 245, 0.28);
}
.nav-idx { font-size: 12px; opacity: 0.7; }

.zoom-ctl { display: inline-flex; align-items: center; gap: 4px; margin-left: auto; padding-left: 12px; border-left: 1px solid var(--line); }
.zoom-btn {
  width: 24px;
  height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  border-radius: 5px;
  background: transparent;
  color: var(--ink-dim);
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  padding: 0;
  opacity: 0.85;
}
.zoom-btn:hover { color: var(--ink); background: rgba(154, 184, 208, 0.1); opacity: 1; }
.zoom-reset { width: auto; padding: 0 6px; font-size: 12px; }
.zoom-range { width: 84px; accent-color: var(--cyan); cursor: pointer; opacity: 0.8; }
.zoom-label { font-size: 12px; color: var(--ink-dim); }
.zoom-val { font-size: 12px; color: var(--ink-dim); width: 40px; text-align: right; }

.main { flex: 1; }

.foot {
  display: flex;
  justify-content: space-between;
  gap: 8px 20px;
  flex-wrap: wrap;
  padding: 14px 28px 22px;
  border-top: 1px solid var(--line);
  color: var(--ink-dim);
  font-size: 13px;
}

@media (max-width: 760px) {
  .topbar { padding: 8px 14px; }
  .brand-sub { display: none; }
  .foot { padding: 12px 14px 18px; }
}
</style>
