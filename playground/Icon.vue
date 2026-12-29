<script setup lang="ts">
import { icons } from './marks'
defineProps<{name:keyof typeof icons}>()
</script>
<template>
  <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="icons[name]"/>
  </svg>
</template>
