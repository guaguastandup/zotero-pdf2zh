---
layout: page
navbar: false
sidebar: false
title: Zotero PDF2zh
---

<script setup>
import { onMounted } from 'vue'
import { withBase } from 'vitepress'

onMounted(() => {
  let language
  try {
    language = localStorage.getItem('pdf2zh-docs-language')
  } catch { /* Storage can be disabled. */ }
  if (language !== 'zh' && language !== 'en') {
    language = /^zh(?:-|$)/i.test(navigator.language) ? 'zh' : 'en'
  }
  location.replace(withBase('/' + language + '/') + location.search + location.hash)
})
</script>

[English](/en/) · [简体中文](/zh/)
