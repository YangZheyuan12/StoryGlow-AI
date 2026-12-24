<script setup>
import { computed, ref, watch } from 'vue'
import { listMyConversations, setMaterialFavorite, usingMock } from './api.js'

const props = defineProps({
  active: { type: Boolean, default: false },
  favoriteMaterialIds: { type: Array, default: () => [] },
})
const emit = defineEmits(['use', 'notify', 'open', 'overview-change'])

const myStories = ref([])
const loadingStories = ref(false)

async function loadStories() {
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

const assets = ref([
  { id: 1, type: 'photo', title: '舞蹈队第一次合影', meta: '2026-09-18 · 手机相册', tags: ['广场舞', '老朋友'], fav: false, keywords: '合影 广场舞 舞蹈队 照片' },
  { id: 2, type: 'voice', title: '孙女第一次叫我奶奶', meta: '2026-08-02 · 语音备忘录 · 0:18', tags: ['家人', '珍贵瞬间'], fav: false, keywords: '语音 孙女 第一句话 声音' },
  { id: 3, type: 'text', title: '阳台上的第一茬青菜', meta: '2026-07-25 · 随手记下', tags: ['园艺', '退休生活'], fav: false, keywords: '文字 一句 话 阳台 青菜 种菜' },
  { id: 4, type: 'photo', title: '第一次独自旅行的车票', meta: '2026-06-11 · 扫描件', tags: ['旅行', '勇敢'], fav: false, keywords: '照片 旅行 门票 古镇' },
  { id: 5, type: 'text', title: '老伴的拿手红烧肉', meta: '2026-05-30 · 从旧笔记抄来', tags: ['家人', '做饭'], fav: false, keywords: '文字 菜谱 老伴 拿手菜 红烧肉' },
  { id: 6, type: 'voice', title: '老同事聚会时的笑声', meta: '2026-04-16 · 语音备忘录 · 0:42', tags: ['老朋友', '聚会'], fav: false, keywords: '语音 老同事 聚会 笑声' },
])

watch(
  () => props.favoriteMaterialIds,
  ids => {
    const favorites = new Set(ids.map(String))
    assets.value.forEach(asset => { asset.fav = favorites.has(String(asset.id)) })
  },
  { immediate: true, deep: true },
)

const filter = ref('all')
const query = ref('')
const typeLabel = { photo: '照片', voice: '语音', text: '文字片段' }

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return assets.value.filter(asset => {
    const inFilter = filter.value === 'all'
      || (filter.value === 'fav' ? asset.fav : asset.type === filter.value)
    const haystack = [asset.title, asset.meta, asset.keywords, ...asset.tags].join(' ').toLowerCase()
    return inFilter && (!q || haystack.includes(q))
  })
})

async function toggleFav(asset) {
  const previous = asset.fav
  asset.fav = !previous
  try {
    if (!usingMock) {
      const overview = await setMaterialFavorite(String(asset.id), asset.fav)
      emit('overview-change', overview)
    }
    emit('notify', asset.fav ? '已加入我的收藏' : '已取消收藏')
  } catch (failure) {
    asset.fav = previous
    emit('notify', failure.message)
  }
}

function useAsset(asset) {
  emit('use', asset)
}

function pickFile(event) {
  emit('notify', '原型演示：文件仅作展示，实际上传需接入后端存储')
  event.target.value = ''
}
</script>

<template>
  <section class="page-inner">
    <div class="page-head">
      <div>
        <h1>您的专属素材库</h1>
        <p>照片、语音、一句话，都可以成为下一篇故事的起点。</p>
      </div>
      <button class="btn btn-primary" type="button" @click="$refs.fileInput.click()">添加素材</button>
      <input ref="fileInput" class="hidden" type="file" multiple @change="pickFile">
    </div>

    <div class="card side-card">
      <div class="card-head">
        <h2>我的故事</h2>
        <span class="badge badge-soft">{{ loadingStories ? '加载中…' : myStories.length + ' 篇' }}</span>
      </div>
      <p v-if="usingMock" class="hint-text">演示故事仅保留到刷新页面前。</p>
      <p v-if="!loadingStories && !myStories.length" class="hint-text">
        还没有故事。去「讲故事」页讲一件您记得的事吧。
      </p>
      <div v-for="story in myStories" :key="story.conversation_id" class="recent-row">
        <div>
          <b>{{ story.title }}</b>
          <small>{{ story.updated_at ? new Date(story.updated_at).toLocaleDateString('zh-CN') + ' · ' : '' }}{{ stateLabel[story.ui_state] || story.ui_state }}</small>
        </div>
        <span v-if="story.published" class="badge badge-mint">已发布</span>
        <span v-else-if="story.has_draft" class="badge badge-soft">有草稿</span>
        <button class="btn btn-ghost btn-sm" type="button" @click="emit('open', story.conversation_id)">继续</button>
      </div>
    </div>

    <div class="upload-strip">
      <span class="glyph glyph-photo">▣</span>
      <div class="txt">
        <b>把照片、录音或者一句话拖到这里</b>
        <small>原型演示：文件仅作展示，实际上传需接入后端存储</small>
      </div>
      <button class="btn btn-ghost" type="button" @click="$refs.fileInput.click()">选择文件</button>
    </div>

    <div class="toolbar">
      <div class="inline-search"><span class="search-ico">⌕</span><input v-model="query" placeholder="搜索素材或标签"></div>
      <div class="filter-row">
        <button v-for="item in [{ key: 'all', label: '全部' }, { key: 'photo', label: '照片' }, { key: 'voice', label: '语音' }, { key: 'text', label: '文字片段' }, { key: 'fav', label: '我的收藏' }]" :key="item.key" class="chip" :class="{ selected: filter === item.key }" type="button" @click="filter = item.key">{{ item.label }}</button>
      </div>
      <span class="hint-text">共 {{ filtered.length }} 份素材</span>
    </div>

    <div class="asset-grid">
      <article v-for="asset in filtered" :key="asset.id" class="card asset-card">
        <div class="asset-thumb" :class="asset.type">
          <span class="badge">{{ typeLabel[asset.type] }}</span>
          <span class="glyph">{{ asset.type === 'photo' ? '▣' : asset.type === 'voice' ? '◉' : '≡' }}</span>
        </div>
        <div class="asset-body">
          <h3>{{ asset.title }}</h3>
          <div class="meta">{{ asset.meta }}</div>
          <div class="asset-tags"><span v-for="tag in asset.tags" :key="tag">{{ tag }}</span></div>
          <div class="asset-foot">
            <button class="mini-btn fav" :class="{ on: asset.fav }" type="button" @click="toggleFav(asset)">
              <span>♡</span><span>{{ asset.fav ? '已收藏' : '收藏' }}</span>
            </button>
            <button class="mini-btn use" type="button" @click="useAsset(asset)">用作素材 <span>→</span></button>
          </div>
        </div>
      </article>
    </div>

    <div class="inspire-row">
      <div v-for="tip in [
        { title: '从一张老照片开始', text: '照片里是哪一年、有谁、当时在做什么？' },
        { title: '从一段声音开始', text: '这段声音让您想起了哪个人、哪句话？' },
        { title: '从一句话开始', text: '不用写完整，记下当时最想说的那一句。' },
      ]" :key="tip.title" class="inspire-card">
        <b>{{ tip.title }}</b>
        <p>{{ tip.text }}</p>
      </div>
    </div>
  </section>
</template>
