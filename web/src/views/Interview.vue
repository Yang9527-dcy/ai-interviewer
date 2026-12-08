<script setup lang="ts">
import StagePlaceholder from '@/components/StagePlaceholder.vue'
</script>

<template>
  <StagePlaceholder
    title="面试"
    :stage="3"
    desc="分层题库 → 多轮文字问答 → 动态追问 → 状态机与刷新恢复"
    :items="[
      'L1/L2/L3 三层题库生成，重复率 ≤ 10%（FR-05）',
      '状态机：待开始 → 提问中 → 等待作答 → 评估中 → 追问决策 → 下一题 → 结束',
      '四类追问与三条禁止规则（FR-07）',
      'SSE 十类事件；刷新页面可恢复会话',
      '语音输入输出留到阶段五（FR-08）'
    ]"
  />
</template>
