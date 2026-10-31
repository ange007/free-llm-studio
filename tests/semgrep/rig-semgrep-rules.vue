<!-- semgrep --test fixture for devtools-stacks/app-host-scripts/rig-semgrep-rules.yaml (the Vue template rule) -->
<template>
  <div>
    <!-- ruleid: rig-vue-v-html -->
    <div v-html="post.body"></div>
    <!-- ok: rig-vue-v-html -->
    <div v-html="'<b>static</b>'"></div>
    <!-- ok: rig-vue-v-html -->
    <div>{{ post.body }}</div>
  </div>
</template>
