<script setup lang="ts">
/**
 * 阶段占位页。用于尚未实现的业务页面，明确写出“计划在哪个阶段做、依赖什么前置”，
 * 避免出现“点进去是白屏，不知道是没做还是坏了”。
 */
defineProps<{
  title: string
  stage: number
  desc?: string
  items?: string[]
}>()
</script>

<template>
  <div class="page">
    <h2 class="page-title">{{ title }}</h2>
    <p class="page-desc">{{ desc }}</p>

    <el-card shadow="never" style="max-width: 860px">
      <el-result icon="info" :title="`计划在阶段${stage}实现`" :sub-title="desc" />

      <ul v-if="items?.length" class="todo-list">
        <li v-for="item in items" :key="item">{{ item }}</li>
      </ul>
    </el-card>
  </div>
</template>

<style scoped>
.todo-list {
  margin: 0 0 18px;
  padding-left: 22px;
  color: #606266;
  font-size: 14px;
  line-height: 2;
}

.todo-list li::marker {
  color: #c0c4cc;
}
</style>
