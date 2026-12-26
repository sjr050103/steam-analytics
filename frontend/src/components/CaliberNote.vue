<template>
  <details class="caliber" @toggle="onToggle">
    <summary>口径说明</summary>
    <div v-if="open" class="caliber-body"><slot /></div>
  </details>
</template>

<script setup>
import { ref } from 'vue'

// 折叠的「口径说明」：内容只在展开时渲染，收起时不占正文，也不把技术术语留在页面文本里。
const open = ref(false)
function onToggle(e) {
  open.value = e.target.open
}
</script>

<style scoped>
.caliber { margin-top: 6px; font-size: 13px; color: var(--ink-dim); }
.caliber > summary { cursor: pointer; color: var(--ink-dim); user-select: none; }
.caliber > summary:hover { color: var(--cyan); }
.caliber-body { margin-top: 6px; padding: 8px 10px; border: 1px dashed var(--line); border-radius: 6px; line-height: 1.7; }
.caliber-body :deep(p) { margin: 0 0 4px; }
.caliber-body :deep(p:last-child) { margin-bottom: 0; }
</style>
