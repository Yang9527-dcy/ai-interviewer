<script setup lang="ts">
import StagePlaceholder from '@/components/StagePlaceholder.vue'
</script>

<template>
  <StagePlaceholder
    title="会话记录"
    :stage="3"
    desc="历史会话列表 → 详情查看 → 面试官覆核留痕"
    :items="[
      '列表：时间 / 岗位 / 总分 / 状态',
      '详情：完整对话与逐题得分（FR-12）',
      '覆核：改分留痕（改前 / 改后 / 改者 / 时间）',
      '导出 PDF 留到阶段五'
    ]"
  />
</template>
