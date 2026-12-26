import { createRouter, createWebHistory } from 'vue-router'
import OverviewView from '../views/OverviewView.vue'

const routes = [
  { path: '/', name: 'overview', component: OverviewView, meta: { title: '市场总览' } },
  {
    path: '/games',
    name: 'games',
    component: () => import('../views/GamesView.vue'),
    meta: { title: '游戏库' },
  },
  {
    path: '/games/:appid',
    name: 'game-detail',
    component: () => import('../views/GameDetailView.vue'),
    meta: { title: '游戏详情' },
  },
  {
    path: '/preference',
    name: 'preference',
    component: () => import('../views/PreferenceView.vue'),
    meta: { title: '偏好推荐' },
  },
  {
    path: '/reviews',
    name: 'reviews',
    component: () => import('../views/ReviewsView.vue'),
    meta: { title: '口碑与预测' },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  // U17：后退时回到上次滚动位置，其余跳转回顶部
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    return { top: 0 }
  },
})

router.afterEach((to) => {
  document.title = `${to.meta.title || '看板'} · Steam 游戏市场观测台`
})

export default router
