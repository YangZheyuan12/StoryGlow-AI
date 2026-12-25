<script setup>
import { computed, ref, watch } from 'vue'
import {
  addCommunityComment,
  deleteCommunityComment,
  getCommunityProfile,
  listCommunityStories,
  listNotifications,
  markNotificationsRead,
  reportCommunityStory,
  setCommunityStoryLike,
  setCommunityUserBlock,
  setStoryVisibility,
  usingMock,
} from './api.js'
import ReadAloud from './ReadAloud.vue'

const props = defineProps({ active: { type: Boolean, default: false } })
const emit = defineEmits(['write', 'notify'])

const view = ref('feed')
const remoteStories = ref([])
const notifications = ref([])
const unread = ref(0)
const profile = ref(null)
const loading = ref(false)
const loadingMore = ref(false)
const loadError = ref('')
const nextOffset = ref(null)
const query = ref('')

const demoStories = ref([
  {
    id: 'demo-retirement-dance', authorId: 'demo-wang', author: '王建国', initial: '王',
    color: '#6D8BFF', meta: '示例故事', title: '第一次站上舞台，我手心全是汗',
    content: '老年大学办汇演，我被拉去报名。排练时总想退出，可真站到台上，看见台下老伴举着手机拍我，我忽然就不紧张了。曲子响起来，我们跳得不算整齐，但每个人都笑得特别亮。下台以后，老伴说：你比年轻时候还精神。那一刻我觉得，退休不是故事的结尾。',
    likes: 34, liked: false, mine: false, visibility: 'public', comments: [], commentCount: 0,
    expanded: false, liking: false, showComments: false, commentText: '', replyTo: null, demo: true,
  },
  {
    id: 'demo-balcony-garden', authorId: 'demo-li', author: '李秀英', initial: '李',
    color: '#3BB09A', meta: '示例故事', title: '我把阳台种成了一小片菜园',
    content: '刚开始只是几盆葱，后来泡沫箱也摆满了。每天早上浇水、看看有没有长出新叶子，比上班时还准时。第一茬小青菜摘下来那天，我拍了张照片发给女儿。她回我一个大大的赞。原来开心的事不需要多大，一小把青菜就够了。',
    likes: 21, liked: false, mine: false, visibility: 'public', comments: [], commentCount: 0,
    expanded: false, liking: false, showComments: false, commentText: '', replyTo: null, demo: true,
  },
])

const colors = ['#6D8BFF', '#3BB09A', '#EE9A6D', '#5B6EE1']

function storyColor(name = '') {
  const sum = [...name].reduce((total, char) => total + char.codePointAt(0), 0)
  return colors[sum % colors.length]
}

function formatDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '时间未知'
    : date.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' })
}

function toFeed(story) {
  const author = story.author_name || '故事朋友'
  return {
    id: story.story_id,
    authorId: story.author_id,
    author,
    initial: author.slice(0, 1),
    color: storyColor(author),
    meta: formatDate(story.published_at),
    title: story.title || '未命名的故事',
    content: story.content || '',
    imageUrls: story.image_urls || [],
    likes: Number(story.likes) || 0,
    liked: Boolean(story.liked),
    mine: Boolean(story.mine),
    visibility: story.visibility || 'public',
    comments: story.comments || [],
    commentCount: Number(story.comment_count) || 0,
    expanded: false,
    liking: false,
    showComments: false,
    commentText: '',
    replyTo: null,
    sendingComment: false,
    demo: false,
  }
}

async function loadStories(reset = true) {
  if (usingMock) return
  const offset = reset ? 0 : nextOffset.value
  if (!reset && offset == null) return
  reset ? loading.value = true : loadingMore.value = true
  loadError.value = ''
  try {
    const page = await listCommunityStories(offset)
    const incoming = (page.items || []).map(toFeed)
    remoteStories.value = reset ? incoming : [...remoteStories.value, ...incoming]
    nextOffset.value = page.next_offset
  } catch (failure) {
    loadError.value = failure.message
  } finally {
    loading.value = loadingMore.value = false
  }
}

let notificationRequest = 0
async function refreshNotifications() {
  const request = ++notificationRequest
  if (usingMock) return
  try {
    const result = await listNotifications()
    if (request !== notificationRequest) return false
    notifications.value = result.items || []
    unread.value = result.unread || 0
    return true
  } catch (failure) {
    emit('notify', failure.message)
  }
}

watch(() => props.active, isActive => {
  if (isActive) {
    loadStories()
    if (view.value !== 'notifications') refreshNotifications()
  } else if (!notificationRequest) refreshNotifications()
}, { immediate: true })

const activeStories = computed(() => {
  if (view.value === 'profile') return profile.value?.stories || []
  return usingMock ? demoStories.value : remoteStories.value
})

const filtered = computed(() => {
  const value = query.value.trim().toLocaleLowerCase('zh-CN')
  if (!value) return activeStories.value
  return activeStories.value.filter(story =>
    [story.author, story.title, story.content].join(' ').toLocaleLowerCase('zh-CN').includes(value),
  )
})

function spokenContent(story) {
  return `${story.title}。\n${story.content}`
}

function requireReal(story) {
  if (!story.demo) return true
  emit('notify', '示例故事不能互动，连接后端并登录后即可使用完整社区功能。')
  return false
}

async function toggleLike(story) {
  if (!requireReal(story) || story.mine || story.liking) {
    if (story.mine) emit('notify', '这是您自己的故事，分享给朋友来点赞吧。')
    return
  }
  const previous = { liked: story.liked, likes: story.likes }
  const desired = !story.liked
  story.liking = true
  story.liked = desired
  story.likes = Math.max(0, story.likes + (desired ? 1 : -1))
  try {
    const result = await setCommunityStoryLike(story.id, desired)
    story.liked = Boolean(result.liked)
    story.likes = Number(result.likes) || 0
    emit('notify', story.liked ? '已点赞。' : '已取消点赞。')
  } catch (failure) {
    Object.assign(story, previous)
    emit('notify', failure.message)
  } finally {
    story.liking = false
  }
}

function replyTo(story, comment) {
  story.showComments = true
  story.replyTo = comment
}

async function sendComment(story) {
  if (!requireReal(story) || story.sendingComment) return
  const content = story.commentText.trim()
  if (!content) return emit('notify', '先写一句想说的话吧。')
  story.sendingComment = true
  try {
    const comment = await addCommunityComment(story.id, content, story.replyTo?.comment_id)
    story.comments.push(comment)
    story.commentCount = story.comments.length
    story.commentText = ''
    story.replyTo = null
    story.showComments = true
    emit('notify', '评论已发表。')
  } catch (failure) {
    emit('notify', failure.message)
  } finally {
    story.sendingComment = false
  }
}

async function removeComment(story, comment) {
  try {
    await deleteCommunityComment(comment.comment_id)
    story.comments = story.comments.filter(item => item.comment_id !== comment.comment_id)
    story.commentCount = story.comments.length
    emit('notify', '评论已删除。')
  } catch (failure) {
    emit('notify', failure.message)
  }
}

async function openNotifications() {
  view.value = 'notifications'
  if (await refreshNotifications() && unread.value && props.active && view.value === 'notifications') {
    try {
      await markNotificationsRead()
    } catch (failure) {
      emit('notify', failure.message)
      return
    }
    unread.value = 0
    notifications.value.forEach(item => { item.read = true })
  }
}

defineExpose({ openNotifications, unread })

async function openProfile(userId) {
  if (usingMock) return emit('notify', '连接后端后可以查看真实个人空间。')
  loading.value = true
  try {
    const result = await getCommunityProfile(userId)
    profile.value = { ...result, stories: (result.stories || []).map(toFeed) }
    view.value = 'profile'
    query.value = ''
  } catch (failure) {
    emit('notify', failure.message)
  } finally {
    loading.value = false
  }
}

function showFeed() {
  view.value = 'feed'
  profile.value = null
}

async function changeVisibility(story, visibility) {
  const previous = story.visibility
  story.visibility = visibility
  try {
    await setStoryVisibility(story.id, visibility)
    emit('notify', visibility === 'public' ? '故事已公开。' : '故事已设为仅自己可见。')
  } catch (failure) {
    story.visibility = previous
    emit('notify', failure.message)
  }
}

async function shareStory(story) {
  const share = { title: story.title, text: `${story.title}\n${story.content}`, url: window.location.href }
  try {
    if (navigator.share) await navigator.share(share)
    else {
      await navigator.clipboard.writeText(`${share.text}\n${share.url}`)
      emit('notify', '故事和链接已复制，可以发给朋友了。')
    }
  } catch (failure) {
    if (failure.name !== 'AbortError') emit('notify', '暂时无法分享，请稍后再试。')
  }
}

async function reportStory(story) {
  if (!requireReal(story)) return
  try {
    await reportCommunityStory(story.id, 'other', '用户从社区动态菜单提交')
    emit('notify', '举报已提交，我们会尽快核查。')
  } catch (failure) {
    emit('notify', failure.message)
  }
}

async function blockAuthor(story) {
  if (!requireReal(story) || !window.confirm(`屏蔽 ${story.author} 后，将不再看到对方的故事和评论。确定继续吗？`)) return
  try {
    await setCommunityUserBlock(story.authorId, true)
    remoteStories.value = remoteStories.value.filter(item => item.authorId !== story.authorId)
    showFeed()
    emit('notify', `已屏蔽 ${story.author}。`)
  } catch (failure) {
    emit('notify', failure.message)
  }
}

const notificationText = item => ({
  like: `赞了您的故事《${item.story_title}》`,
  comment: `评论了《${item.story_title}》`,
  reply: `回复了您在《${item.story_title}》下的评论`,
})[item.kind] || `与《${item.story_title}》发生了互动`
</script>

<template>
  <section class="community-page">
    <div class="page-head community-head">
      <div>
        <button v-if="view === 'profile'" class="text-action back-action" type="button" @click="showFeed">← 返回社区</button>
        <h1>{{ view === 'profile' ? `${profile?.display_name || ''}的故事空间` : '故事社区' }}</h1>
        <p v-if="view === 'profile'">{{ profile?.story_count || 0 }} 篇故事 · 收到 {{ profile?.likes_received || 0 }} 个赞</p>
        <p v-else>像逛空间一样读故事、听故事，也留下您的鼓励。</p>
      </div>
      <button class="btn btn-primary" type="button" @click="emit('write')">发表故事</button>
    </div>

    <div v-if="view !== 'profile'" class="community-tabs" aria-label="社区视图">
      <button type="button" :class="{ selected: view === 'feed' }" @click="showFeed">全部故事</button>
      <button type="button" :class="{ selected: view === 'notifications' }" @click="openNotifications">
        互动消息 <span v-if="unread" class="unread-badge">{{ unread > 99 ? '99+' : unread }}</span>
      </button>
    </div>

    <template v-if="view !== 'notifications'">
      <div class="community-search">
        <span class="search-ico" aria-hidden="true">⌕</span>
        <label class="sr-only" for="communitySearch">搜索故事</label>
        <input id="communitySearch" v-model="query" type="search" placeholder="搜索故事或作者">
      </div>
      <p v-if="usingMock" class="hint-text community-hint">当前为示例故事；连接后端后可使用评论、消息和个人空间。</p>

      <div v-if="loadError" class="card community-state" role="alert">
        <b>社区故事暂时没有加载出来</b><p>{{ loadError }}</p>
        <button class="btn btn-ghost btn-sm" type="button" @click="loadStories">再试一次</button>
      </div>
      <div v-else-if="loading && !filtered.length" class="card community-state" role="status">正在读取故事……</div>
      <div v-else-if="!filtered.length" class="card community-state">
        <b>{{ query.trim() ? '没有找到相关故事' : '这里还没有故事' }}</b>
        <p>{{ query.trim() ? '换个关键词试试吧。' : '写下第一篇故事，和大家分享您的生活。' }}</p>
      </div>

      <article v-for="story in filtered" v-else :key="story.id" class="card feed-card community-story">
        <div class="author-row">
          <button class="avatar-button" type="button" :aria-label="`查看${story.author}的空间`" @click="openProfile(story.authorId)">
            <span class="author-avatar" :style="{ background: story.color }" aria-hidden="true">{{ story.initial }}</span>
          </button>
          <button class="info author-link" type="button" @click="openProfile(story.authorId)">
            <b>{{ story.author }}</b>
            <small>{{ story.mine ? `我发布的 · ${story.meta}` : story.meta }}</small>
          </button>
          <select v-if="story.mine && !story.demo" class="visibility-select" :value="story.visibility" aria-label="谁可以看" @change="changeVisibility(story, $event.target.value)">
            <option value="public">所有人可见</option>
            <option value="private">仅自己可见</option>
          </select>
          <details v-else class="story-menu">
            <summary aria-label="更多操作">•••</summary>
            <div class="story-menu-pop">
              <button type="button" @click="reportStory(story)">举报故事</button>
              <button type="button" @click="blockAuthor(story)">屏蔽作者</button>
            </div>
          </details>
        </div>

        <h2>{{ story.title }}</h2>
        <div class="story-copy" :class="{ expanded: story.expanded, collapsible: story.content.length > 150 }">
          <p class="community-content">{{ story.content }}</p>
        </div>
        <div v-if="story.imageUrls?.length" class="story-images">
          <img v-for="url in story.imageUrls || []" :key="url" :src="url" alt="故事配图">
        </div>
        <button v-if="story.content.length > 150" class="text-action expand-action" type="button" :aria-expanded="story.expanded" @click="story.expanded = !story.expanded">
          <span class="expand-icon" aria-hidden="true">⌄</span>{{ story.expanded ? '收起' : '展开全文' }}
        </button>

        <div class="community-actions">
          <ReadAloud :text="spokenContent(story)" label="朗读" />
          <button class="social-button" :class="{ on: story.liked }" type="button" :disabled="story.liking" :aria-pressed="story.liked" :aria-label="story.mine ? `获得 ${story.likes} 个赞` : `${story.liked ? '取消点赞' : '点赞'}，当前 ${story.likes} 个赞`" @click="toggleLike(story)">
            <span aria-hidden="true">{{ story.liked ? '♥' : '♡' }}</span>{{ story.likes ? story.likes : '点赞' }}
          </button>
          <button class="social-button" type="button" @click="story.showComments = !story.showComments">
            <span aria-hidden="true">▤</span>{{ story.commentCount ? story.commentCount : '评论' }}
          </button>
          <button class="social-button" type="button" @click="shareStory(story)"><span aria-hidden="true">↗</span>分享</button>
        </div>

        <Transition name="scroll-reveal">
          <section v-if="story.showComments" class="story-comments" aria-label="评论区">
            <div v-if="story.comments.length" class="comment-list">
              <div v-for="comment in story.comments" :key="comment.comment_id" class="comment-item">
                <p><button type="button" @click="openProfile(comment.author_id)">{{ comment.author_name }}</button><span v-if="comment.reply_to_name"> 回复 {{ comment.reply_to_name }}</span>：{{ comment.content }}</p>
                <div><small>{{ formatDate(comment.created_at) }}</small><button type="button" @click="replyTo(story, comment)">回复</button><button v-if="comment.mine" type="button" @click="removeComment(story, comment)">删除</button></div>
              </div>
            </div>
            <p v-else class="hint-text">还没有评论，来留第一句话吧。</p>
            <form class="comment-form" @submit.prevent="sendComment(story)">
              <div v-if="story.replyTo" class="replying">回复 {{ story.replyTo.author_name }} <button type="button" @click="story.replyTo = null">取消</button></div>
              <div><input v-model="story.commentText" maxlength="500" :placeholder="story.replyTo ? `回复 ${story.replyTo.author_name}…` : '写下您的评论…'" aria-label="评论内容"><button class="btn btn-primary btn-sm" type="submit" :disabled="story.sendingComment">{{ story.sendingComment ? '发送中…' : '发送' }}</button></div>
            </form>
          </section>
        </Transition>
      </article>

      <button v-if="view === 'feed' && nextOffset != null" class="btn btn-ghost load-more" type="button" :disabled="loadingMore" @click="loadStories(false)">{{ loadingMore ? '加载中…' : '查看更多故事' }}</button>
    </template>

    <section v-else class="notification-list">
      <div v-if="!notifications.length" class="card community-state"><b>还没有互动消息</b><p>别人点赞、评论或回复后，会显示在这里。</p></div>
      <button v-for="item in notifications" :key="item.notification_id" class="card notification-item" :class="{ unread: !item.read }" type="button" @click="openProfile(item.actor_id)">
        <span class="notification-dot" aria-hidden="true"></span>
        <span><b>{{ item.actor_name }}</b> {{ notificationText(item) }}<small>{{ formatDate(item.created_at) }}</small><em v-if="item.preview">“{{ item.preview }}”</em></span>
      </button>
    </section>
  </section>
</template>
