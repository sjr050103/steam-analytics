<template>
  <template v-for="(g, i) in items" :key="g.en + i">
    <template v-if="i > 0">{{ ' · ' }}</template>
    <span :class="enClass">{{ g.en }}</span><span v-if="g.zh" class="zh">{{ ' ' + g.zh }}</span>
  </template>
</template>

<script setup>
import { computed } from 'vue'
import { genreSegments } from '../utils/labels'

// 品类串的「英文 中文」并排展示：英文用外层颜色、中文用 .zh 浅色，两种文字有区分度
const props = defineProps({
  raw: { type: String, default: '' },
  enClass: { type: String, default: '' },
})
const items = computed(() => genreSegments(props.raw))
</script>
