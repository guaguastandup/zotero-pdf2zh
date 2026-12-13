<script setup lang="ts">
import DefaultTheme from 'vitepress/theme'
import { useData, inBrowser } from 'vitepress'
import { watchEffect } from 'vue'

const { page } = useData()

watchEffect(() => {
  const language = page.value.relativePath.split('/')[0]
  if (!inBrowser || (language !== 'zh' && language !== 'en')) return
  try {
    localStorage.setItem('pdf2zh-docs-language', language)
  } catch { /* Direct language links still work when storage is disabled. */ }
})
</script>

<template>
  <DefaultTheme.Layout />
</template>
