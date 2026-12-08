<script setup lang="ts">
import StagePlaceholder from '@/components/StagePlaceholder.vue'
</script>

<template>
  <StagePlaceholder
    title="岗位画像"
    :stage="2"
    desc="JD 文本 → 5~8 项能力项（含权重）→ 人岗匹配分与 3 条关键差距"
    :items="[
      '岗位画像抽取，能力项 5~8 项、权重归一化（FR-03）',
      '人岗匹配：覆盖率三档 + 匹配理由（FR-04）',
      '同一输入两次调用分数波动 ≤ 5 分',
      '能力项与权重可在页面上调整'
    ]"
  />
</template>
