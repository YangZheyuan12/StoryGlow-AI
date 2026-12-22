<script setup>
import { computed, ref, watch } from 'vue'
import { listCommunityStories, setCommunityStoryLike, usingMock } from './api.js'

const props = defineProps({ active: { type: Boolean, default: false } })
const emit = defineEmits(['write', 'notify'])

const remoteStories = ref([])
const loading = ref(false)
const loadError = ref('')

function toFeed(story) {
  const content = story.content || ''
  return {
    id: story.story_id,
    author: story.author_name,
    initial: (story.author_name || '友').slice(0, 1),
    color: '#6D8BFF',
    meta: new Date(story.published_at).toLocaleDateString('zh-CN'),
    banner: story.mine ? '我发布的故事' : '',
    title: story.title,
    excerpt: content.slice(0, 60),
    more: content.length > 60 ? content.slice(60) : '',
    tags: story.mine ? [{ text: '我的故事', cls: 'badge-soft' }] : [],
    likes: story.likes || 0,
    comments: 0,
    followed: false,
    liked: Boolean(story.liked),
    bookmarked: false,
    expanded: false,
    showComments: false,
    comment: '',
    feeds: ['all', 'new'],
    keywords: content,
    remote: true,
  }
}

async function loadRemote() {
  if (usingMock) return
  loading.value = true
  loadError.value = ''
  try {
    const page = await listCommunityStories()
    remoteStories.value = page.items.map(toFeed)
  } catch (failure) {
    loadError.value = failure.message
  } finally {
    loading.value = false
  }
}

// Refresh each time the tab is opened so new posts and withdrawals show up.
watch(() => props.active, isActive => { if (isActive) loadRemote() }, { immediate: true })

const stories = ref([
  {
    id: 1, author: '王建国', initial: '王', color: '#6D8BFF', meta: '退休教师 · 上海 · 2 小时前',
    banner: '社区精选 · 退休新生活', title: '第一次站上舞台，我手心全是汗',
    excerpt: '老年大学办汇演，我被拉去报名。排练时总想退出，可真站到台上，看见台下老伴举着手机拍我……',
    more: '我忽然就不紧张了。曲子响起来，我们跳得不算整齐，但每个人都笑得特别亮。下台以后，老伴说：你比年轻时候还精神。那一刻我觉得，退休不是故事的结尾。',
    tags: [{ text: '退休新生活', cls: 'badge-soft' }, { text: '舞台', cls: 'badge-accent' }, { text: '舞蹈', cls: 'badge-line' }],
    likes: 34, comments: 8, followed: false, liked: false, bookmarked: false, expanded: false, showComments: false, comment: '',
    feeds: ['all', 'hobby'], keywords: '舞台 手心 跳舞 退休',
  },
  {
    id: 2, author: '李秀英', initial: '李', color: '#3BB09A', meta: '退休会计 · 成都 · 5 小时前',
    banner: '新发布 · 生活观察', title: '我把阳台种成了一小片菜园',
    excerpt: '刚开始只是几盆葱，后来泡沫箱也摆满了。每天早上浇水、看看有没有长出新叶子，比上班时还准时。',
    more: '第一茬小青菜摘下来那天，我拍了张照片发给女儿。她回我一个大大的赞。原来开心的事不需要多大，一小把青菜就够了。',
    tags: [{ text: '园艺', cls: 'badge-mint' }, { text: '退休生活', cls: 'badge-soft' }],
    likes: 21, comments: 5, followed: false, liked: false, bookmarked: false, expanded: false, showComments: false, comment: '',
    feeds: ['all', 'new', 'hobby'], keywords: '阳台 菜园 青菜 园艺',
  },
  {
    id: 3, author: '周敏', initial: '周', color: '#EE9A6D', meta: '退休工人 · 杭州 · 昨天',
    banner: '', title: '老同事聚会，我们聊起了年轻时候',
    excerpt: '三十年没见，一坐下来还是先聊厂里那台老机器。有人记得我当年加班到半夜，我自己都忘了。',
    more: '大家笑着笑着就安静了一下。原来我们记住的不是机器，是一起熬过来的那些日子。回家路上我想，得趁记得清楚，把这些写下来。',
    tags: [{ text: '老友记', cls: 'badge-gold' }, { text: '回忆', cls: 'badge-line' }],
    likes: 56, comments: 12, followed: true, liked: false, bookmarked: false, expanded: false, showComments: false, comment: '',
    feeds: ['all', 'follow'], keywords: '老同事 聚会 年轻 工厂',
  },
  {
    id: 4, author: '赵桂芳', initial: '赵', color: '#5B6EE1', meta: '退休护士 · 南京 · 2 天前',
    banner: '', title: '学会发语音以后，我和孙女聊得更多了',
    excerpt: '以前打字慢，总怕打扰她。现在我每天发一条语音，说说今天买了什么菜、天气好不好。',
    more: '她有时候隔很久才回，但我知道她听着呢。上个星期她忽然回了一句：奶奶，我每天最想听的就是你的声音。',
    tags: [{ text: '家人', cls: 'badge-soft' }, { text: '新技能', cls: 'badge-accent' }],
    likes: 43, comments: 9, followed: false, liked: false, bookmarked: false, expanded: false, showComments: false, comment: '',
    feeds: ['all', 'new'], keywords: '智能手机 孙女 语音 学',
  },
])

const filter = ref('all')
const query = ref('')

const source = computed(() => (usingMock ? stories.value : remoteStories.value))

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return source.value.filter(story => {
    const inFilter = filter.value === 'all' || story.feeds.includes(filter.value)
    const haystack = [story.author, story.title, story.excerpt, story.more, story.keywords].join(' ').toLowerCase()
    return inFilter && (!q || haystack.includes(q))
  })
})

function toggleFollow(story) {
  story.followed = !story.followed
  emit('notify', story.followed ? '已关注，下次可以在「我关注的」里看到' : '已取消关注')
}

async function toggleLike(story) {
  if (story.remote && story.banner === '我发布的故事') {
    emit('notify', '自己的故事不用点赞，分享给朋友看看吧')
    return
  }
  const previous = story.liked
  story.liked = !previous
  story.likes += story.liked ? 1 : -1
  try {
    if (story.remote) {
      const result = await setCommunityStoryLike(story.id, story.liked)
      story.liked = result.liked
      story.likes = result.likes
    }
    emit('notify', story.liked ? '已点赞，谢谢您的鼓励' : '已取消点赞')
  } catch (failure) {
    story.liked = previous
    story.likes += previous ? 1 : -1
    emit('notify', failure.message)
  }
}

function toggleBookmark(story) {
  story.bookmarked = !story.bookmarked
  emit('notify', story.bookmarked ? '已加入我的收藏' : '已取消收藏')
}

function sendComment(story) {
  if (!story.comment.trim()) return emit('notify', '先写一句鼓励的话吧')
  story.comment = ''
  emit('notify', '评论已提交（原型演示）')
}
</script>

<template>
  <section class="page-inner">
    <div class="page-head">
      <div>
        <h1>看看大家的故事</h1>
        <p>这里都是真实生活里的小片段。读一读，也许会想起自己的故事。</p>
      </div>
      <div class="head-actions">
        <button class="btn btn-ghost" type="button" @click="emit('notify', '发布功能将在后端上线后开放')">发布我的故事</button>
        <button class="btn btn-primary" type="button" @click="emit('write')">我也写一篇</button>
      </div>
    </div>

    <div class="toolbar">
      <div class="inline-search"><span class="search-ico">⌕</span><input v-model="query" placeholder="搜索故事或话题"></div>
      <div class="filter-row">
        <button v-for="item in [{ key: 'all', label: '精选' }, { key: 'new', label: '最新' }, { key: 'follow', label: '我关注的' }, { key: 'hobby', label: '同好推荐' }]" :key="item.key" class="chip" :class="{ selected: filter === item.key }" type="button" @click="filter = item.key">{{ item.label }}</button>
      </div>
      <span class="hint-text">示例内容 · 正式上线后由服务端提供</span>
    </div>

    <article v-for="story in filtered" :key="story.id" class="card feed-card">
      <div class="author-row">
        <span class="author-avatar" :style="{ background: story.color }">{{ story.initial }}</span>
        <div class="info"><b>{{ story.author }}</b><small>{{ story.meta }}</small></div>
        <button class="btn btn-ghost btn-sm follow-btn" type="button" @click="toggleFollow(story)">{{ story.followed ? '已关注' : '关注' }}</button>
      </div>
      <div v-if="story.banner" class="feed-banner">{{ story.banner }}</div>
      <h3>{{ story.title }}</h3>
      <p class="excerpt">{{ story.excerpt }}</p>
      <p v-if="story.expanded" class="more-text">{{ story.more }}</p>
      <div class="feed-tags"><span v-for="tag in story.tags" :key="tag.text" class="badge" :class="tag.cls">{{ tag.text }}</span></div>
      <div class="feed-foot">
        <button class="mini-btn like" :class="{ on: story.liked }" type="button" @click="toggleLike(story)"><span>♡</span><span>{{ story.likes }}</span></button>
        <button class="mini-btn" type="button" @click="story.showComments = !story.showComments"><span>▤</span><span>{{ story.comments }} 条评论</span></button>
        <button class="mini-btn" :class="{ on: story.bookmarked }" type="button" @click="toggleBookmark(story)"><span>▧</span><span>{{ story.bookmarked ? '已收藏' : '收藏' }}</span></button>
        <button class="mini-btn expand" type="button" @click="story.expanded = !story.expanded">{{ story.expanded ? '收起' : '读全文' }}</button>
      </div>
      <div v-if="story.showComments" class="comment-box">
        <input v-model="story.comment" placeholder="说点鼓励的话……">
        <button class="btn btn-primary btn-sm" type="button" @click="sendComment(story)">发送回答</button>
      </div>
    </article>

    <div class="card side-card">
      <div class="card-head"><h2>热门话题</h2></div>
      <ul class="topic-list">
        <li v-for="(topic, index) in [
          { name: '#退休新生活', count: '1,286 篇故事' },
          { name: '#老友记', count: '842 篇故事' },
          { name: '#我的第一支舞', count: '516 篇故事' },
          { name: '#阳台上的春天', count: '308 篇故事' },
        ]" :key="topic.name">
          <span class="topic-rank" :class="{ top: index < 2 }">{{ index + 1 }}</span>
          <div class="txt"><b>{{ topic.name }}</b><small>{{ topic.count }}</small></div>
        </li>
      </ul>
    </div>

    <div class="card side-card">
      <div class="card-head"><h2>本周故事人</h2><span class="badge badge-gold">社区推荐</span></div>
      <div class="featured-person">
        <span class="author-avatar" style="width:46px;height:46px;background:#3BB09A">李</span>
        <div class="info"><b>李秀英</b><small>分享了 7 篇阳台种植日记</small></div>
        <button class="btn btn-soft btn-sm" type="button" @click="emit('notify', '个人主页将在社区上线后开放')">看看</button>
      </div>
    </div>

    <div class="card side-card">
      <div class="card-head"><h2>社区公约</h2></div>
      <ul class="rule-list">
        <li>只讲自己真实经历过的事。</li>
        <li>不写出自己和他人的电话、住址等隐私。</li>
        <li>别人的故事，请先鼓励再建议。</li>
        <li>觉得故事打动您，就留一句温暖的话。</li>
      </ul>
    </div>
  </section>
</template>
