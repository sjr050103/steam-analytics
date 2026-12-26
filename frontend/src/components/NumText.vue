<template>
  <span class="num">{{ parts.num }}</span><span v-if="parts.unit" class="unit">{{ parts.unit }}</span>
</template>

<script setup>
import { computed } from 'vue'

// 把「数字 + 中文单位」拆开：数字走等宽 .num，中文单位走 sans .unit（文本内容保持一字不变）
const props = defineProps({
  text: { type: [String, Number], default: '' },
})

const parts = computed(() => {
  const s = String(props.text ?? '')
  const i = s.search(/[\u4e00-\u9fff]/)
  if (i < 0) return { num: s, unit: '' }
  return { num: s.slice(0, i), unit: s.slice(i) }
})
</script>
