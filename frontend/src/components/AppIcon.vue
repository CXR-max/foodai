<script setup lang="ts">
// 全站统一线性图标：<AppIcon name="calendar" :size="18" />
import { computed } from 'vue'
import { ICON_PATHS } from '@/utils/icons'

const props = withDefaults(defineProps<{
  name: string
  size?: number | string
  stroke?: number | string
  filled?: boolean
}>(), { size: 18, stroke: 1.8, filled: false })

const paths = computed(() => ICON_PATHS[props.name] || ICON_PATHS.info)
const fillMode = computed(() => props.filled || props.name.endsWith('_fill'))
</script>

<template>
  <svg
    class="app-icon" :width="size" :height="size" viewBox="0 0 24 24"
    :fill="fillMode ? 'currentColor' : 'none'"
    :stroke="fillMode ? 'none' : 'currentColor'"
    :stroke-width="stroke" stroke-linecap="round" stroke-linejoin="round"
    aria-hidden="true" focusable="false"
  >
    <path v-for="(d, i) in paths" :key="i" :d="d" />
  </svg>
</template>

<style scoped>
.app-icon { display: inline-block; vertical-align: -0.18em; flex: 0 0 auto; }
</style>
