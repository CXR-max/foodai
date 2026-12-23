<script setup lang="ts">
// 移动端「社区」首页：信息流 + 发帖入口 + 搜索/消息入口
// 排行榜、商城这些仍从「我的」进，社区这边只留内容本身，避免首页又变成入口集合
import '@/styles/community.css'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as api from '@/api/community'
import type { Post } from '@/api/community'
import PostCard from '@/components/community/PostCard.vue'
import ComposeSheet from '@/components/community/ComposeSheet.vue'

const router = useRouter()
const tab = ref<'latest' | 'friends'>('latest')
const list = ref<Post[]>([])
const cursor = ref<number | null>(null)
const hasMore = ref(false)
const loading = ref(false)
const firstLoad = ref(true)
const composeOpen = ref(false)
const unread = ref(0)
const sentinel = ref<HTMLElement>()

let observer: IntersectionObserver | null = null
let unreadTimer: number | undefined

async function load(reset = false) {
  if (loading.value) return
  loading.value = true
  try {
    const res = await api.getFeed({
      tab: tab.value,
      cursor: reset ? null : cursor.value,
      limit: 10,
    })
    list.value = reset ? res.items : [...list.value, ...res.items]
    cursor.value = res.next_cursor
    hasMore.value = res.has_more
  } catch { /* 拦截器已提示 */ } finally {
    loading.value = false
    firstLoad.value = false
  }
}

function refresh() {
  cursor.value = null
  return load(true)
}

watch(tab, () => refresh())

async function onLike(post: Post) {
  // 先改本地再请求，弱网下点赞手感不粘滞；失败回滚
  const snapshot = { liked: post.liked, like_count: post.like_count }
  post.liked = !post.liked
  post.like_count += post.liked ? 1 : -1
  try {
    const res = await api.likePost(post.id)
    post.liked = res.liked
    post.like_count = res.like_count
  } catch {
    post.liked = snapshot.liked
    post.like_count = snapshot.like_count
  }
}

async function onRemove(post: Post) {
  try {
    await api.deletePost(post.id)
    list.value = list.value.filter(p => p.id !== post.id)
    ElMessage.success('已删除')
  } catch { /* 已提示 */ }
}

function onCreated(post: Post) {
  list.value = [post, ...list.value]
  tab.value = 'latest'
}

async function loadUnread() {
  try {
    const res = await api.getUnread()
    unread.value = res.total
  } catch { /* 忽略 */ }
}

onMounted(async () => {
  await refresh()
  loadUnread()
  unreadTimer = window.setInterval(loadUnread, 30000)
  observer = new IntersectionObserver((entries) => {
    if (entries[0]?.isIntersecting && hasMore.value && !loading.value) load()
  }, { rootMargin: '240px' })
  if (sentinel.value) observer.observe(sentinel.value)
})

onBeforeUnmount(() => {
  observer?.disconnect()
  if (unreadTimer) clearInterval(unreadTimer)
})
</script>

<template>
  <div class="mc-page">
    <div class="bar">
      <button class="mc-tab" :class="{ on: tab === 'latest' }" @click="tab = 'latest'">推荐</button>
      <button class="mc-tab" :class="{ on: tab === 'friends' }" @click="tab = 'friends'">好友</button>
      <span class="spacer" />
      <button class="ibtn" title="找人" @click="router.push('/m/friends')">🔍</button>
      <button class="ibtn" title="消息" @click="router.push('/m/messages')">
        ✉️<i v-if="unread" class="reddot" />
      </button>
    </div>

    <div class="mc-wrap feed">
      <div v-if="firstLoad" class="mc-loading">加载中…</div>

      <template v-else-if="list.length">
        <PostCard
          v-for="p in list" :key="p.id" :post="p"
          @like="onLike" @remove="onRemove"
          @open="router.push(`/m/post/${p.id}`)"
          @comment="router.push(`/m/post/${p.id}`)"
        />
        <div ref="sentinel" class="mc-loading">
          {{ loading ? '加载中…' : hasMore ? '上滑加载更多' : '没有更多了' }}
        </div>
      </template>

      <div v-else class="mc-empty">
        <span class="big">🍃</span>
        {{ tab === 'friends' ? '好友还没发过动态，先去加几个好友' : '还没有人发动态，你来发第一条' }}
        <div style="margin-top: 14px">
          <button class="mc-btn primary" @click="composeOpen = true">发一条</button>
        </div>
      </div>
    </div>

    <button class="mc-fab" @click="composeOpen = true">＋</button>
    <ComposeSheet v-model="composeOpen" @created="onCreated" />
  </div>
</template>

<style scoped>
.bar {
  display: flex; align-items: center; gap: 6px;
  padding: 6px 14px 2px;
}
.spacer { flex: 1; }
.ibtn {
  width: 34px; height: 34px; border-radius: 12px;
  display: grid; place-items: center; font-size: 16px;
  position: relative;
}
.ibtn:active { background: var(--mint); }
.reddot {
  position: absolute; top: 5px; right: 5px;
  width: 7px; height: 7px; border-radius: 50%;
  background: var(--red); border: 1.5px solid var(--paper);
}
.feed { display: flex; flex-direction: column; gap: 10px; padding-top: 8px; }
</style>
