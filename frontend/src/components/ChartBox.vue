<template>
  <div ref="el" class="chart-box" :style="{ height: height || '280px' }"></div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '280px' },
})

const el = ref(null)
let chart = null
let ro = null

function render() {
  if (!el.value) return
  if (!chart) chart = echarts.init(el.value, null, { renderer: 'canvas' })
  chart.setOption(props.option, true)
  // 供 e2e 断言图表 option（如右轴 min / 轴标签）
  el.value.__echarts = chart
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
.chart-box { width: 100%; }
</style>
