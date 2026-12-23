<script setup lang="ts">
// 移动端「社区」首页：搜索（用户 + 动态）+ 推荐 / 好友信息流 + 消息入口 + 发帖
import '@/styles/community.css'
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as api from '@/api/community'
import type { Post, UserCard } from '@/api/community'
import PostCard from '@/components/community/PostCard.vue'
import ComposeSheet from '@/components/community/ComposeSheet.vue'
import AppIcon from '@/components/AppIcon.vue'
import { assetUrl } from '@/api/http'
import { avatarColor, initial } from '@/utils/community'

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

// ---- 搜索：一个框同时搜用户和动态 ----
const query = ref('')
const searching = ref(false)
const searched = ref(false)
const userResults = ref<UserCard[]>([])
const postResults = ref<Post[]>([])
const actingUid = ref(0)

let observer: IntersectionObserver | null = null
let unreadTimer: number | undefined
let feedSeq = 0
let searchSeq = 0
let searchTimer: number | undefined

async function load(reset = false) {
  if (!reset && loading.value) return
  const my = ++feedSeq
  loading.value = true
  try {
    const res = await api.getFeed({
      tab: tab.value,
      cursor: reset ? null : cursor.value,
      limit: 10,
    })
    if (my !== feedSeq) return
    list.value = reset ? res.items : [...list.value, ...res.items]
    cursor.value = res.next_cursor
    hasMore.value = res.has_more
  } catch { /* 拦截器已提示 */ } finally {
    if (my === feedSeq) {
      loading.value = false
      firstLoad.value = false
      attachObserver()
    }
  }
}

/** 列表为空时哨兵节点还不存在/被重建，每次渲染后重新挂一次，避免上滑永远不加载 */
function attachObserver() {
  nextTick(() => {
    if (!observer) return
    observer.disconnect()
    if (sentinel.value) observer.observe(sentinel.value)
  })
}

function refresh() {
  cursor.value = null
  return load(true)
}

watch(tab, () => {
  list.value = []
  cursor.value = null
  firstLoad.value = true
  refresh()
})

async function runSearch(key: string) {
  const my = ++searchSeq
  searching.value = true
  searched.value = false
  try {
    const [users, posts] = await Promise.all([
      api.searchUsers(key).catch(() => ({ items: [] as UserCard[] })),
      api.getFeed({ q: key, limit: 20 }).catch(() => ({ items: [] as Post[], next_cursor: null, has_more: false })),
    ])
    if (my !== searchSeq) return
    userResults.value = users.items
    postResults.value = posts.items
  } finally {
    if (my === searchSeq) {
      searching.value = false
      searched.value = true
    }
  }
}

watch(query, (v) => {
  const key = v.trim()
  if (searchTimer) clearTimeout(searchTimer)
  if (!key) {
    searchSeq += 1
    searching.value = false
    searched.value = false
    userResults.value = []
    postResults.value = []
    return
  }
  searching.value = true
  searched.value = false
  searchTimer = window.setTimeout(() => runSearch(key), 280)
})

function relationText(u: UserCard) {
  if (u.relation === 'friend') return '发消息'
  if (u.relation === 'outgoing') return '已申请'
  if (u.relation === 'incoming') return '同意'
  if (u.relation === 'self') return '自己'
  return '加好友'
}

async function actOnUser(u: UserCard) {
  if (actingUid.value) return
  if (u.relation === 'self') {
    router.push('/m/me')
    return
  }
  actingUid.value = u.uid
  try {
    if (u.relation === 'friend') {
      const conv = await api.openConversation(u.uid)
      router.push(`/m/chat/${conv.conversation_id}`)
    } else if (u.relation === 'outgoing') {
      ElMessage.info('已发送申请，等对方同意')
    } else {
      const res = await api.sendFriendRequest(u.uid)
      if (res.status === 'friend') {
        u.relation = 'friend'
        ElMessage.success('已是好友，可以直接发消息')
      } else {
        u.relation = 'outgoing'
        ElMessage.success('好友申请已发送')
      }
    }
  } catch { /* 已提示 */ } finally {
    actingUid.value = 0
  }
}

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
    postResults.value = postResults.value.filter(p => p.id !== post.id)
    ElMessage.success('已删除')
  } catch { /* 已提示 */ }
}

function onCreated(post: Post) {
  list.value = [post, ...list.value]
  tab.value = 'latest'
  query.value = ''
}

async function loadUnread() {
  try {
    const res = await api.getUnread()
    unread.value = res.total
  } catch { /* 忽略 */ }
}

onMounted(async () => {
  observer = new IntersectionObserver((entries) => {
    if (entries[0]?.isIntersecting && hasMore.value && !loading.value) load()
  }, { rootMargin: '240px' })
  await refresh()
  loadUnread()
  unreadTimer = window.setInterval(loadUnread, 30000)
})

onBeforeUnmount(() => {
  observer?.disconnect()
  if (unreadTimer) clearInterval(unreadTimer)
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<template>
  <div class="mc-page comm">
    <!-- 顶部：主题 hero 卡（社区标题 + 消息入口） -->
    <header class="cm-hero">
      <div class="cm-hero-copy">
        <div class="cm-title">社区</div>
        <div class="cm-sub">分享每一餐，坚持看得见</div>
      </div>
      <button class="cm-msg" type="button" aria-label="消息" @click="router.push('/m/messages')">
        <AppIcon name="message" :size="18" :stroke="1.9" />
        <span>消息</span>
        <i v-if="unread" class="reddot">{{ unread > 99 ? '99+' : unread }}</i>
      </button>
    </header>

    <!-- 搜索：用户 + 动态一起搜 -->
    <div class="cm-search">
      <AppIcon name="search" :size="17" :stroke="1.9" />
      <input
        v-model="query" class="cm-search-input" type="search"
        placeholder="搜索用户 / 动态关键词" maxlength="50" enterkeyhint="search"
      >
      <button v-if="query" class="cm-search-clear" type="button" aria-label="清空" @click="query = ''">
        <AppIcon name="close" :size="14" :stroke="2.2" />
      </button>
    </div>

    <!-- 搜索态 -->
    <div v-if="query.trim()" class="mc-wrap search-body">
      <template v-if="searching || !searched">
        <div class="sr-head"><span class="sr-ic"><AppIcon name="search" :size="13" :stroke="2" /></span>搜索中…</div>
        <div class="mc-sk-card">
          <div class="sk-head">
            <div class="mc-sk-av" />
            <div class="sk-col">
              <div class="mc-sk-line" style="width: 42%" />
              <div class="mc-sk-line" style="width: 26%; height: 9px" />
            </div>
          </div>
          <div class="mc-sk-line" style="width: 88%" />
          <div class="mc-sk-line" style="width: 64%" />
        </div>
      </template>

      <div v-else-if="!userResults.length && !postResults.length" class="mc-empty">
        <span class="big"><AppIcon name="search" :size="28" :stroke="1.8" /></span>
        <b class="empty-t">没有找到相关用户或动态</b>
        <div class="s-hint">换个关键词试试，或回推荐看看</div>
        <button class="mc-btn ghost sm" style="margin-top: 12px" type="button" @click="query = ''">回到推荐</button>
      </div>

      <template v-else>
        <section v-if="userResults.length" class="sr-sec">
          <h2 class="sr-head">
            <span class="sr-ic"><AppIcon name="users" :size="13" :stroke="2" /></span>
            用户 <em>{{ userResults.length }}</em>
          </h2>
          <div class="mc-card sr-card">
            <div v-for="u in userResults" :key="u.uid" class="mc-item u-item">
              <button
                class="mc-av" type="button" :style="{ background: avatarColor(u.uid) }"
                @click="router.push(`/m/user/${u.uid}`)"
              >
                <img v-if="u.avatar_url" :src="assetUrl(u.avatar_url)" alt="">
                <template v-else>{{ initial(u.nickname) }}</template>
              </button>
              <div class="mc-col" @click="router.push(`/m/user/${u.uid}`)">
                <div class="mc-name"><span class="n">{{ u.nickname }}</span><span class="mc-uid">#{{ u.uid }}</span></div>
                <div class="u-bio">{{ u.bio || '还没有个性签名' }}</div>
              </div>
              <button
                class="mc-btn sm" :class="u.relation === 'friend' ? 'primary' : 'ghost'"
                type="button" :disabled="actingUid === u.uid" @click="actOnUser(u)"
              >
                {{ relationText(u) }}
              </button>
            </div>
          </div>
        </section>

        <section v-if="postResults.length" class="sr-sec">
          <h2 class="sr-head">
            <span class="sr-ic"><AppIcon name="comment" :size="13" :stroke="2" /></span>
            相关动态 <em>{{ postResults.length }}</em>
          </h2>
          <div class="feed">
            <PostCard
              v-for="p in postResults" :key="p.id" :post="p"
              @like="onLike" @comment="router.push(`/m/post/${p.id}`)"
              @open="router.push(`/m/post/${p.id}`)" @remove="onRemove"
              @user="router.push(`/m/user/${p.author.uid}`)"
            />
          </div>
        </section>
      </template>
    </div>

    <!-- 正常态：推荐 / 好友信息流 -->
    <template v-else>
      <div class="bar">
        <div class="mc-seg">
          <button class="mc-seg-btn" :class="{ on: tab === 'latest' }" type="button" @click="tab = 'latest'">推荐</button>
          <button class="mc-seg-btn" :class="{ on: tab === 'friends' }" type="button" @click="tab = 'friends'">好友</button>
        </div>
        <button class="find-btn" type="button" @click="router.push('/m/friends')">
          <AppIcon name="users" :size="15" :stroke="1.9" />
          <span>找朋友</span>
        </button>
      </div>

      <div class="mc-wrap feed">
        <template v-if="firstLoad">
          <div v-for="i in 3" :key="i" class="mc-sk-card">
            <div class="sk-head">
              <div class="mc-sk-av" />
              <div class="sk-col">
                <div class="mc-sk-line" style="width: 38%" />
                <div class="mc-sk-line" style="width: 22%; height: 9px" />
              </div>
            </div>
            <div class="mc-sk-line" style="width: 86%" />
            <div class="mc-sk-line" style="width: 62%" />
          </div>
        </template>

        <template v-else-if="list.length">
          <PostCard
            v-for="p in list" :key="p.id" :post="p"
            @like="onLike" @comment="router.push(`/m/post/${p.id}`)"
            @open="router.push(`/m/post/${p.id}`)" @remove="onRemove"
            @user="router.push(`/m/user/${p.author.uid}`)"
          />
          <div ref="sentinel" class="mc-loading">
            {{ loading ? '加载中…' : hasMore ? '上滑加载更多' : '— 到底了 —' }}
          </div>
        </template>

        <div v-else class="mc-empty">
          <span class="big"><AppIcon name="leaf" :size="28" :stroke="1.8" /></span>
          <b class="empty-t">{{ tab === 'friends' ? '好友还没发过动态' : '还没有人发动态' }}</b>
          <div class="s-hint">{{ tab === 'friends' ? '先去加几个好友，互相看看今天吃了什么' : '你来发第一条，记录今天的饮食和运动' }}</div>
          <button class="mc-btn primary" style="margin-top: 14px" type="button" @click="composeOpen = true">
            <AppIcon name="plus" :size="16" :stroke="2.2" /> 发一条动态
          </button>
        </div>
      </div>
    </template>

    <button class="mc-fab" type="button" aria-label="发动态" @click="composeOpen = true">
      <AppIcon name="plus" :size="24" :stroke="2.2" />
    </button>
    <ComposeSheet v-model="composeOpen" @created="onCreated" />
  </div>
</template>

<style scoped>
/* ---------- 顶部 hero ---------- */
.cm-hero {
  position: relative;
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  margin: 2px 14px 12px;
  padding: 18px 18px;
  border-radius: 26px;
  background: linear-gradient(135deg, #d8ed9f 0%, #c2e07c 100%);
  box-shadow: 0 18px 38px rgba(122, 152, 40, 0.22);
  overflow: hidden;
}
.cm-hero::after {
  content: '';
  position: absolute; right: -28px; top: -36px;
  width: 120px; height: 120px; border-radius: 50%;
  background: rgba(255, 255, 255, 0.22);
  pointer-events: none;
}
.cm-hero-copy { position: relative; z-index: 1; min-width: 0; }
.cm-title { font-size: 22px; font-weight: 800; letter-spacing: -0.02em; color: var(--ink); }
.cm-sub { font-size: 11.5px; color: rgba(23, 26, 20, 0.68); margin-top: 3px; font-weight: 600; }
.cm-msg {
  position: relative; z-index: 1; flex: none;
  display: inline-flex; align-items: center; gap: 5px;
  height: 36px; padding: 0 13px; border-radius: 999px;
  background: rgba(255, 255, 255, 0.66);
  border: 1px solid rgba(255, 255, 255, 0.8);
  color: var(--ink); font-size: 12px; font-weight: 800;
  box-shadow: 0 6px 14px rgba(60, 86, 20, 0.12);
}
.cm-msg:active { background: rgba(255, 255, 255, 0.9); }
.cm-msg .reddot {
  position: absolute; top: -5px; right: -5px;
  min-width: 17px; height: 17px; padding: 0 4px; border-radius: 999px;
  background: #be4a3c; color: #fff; font-size: 9.5px; font-style: normal;
  font-weight: 800; display: grid; place-items: center;
  border: 1.5px solid #fff; box-sizing: content-box;
}

/* ---------- 搜索框 ---------- */
.cm-search {
  display: flex; align-items: center; gap: 8px;
  margin: 0 14px 10px; padding: 0 12px; height: 44px;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 16px;
  color: var(--muted);
  box-shadow: 0 6px 16px rgba(28, 36, 22, 0.05);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.cm-search:focus-within {
  border-color: var(--teal-dk);
  box-shadow: 0 0 0 3px rgba(194, 224, 124, 0.28);
}
.cm-search-input {
  flex: 1; min-width: 0; border: none; outline: none; background: transparent;
  font-size: 13.5px; color: var(--ink); -webkit-appearance: none; appearance: none;
}
.cm-search-input::placeholder { color: #9aa38f; }
.cm-search-input::-webkit-search-cancel-button,
.cm-search-input::-webkit-search-decoration { -webkit-appearance: none; display: none; }
.cm-search-clear {
  width: 26px; height: 26px; border-radius: 50%; flex: none;
  display: grid; place-items: center;
  background: var(--soft); color: var(--muted);
}

/* ---------- 分段 + 找朋友 ---------- */
.bar {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 14px; margin-bottom: 2px;
}
.find-btn {
  display: inline-flex; align-items: center; gap: 4px;
  height: 34px; padding: 0 12px; border-radius: 999px;
  background: #fff; border: 1px solid var(--line);
  font-size: 12px; font-weight: 700; color: var(--ink-2);
  box-shadow: 0 4px 10px rgba(28, 36, 22, 0.04);
}
.find-btn:active { background: var(--mint); }

/* ---------- 信息流 ---------- */
.feed { display: flex; flex-direction: column; gap: 10px; padding-top: 10px; }
.empty-t { font-size: 13.5px; font-weight: 800; color: var(--ink); }
.mc-empty .s-hint { max-width: 240px; line-height: 1.6; }

/* ---------- 搜索结果 ---------- */
.search-body { display: flex; flex-direction: column; gap: 14px; padding-top: 2px; }
.sr-sec { display: flex; flex-direction: column; gap: 8px; }
.sr-head {
  display: flex; align-items: center; gap: 6px;
  margin: 0 2px; font-size: 13px; font-weight: 800; color: var(--ink);
}
.sr-head em { font-style: normal; font-size: 10.5px; color: var(--muted); font-weight: 600; }
.sr-ic {
  width: 24px; height: 24px; border-radius: 9px;
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--mint); color: #5d7c1f;
}
.sr-card { padding: 4px 14px; }
.u-item { gap: 10px; padding: 11px 0; }
.u-item .mc-col { cursor: pointer; }
.u-bio {
  font-size: 11.5px; color: var(--muted); margin-top: 2px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.sk-head { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; }
.sk-col { flex: 1; min-width: 0; }
.sk-col .mc-sk-line { margin-top: 0; }
.sk-col .mc-sk-line + .mc-sk-line { margin-top: 7px; }
</style>
