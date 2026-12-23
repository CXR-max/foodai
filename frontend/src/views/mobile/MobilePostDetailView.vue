<script setup lang="ts">
// 帖子详情：正文 + 评论
// 评论默认折叠（只给高赞，最多 3 条；没高赞就给最新），点开后可在「最新 / 点赞」之间切换
import '@/styles/community.css'
import { nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as api from '@/api/community'
import type { Comment, CommentMode, Post, Reply } from '@/api/community'
import PostCard from '@/components/community/PostCard.vue'
import AppIcon from '@/components/AppIcon.vue'
import { assetUrl } from '@/api/http'
import { avatarColor, initial, timeAgo } from '@/utils/community'

const route = useRoute()
const router = useRouter()
const postId = Number(route.params.id)

const post = ref<Post | null>(null)
const comments = ref<Comment[]>([])
const mode = ref<CommentMode>('preview')
const page = ref(1)
const total = ref(0)
const hasMore = ref(false)
const loading = ref(false)
const input = ref('')
const replyTarget = ref<{ rootId: number; userId: number; name: string } | null>(null)
const sending = ref(false)

async function loadPost() {
  try {
    post.value = await api.getPost(postId)
  } catch {
    router.back()
  }
}

async function loadComments(reset = true) {
  if (loading.value) return
  loading.value = true
  try {
    const res = await api.getComments(postId, {
      mode: mode.value,
      page: reset ? 1 : page.value + 1,
    })
    comments.value = reset ? res.items : [...comments.value, ...res.items]
    total.value = res.total
    hasMore.value = res.has_more
    page.value = reset ? 1 : page.value + 1
    if (post.value) post.value.comment_count = res.total
  } catch { /* 已提示 */ } finally {
    loading.value = false
  }
}

function expand() {
  mode.value = 'latest'
  loadComments(true)
}

function switchMode(m: 'latest' | 'hot') {
  if (mode.value === m) return
  mode.value = m
  loadComments(true)
}

async function onLike(post: Post) {
  const snap = { liked: post.liked, n: post.like_count }
  post.liked = !post.liked
  post.like_count += post.liked ? 1 : -1
  try {
    const res = await api.likePost(post.id)
    post.liked = res.liked
    post.like_count = res.like_count
  } catch {
    post.liked = snap.liked
    post.like_count = snap.n
  }
}

async function likeComment(c: Comment | Reply) {
  const snap = { liked: c.liked, n: c.like_count }
  c.liked = !c.liked
  c.like_count += c.liked ? 1 : -1
  try {
    const res = await api.likeComment(c.id)
    c.liked = res.liked
    c.like_count = res.like_count
  } catch {
    c.liked = snap.liked
    c.like_count = snap.n
  }
}

function startReply(c: Comment | Reply) {
  const rootId = 'parent_id' in c && c.parent_id ? c.parent_id : c.id
  const author = c.author as { id?: number; uid?: number; nickname: string }
  replyTarget.value = { rootId, userId: author.id ?? author.uid ?? 0, name: author.nickname }
  nextTick(() => document.getElementById('cmt-input')?.focus())
}

async function expandReplies(c: Comment) {
  try {
    const res = await api.getReplies(c.id, 1)
    c.replies = res.items as Reply[]
  } catch { /* 已提示 */ }
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  sending.value = true
  try {
    await api.addComment(postId, text, replyTarget.value?.rootId, replyTarget.value?.userId)
    input.value = ''
    replyTarget.value = null
    await loadComments(true)
  } catch { /* 已提示 */ } finally {
    sending.value = false
  }
}

async function removeComment(c: Comment) {
  try {
    await ElMessageBox.confirm('删除后不可恢复', '删除这条评论？', {
      confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
    })
    await api.deleteComment(c.id)
    comments.value = comments.value.filter(x => x.id !== c.id)
    total.value = Math.max(0, total.value - 1)
    ElMessage.success('已删除')
  } catch { /* 取消 */ }
}

onMounted(async () => {
  await Promise.all([loadPost(), loadComments(true)])
})
</script>

<template>
  <div class="mc-page immersive has-bar">
    <div class="mc-top">
      <button class="mc-back" type="button" aria-label="返回" @click="router.back()">
        <AppIcon name="back" :size="19" :stroke="2.1" />
      </button>
      <div class="mc-top-title">动态详情</div>
      <button v-if="post" class="mc-top-act" type="button" @click="router.push(`/m/user/${post.author.uid}`)">
        <AppIcon name="user" :size="14" :stroke="1.9" /> 看主页
      </button>
    </div>

    <div class="mc-wrap" style="padding-top: 4px">
      <PostCard
        v-if="post" :post="post" detail
        @like="onLike" @comment="() => {}" @open="() => {}" @remove="() => router.back()"
        @user="router.push(`/m/user/${post.author.uid}`)"
      />
    </div>

    <section class="mc-wrap cbar">
      <div class="cbar-l">
        <span class="cbar-ic"><AppIcon name="comment" :size="14" :stroke="1.9" /></span>
        <h2>评论<span v-if="total" class="cnt">{{ total }}</span></h2>
      </div>
      <div v-if="mode !== 'preview'" class="mc-sorts">
        <button class="mc-sort" :class="{ on: mode === 'latest' }" type="button" @click="switchMode('latest')">最新</button>
        <button class="mc-sort" :class="{ on: mode === 'hot' }" type="button" @click="switchMode('hot')">点赞</button>
      </div>
    </section>

    <section class="mc-wrap">
      <div v-if="!comments.length && !loading" class="mc-card cmt-empty">
        <div class="mc-empty">
          <span class="big"><AppIcon name="comment" :size="26" :stroke="1.8" /></span>
          <b class="et">还没有评论</b>
          <div class="s-hint">来说两句，给 TA 一点鼓励</div>
        </div>
      </div>

      <div v-else class="mc-card cmt-card">
        <div v-for="c in comments" :key="c.id" class="mc-cmt">
          <button class="mc-av sm" type="button" :style="{ background: avatarColor(c.author.uid) }" @click="router.push(`/m/user/${c.author.uid}`)">
            <img v-if="c.author.avatar_url" :src="assetUrl(c.author.avatar_url)" alt="">
            <template v-else>{{ initial(c.author.nickname) }}</template>
          </button>
          <div class="mc-cmt-body">
            <div class="mc-name">
              <span class="n" role="button" tabindex="0" @click="router.push(`/m/user/${c.author.uid}`)" @keydown.enter.prevent="router.push(`/m/user/${c.author.uid}`)">{{ c.author.nickname }}</span>
              <span class="mc-badge">#{{ c.author.uid }}</span>
            </div>
            <p class="mc-cmt-text">{{ c.body }}</p>
            <div class="mc-cmt-meta">
              <span class="t">{{ timeAgo(c.created_at) }}</span>
              <button class="mc-cmt-act" :class="{ on: c.liked }" type="button" @click="likeComment(c)">
                <AppIcon :name="c.liked ? 'heart_fill' : 'heart'" :size="13" :stroke="1.9" />{{ c.like_count || '赞' }}
              </button>
              <button class="mc-cmt-act" type="button" @click="startReply(c)">回复</button>
              <button v-if="c.is_mine || post?.is_mine" class="mc-cmt-act danger" type="button" @click="removeComment(c)">删除</button>
            </div>

            <div v-if="c.reply_count" class="mc-replybox">
              <div v-for="r in c.replies" :key="r.id" class="mc-reply">
                <span class="who">{{ r.author.nickname }}</span>
                <template v-if="r.reply_to && r.reply_to.id !== r.author.id">
                  <span class="to"> 回复 </span>
                  <span class="who">{{ r.reply_to.nickname }}</span>
                </template>
                ：{{ r.body }}
                <button class="mc-cmt-act r-act" :class="{ on: r.liked }" type="button" @click="likeComment(r)">
                  <AppIcon :name="r.liked ? 'heart_fill' : 'heart'" :size="12" :stroke="1.9" />{{ r.like_count || '' }}
                </button>
                <button class="mc-cmt-act r-act" type="button" @click="startReply(r)">回复</button>
              </div>
              <button v-if="c.reply_count > c.replies.length" class="mc-reply-more" type="button" @click="expandReplies(c)">
                查看全部 {{ c.reply_count }} 条回复
              </button>
            </div>
          </div>
        </div>
      </div>

      <button
        v-if="mode === 'preview' && total > comments.length"
        class="mc-btn ghost block more-btn"
        type="button" @click="expand"
      >
        查看全部 {{ total }} 条评论
      </button>
      <button
        v-else-if="mode !== 'preview' && hasMore"
        class="mc-btn ghost block more-btn"
        type="button" :disabled="loading" @click="loadComments(false)"
      >
        {{ loading ? '加载中…' : '加载更多' }}
      </button>
    </section>

    <div class="mc-inputbar">
      <div class="ibar-main">
        <div v-if="replyTarget" class="mc-replyto">
          回复 @{{ replyTarget.name }}
          <button class="rt-x" type="button" aria-label="取消回复" @click="replyTarget = null">
            <AppIcon name="close" :size="12" :stroke="2.2" />
          </button>
        </div>
        <input
          id="cmt-input" v-model="input" class="mc-field"
          :placeholder="replyTarget ? `回复 ${replyTarget.name}…` : '说点什么…'"
          maxlength="500" enterkeyhint="send" @keyup.enter="send"
        >
      </div>
      <button class="mc-send" type="button" aria-label="发送评论" :disabled="!input.trim() || sending" @click="send">
        <AppIcon name="send" :size="18" :stroke="1.9" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.cbar {
  display: flex; align-items: center; justify-content: space-between;
  margin-top: 16px; margin-bottom: 8px;
}
.cbar-l { display: flex; align-items: center; gap: 6px; }
.cbar-ic {
  width: 24px; height: 24px; border-radius: 9px;
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--mint); color: #5d7c1f;
}
.cbar h2 { font-size: 14px; font-weight: 800; color: var(--ink); display: inline-flex; align-items: baseline; gap: 4px; }
.cbar .cnt { font-size: 11px; font-weight: 700; color: var(--muted); }
.cmt-card { padding: 2px 14px; }
.cmt-empty { padding: 0; }
.et { font-size: 13px; font-weight: 800; color: var(--ink); }
.cmt-card .mc-cmt:first-child { border-top: none; }
.mc-cmt-act.danger { color: var(--red); }
.mc-reply .to { color: var(--muted); }
.mc-reply .r-act { margin-left: 6px; vertical-align: -1px; }
.more-btn { margin-top: 10px; }
.ibar-main { flex: 1; min-width: 0; }
.rt-x {
  margin-left: auto; width: 18px; height: 18px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  background: rgba(23, 26, 20, 0.08); color: var(--ink-2);
}
.cmt-card .mc-av { cursor: pointer; }
</style>
