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
          <span class="brand-name">Steam 市场观测台</span>
          <span class="brand-sub mono">5,000 款游戏 · 100 款口碑样本（50,000 条评论）· 2026-12-20 快照</span>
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
    </header>

    <main class="main">
      <router-view v-slot="{ Component }">
        <component :is="Component" />
      </router-view>
    </main>

    <footer class="foot">
      <span class="mono">Steam 游戏市场分析与智能推荐系统</span>
      <span>数据：FronkonGames 官方快照 + everyinfra 评论抽样 · 总体好评率一律为全量口径</span>
    </footer>
  </div>
</template>

<script setup>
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
.brand-sub { font-size: 11px; color: var(--ink-faint); letter-spacing: 0.04em; }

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
.nav-idx { font-size: 11px; opacity: 0.7; }

.main { flex: 1; }

.foot {
  display: flex;
  justify-content: space-between;
  gap: 8px 20px;
  flex-wrap: wrap;
  padding: 14px 28px 22px;
  border-top: 1px solid var(--line);
  color: var(--ink-faint);
  font-size: 12px;
}

@media (max-width: 760px) {
  .topbar { padding: 8px 14px; }
  .brand-sub { display: none; }
  .foot { padding: 12px 14px 18px; }
}
</style>
