<template>
  <div class="chart-shell" :style="{ height: height || '280px' }">
    <div ref="el" class="chart-box" :class="{ 'is-hidden': showState }"></div>
    <div v-if="loading" class="chart-state">加载中…</div>
    <div v-else-if="error" class="chart-state chart-state--error">
      <span>图表加载失败：{{ error }}</span>
      <button type="button" class="chart-retry" @click="$emit('retry')">重试</button>
    </div>
    <div v-else-if="empty" class="chart-state">暂无数据</div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '280px' },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  empty: { type: Boolean, default: false },
})
defineEmits(['retry'])

const el = ref(null)
let chart = null
let ro = null

const showState = computed(() => props.loading || !!props.error || props.empty)

function render() {
  if (!el.value) return
  if (!chart) chart = echarts.init(el.value, null, { renderer: 'canvas' })
  chart.setOption(props.option, true)
  // 供 e2e 断言图表 option（如右轴 min / 轴标签）；data-chart 落在根节点 chart-shell 上
  el.value.__echarts = chart
  if (el.value.parentElement) el.value.parentElement.__echarts = chart
}

onMounted(() => {
  render()
  ro = new ResizeObserver(() => {
    chart && chart.resize()
  })
  ro.observe(el.value)
})

watch(
  () => props.option,
  () => render(),
  { deep: true }
)

onBeforeUnmount(() => {
  ro && ro.disconnect()
  chart && chart.dispose()
  chart = null
})
</script>

<style scoped>
.chart-shell { position: relative; width: 100%; }
.chart-box { width: 100%; height: 100%; }
.chart-box.is-hidden { visibility: hidden; }
.chart-state {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--ink-dim);
  font-size: 13px;
  border: 1px dashed var(--line);
  border-radius: 8px;
  background: rgba(10, 18, 27, 0.35);
}
.chart-state--error { color: var(--amber); }
.chart-retry {
  border: 1px solid var(--line-strong);
  background: transparent;
  color: var(--ink);
  border-radius: 5px;
  padding: 2px 10px;
  font-size: 12px;
  cursor: pointer;
}
.chart-retry:hover { color: var(--cyan); border-color: rgba(91, 200, 245, 0.55); }
</style>
