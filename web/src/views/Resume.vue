<script setup lang="ts">
import StagePlaceholder from '@/components/StagePlaceholder.vue'
</script>

<template>
  <StagePlaceholder
    title="简历解析"
    :stage="2"
    desc="上传 PDF/DOCX → 三级解析管道 → 6 类结构化字段，字段可点击高亮原文"
    :items="[
      'PDF 文本层提取 → 双栏版面恢复 → RapidOCR 兜底（FR-01）',
      'DOCX 段落与表格解析',
      '10 条清洗规则 + PII 出网前脱敏',
      '字段级 source_span，前端点选高亮（FR-02）',
      '字段级 F1 ≥ 0.85 的评测脚本'
    ]"
  />
</template>
