// 特征重要性图的中文名映射（BUG-16）：
// 命中直接用中文；未命中回退原始字段名（页面不丢信息）。
// tooltip 统一显示「中文（原字段名）」。
export const FEATURE_ZH = {
  average_forever: '平均游玩时长',
  median_forever: '中位游玩时长',
  ccu_log: '在线人数(log)',
  ccu: '当前在线',
  name_length: '游戏名长度',
  name_words: '游戏名词数',
  release_year: '发行年份',
  price: '价格',
  initial_price: '原价',
  discount: '折扣',
  owners_mid_log: '拥有量(log)',
  owners_mid: '拥有量中值',
  achievements: '成就数',
  languages_count: '语言数',
  required_age: '年龄分级',
  categories_count: '类别数',
  platforms_count: '平台数',
  dlc_count: 'DLC 数量',
  uses_ai: 'AI 披露',
  is_free: '是否免费',
  developer_prior_positive_rate: '开发商历史好评率',
  developer_history_count: '开发商作品数',
  genre_Indie: '品类：独立',
  tag_Open_World: '标签：开放世界',
}

export function featureZh(feature) {
  if (!feature) return ''
  if (FEATURE_ZH[feature]) return FEATURE_ZH[feature]
  if (feature.startsWith('genre_')) return `品类：${feature.slice(6).replace(/_/g, ' ')}`
  if (feature.startsWith('tag_')) return `标签：${feature.slice(4).replace(/_/g, ' ')}`
  return feature
}

// 0.8 口径显示名映射（2026-12-25 拍板）：接口 label 仍返回「高口碑 / 一般」，前端只改显示名，不改模型/字段
// P1-3：称号用简称「特别好评档」；完整定义 TIER_DEF 只在定义处出现一次（口碑页 block-desc）
export const TIER_NAME = '特别好评档'
export const TIER_DEF = '特别好评档（好评率 ≥ 80%）'
export const TIER_BASE_RATE = '基准率 72.3%（3,614/5,000 达标）'

export function tierLabel(label) {
  if (label === '高口碑') return TIER_NAME
  if (label === '一般') return '未达特别好评档'
  return label
}
