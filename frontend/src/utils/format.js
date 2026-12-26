// 数字与文本格式化工具（比率 0–1、金额美元、时长分钟）

export function pct(v, digits = 1) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  return `${(Number(v) * 100).toFixed(digits)}%`
}

export function usd(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  if (n === 0) return '免费'
  return `$${n.toFixed(digits)}`
}

export function usdRaw(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  return `$${Number(v).toFixed(2)}`
}

export function num(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  return Number(v).toLocaleString('zh-CN')
}

export function compact(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  const n = Number(v)
  if (n >= 1e8) return `${(n / 1e8).toFixed(2).replace(/\.?0+$/, '')} 亿`
  if (n >= 1e4) return `${(n / 1e4).toFixed(1).replace(/\.0$/, '')} 万`
  return n.toLocaleString('zh-CN')
}

/** 分钟 → 小时文本 */
export function hours(minutes) {
  if (minutes === null || minutes === undefined) return '—'
  const h = Number(minutes) / 60
  if (h >= 100) return `${h.toFixed(0)} 小时`
  return `${h.toFixed(1)} 小时`
}

/** 0–1 → 0–100 的纯数字（用于进度条等） */
export function pctNum(v) {
  if (v === null || v === undefined) return 0
  return Math.round(Number(v) * 1000) / 10
}

export function dateText(ts) {
  if (!ts) return '—'
  const d = new Date(Number(ts) * 1000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
