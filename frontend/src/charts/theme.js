// ECharts 统一配色与基础配置（深色"观测台"）
export const palette = {
  cyan: '#5bc8f5',
  amber: '#f2b95c',
  red: '#f2706a',
  green: '#6fd08c',
  violet: '#a78bfa',
  dim: '#8a9dae',
  grid: 'rgba(154, 184, 208, 0.10)',
  axis: 'rgba(154, 184, 208, 0.28)',
  ink: '#e6eef5',
  panel: '#13222f',
}

export const baseTextStyle = {
  color: palette.dim,
  fontFamily: "'Noto Sans SC', 'Microsoft YaHei', sans-serif",
  fontSize: 12,
}

export const baseGrid = { left: 12, right: 16, top: 28, bottom: 8, containLabel: true }

export function axisStyle(extra = {}) {
  return {
    axisLine: { lineStyle: { color: palette.axis } },
    axisTick: { show: false },
    axisLabel: { color: palette.dim, fontSize: 12 },
    splitLine: { lineStyle: { color: palette.grid, type: 'dashed' } },
    ...extra,
  }
}

export function tooltipStyle(trigger = 'axis') {
  return {
    trigger,
    backgroundColor: '#0b1620',
    borderColor: 'rgba(154, 184, 208, 0.35)',
    borderWidth: 1,
    textStyle: { color: palette.ink, fontSize: 13 },
    axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(91, 200, 245, 0.06)' } },
  }
}
