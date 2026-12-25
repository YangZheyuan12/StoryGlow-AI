<script setup>
import StoryExport from './StoryExport.vue'
import { ref, watch } from 'vue'
import { deleteConversation, listMyConversations, usingMock } from './api.js'

const props = defineProps({ busy: Boolean, active: { type: Boolean, default: false } })
const emit = defineEmits(['notify', 'open', 'deleted'])
const exporter = ref(null)
const dialog = ref(null)
const target = ref(null)
const deleting = ref(false)
const warning = ref('')
const feedback = ref('')

function askDelete(story) {
  target.value = story
  warning.value = feedback.value = ''
  dialog.value.showModal()
}

async function confirmDelete() {
  if (deleting.value || !target.value || props.busy) return
  const id = target.value.conversation_id
  deleting.value = true
  try {
    await deleteConversation(id)
    myStories.value = myStories.value.filter(item => item.conversation_id !== id)
    emit('deleted', id)
    dialog.value.close()
    feedback.value = '故事已删除。'
  } catch (failure) {
    warning.value = failure.message
  } finally {
    deleting.value = false
  }
}

const myStories = ref([])
const loadingStories = ref(false)

async function loadStories() {
  feedback.value = ''
  loadingStories.value = true
  try {
    myStories.value = (await listMyConversations()).items
  } catch (failure) {
    emit('notify', failure.message)
  } finally {
    loadingStories.value = false
  }
}

watch(() => props.active, isActive => { if (isActive) loadStories() }, { immediate: true })

const stateLabel = { question: '讲述中', review: '核对中', draft: '写作中', complete: '已完成' }

</script>

<template>
  <section class="page-inner">
    <div class="card side-card">
      <div class="card-head">
        <h1>我的故事</h1>
        <span class="badge badge-soft">{{ loadingStories ? '加载中…' : myStories.length + ' 篇' }}</span>
      </div>
      <p v-if="myStories.some(story => story.ui_state === 'complete')" class="hint-text">把写好的故事编成一本回忆录，留给自己慢慢读，也可以和家人分享。</p>
      <p v-else-if="myStories.length" class="hint-text">没讲完的故事可以接着讲。保存第一篇故事后，就能制作回忆录了。</p>
      <StoryExport ref="exporter" :items="myStories" :busy="busy || loadingStories" @notify="emit('notify', $event)" />
      <p v-if="usingMock" class="hint-text">演示故事仅保留到刷新页面前。</p>
      <p v-if="!loadingStories && !myStories.length" class="hint-text">
        还没有故事。去「讲故事」页讲一件您记得的事吧。
      </p>
      <p v-if="feedback" role="status">{{ feedback }}</p>
      <div v-for="story in myStories" :key="story.conversation_id" class="recent-row">
        <div>
          <b>{{ story.title }}</b>
          <small>{{ story.updated_at ? new Date(story.updated_at).toLocaleDateString('zh-CN') + ' · ' : '' }}{{ stateLabel[story.ui_state] || story.ui_state }}</small>
        </div>
        <span v-if="story.published" class="badge badge-mint">已发布</span>
        <span v-else-if="story.ui_state === 'draft'" class="badge badge-soft">有草稿</span>
        <div class="story-row-actions">
          <button type="button" class="btn btn-ghost" :disabled="busy || loadingStories" @click="emit('open', story.conversation_id)">{{ ({ complete: '查看全文', draft: '查看草稿', review: '查看故事卡' })[story.ui_state] || '继续讲述' }}</button>
          <button v-if="story.ui_state === 'complete'" type="button" class="btn btn-ghost" :disabled="busy || loadingStories" @click="exporter.open('single', story)">导出</button>
          <button class="btn btn-ghost danger" type="button" :disabled="busy || loadingStories" @click="askDelete(story)">删除</button>
        </div>
      </div>
    </div>
    <dialog ref="dialog" class="card-dialog" aria-labelledby="delete-title" @cancel="deleting && $event.preventDefault()">
      <section class="dialog-content">
        <h2 id="delete-title">确定要删除这篇故事吗？</h2>
        <p>《{{ target?.title || '未命名故事' }}》</p>
        <p>故事和聊天记录将一起删除，删除后无法恢复。</p>
        <p v-if="target?.published">这篇故事也会从社区移除。</p>
        <p v-if="warning" role="alert">{{ warning }}</p>
        <div class="action-row">
          <button type="button" autofocus class="btn btn-ghost" :disabled="deleting" @click="dialog.close()">取消</button>
          <button type="button" class="btn btn-primary danger-solid push" :disabled="deleting || busy" @click="confirmDelete">{{ deleting ? '正在删除…' : '确认删除' }}</button>
        </div>
      </section>
    </dialog>

  </section>
</template>
