<script setup lang="ts">
import StagePlaceholder from '@/components/StagePlaceholder.vue'
</script>

<template>
  <StagePlaceholder
    title="面试报告"
    :stage="4"
    desc="四维雷达图 + 逐题证据与建议 + Top3 优势与短板"
    :items="[
      '两阶段评分：要点抽取 → 分维打分（FR-09）',
      '证据强制逐字引用原文，分数可追溯',
      '权重必须出现在报告里，否则分数无法解释',
      '雷达图四轴数值取后端，前端不自算（FR-10）',
      '等渗回归分数校准 + L0~L4 阶梯实验（FR-14）'
    ]"
  />
</template>
