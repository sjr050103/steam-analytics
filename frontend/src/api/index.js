import axios from 'axios'

// 统一返回包：{ code, message, data }；HTTP 状态码与 code 一致（404/422/500）
const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
})

/**
 * 请求拦截后统一成 resolve({ ok, data, message, code })，
 * 不因 4xx/5xx 抛异常，页面按 code 分支即可。
 */
async function request(config) {
  try {
    const res = await http.request(config)
    const body = res.data || {}
    if (body.code === 0) {
      return { ok: true, data: body.data, message: body.message || 'ok', code: 0 }
    }
    return { ok: false, data: null, message: body.message || '请求失败', code: body.code ?? -1 }
  } catch (err) {
    const body = err?.response?.data
    if (body && typeof body.code !== 'undefined') {
      return { ok: false, data: null, message: body.message || '请求失败', code: body.code }
    }
    return {
      ok: false,
      data: null,
      message: err?.message?.includes('timeout')
        ? '请求超时：后端可能未启动（http://127.0.0.1:8000）'
        : '无法连接后端：请确认 uvicorn 已在 8000 端口启动',
      code: -1,
    }
  }
}

const get = (url, params) => request({ url, method: 'get', params })
const post = (url, data) => request({ url, method: 'post', data })

export const api = {
  // 基础
  health: () => get('/health'),

  // 游戏
  games: (params) => get('/games', params),
  gameDetail: (appid) => get(`/games/${appid}`),

  // 推荐
  similar: (appid, top = 10, diversify = false) =>
    get(`/recommend/similar/${appid}`, diversify ? { top, diversify: true } : { top }),
  preference: (body) => post('/recommend/preference', body),

  // 市场分析
  overview: () => get('/analytics/overview'),
  tags: (top = 20) => get('/analytics/tags', { top }),
  price: () => get('/analytics/price'),
  year: () => get('/analytics/year'),
  genre: (top = 10) => get('/analytics/genre', { top }),
  positiveRate: () => get('/analytics/positive-rate'),
  topGames: (top = 10, by = 'reviews') => get('/analytics/top-games', { top, by }),
  // v2/v3 新增
  metacritic: () => get('/analytics/metacritic'),
  publishers: () => get('/analytics/publishers'),
  aiInsight: () => get('/analytics/ai'),

  // 评论口碑
  reviews: (appid) => get('/analytics/reviews', { appid }),
  reviewGames: (limit = 100) => get('/analytics/reviews/games', { limit }),
  reviewSamples: (appid, n = 3) => get('/analytics/reviews/samples', { appid, n }),

  // 预测
  predict: (appid) => get(`/predict/${appid}`),
}

export default api
