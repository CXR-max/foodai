<script setup lang="ts">
// 帖子详情：正文 + 评论
// 评论默认折叠（只给高赞，最多 3 条；没高赞就给最新），点开后可在「最新 / 点赞」之间切换
import '@/styles/community.css'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as api from '@/api/community'
import type { Comment, CommentMode, Post, Reply } from '@/api/community'
import PostCard from '@/components/community/PostCard.vue'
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

const title = computed(() => `${total.value} 条评论`)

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
  replyTarget.value = { rootId, userId: c.author.id, name: c.author.nickname }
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
  <div class="mc-page immersive">
    <div class="mc-top">
      <button class="mc-back" @click="router.back()">‹</button>
      <div class="mc-top-title">动态</div>
      <button v-if="post" class="mc-top-act" @click="router.push(`/m/user/${post.author.uid}`)">
        看主页
      </button>
    </div>

    <div class="mc-wrap" style="padding-top: 10px">
      <PostCard
        v-if="post" :post="post" detail
        @like="onLike" @comment="() => {}" @open="() => {}" @remove="() => router.back()"
      />
    </div>

    <section class="mc-wrap cbar">
      <h2 class="h">{{ title }}</h2>
      <div v-if="mode !== 'preview'" class="mc-sorts">
        <button class="mc-sort" :class="{ on: mode === 'latest' }" @click="switchMode('latest')">最新</button>
        <button class="mc-sort" :class="{ on: mode === 'hot' }" @click="switchMode('hot')">点赞</button>
      </div>
    </section>

    <section class="mc-wrap">
      <div v-if="!comments.length && !loading" class="mc-empty">还没有评论，来说两句</div>

      <div v-else class="mc-card">
        <div v-for="c in comments" :key="c.id" class="mc-cmt">
          <div class="mc-av sm" :style="{ background: avatarColor(c.author.uid) }">
            <img v-if="c.author.avatar_url" :src="assetUrl(c.author.avatar_url)" alt="">
            <template v-else>{{ initial(c.author.nickname) }}</template>
          </div>
          <div class="mc-cmt-body">
            <div class="mc-name">
              <span class="n" @click="router.push(`/m/user/${c.author.uid}`)">{{ c.author.nickname }}</span>
              <span class="mc-badge">#{{ c.author.uid }}</span>
            </div>
            <p class="mc-cmt-text">{{ c.body }}</p>
            <div class="mc-cmt-meta">
              <span class="t">{{ timeAgo(c.created_at) }}</span>
              <button class="mc-cmt-act" :class="{ on: c.liked }" @click="likeComment(c)">
                {{ c.liked ? '♥' : '♡' }}{{ c.like_count || '' }}
              </button>
              <button class="mc-cmt-act" @click="startReply(c)">回复</button>
              <button v-if="c.is_mine || post?.is_mine" class="mc-cmt-act" @click="removeComment(c)">删除</button>
            </div>

            <div v-if="c.reply_count" class="mc-replybox">
              <div v-for="r in c.replies" :key="r.id" class="mc-reply">
                <span class="who">{{ r.author.nickname }}</span>
                <template v-if="r.reply_to && r.reply_to.id !== r.author.id">
                  <span style="color: var(--muted)"> 回复 </span>
                  <span class="who">{{ r.reply_to.nickname }}</span>
                </template>
                ：{{ r.body }}
                <button class="mc-cmt-act" style="margin-left: 6px" @click="likeComment(r)">
                  {{ r.liked ? '♥' : '♡' }}{{ r.like_count || '' }}
                </button>
                <button class="mc-cmt-act" style="margin-left: 6px" @click="startReply(r)">回复</button>
              </div>
              <button v-if="c.reply_count > c.replies.length" class="mc-reply-more" @click="expandReplies(c)">
                查看全部 {{ c.reply_count }} 条回复
              </button>
            </div>
          </div>
        </div>
      </div>

      <button
        v-if="mode === 'preview' && total > comments.length"
        class="mc-btn ghost block" style="margin-top: 10px"
        @click="expand"
      >
        查看全部 {{ total }} 条评论
      </button>
      <button
        v-else-if="mode !== 'preview' && hasMore"
        class="mc-btn ghost block" style="margin-top: 10px"
        :disabled="loading" @click="loadComments(false)"
      >
        {{ loading ? '加载中…' : '加载更多' }}
      </button>
      <div style="height: 70px" />
    </section>

    <div class="mc-inputbar">
      <div style="flex: 1; min-width: 0">
        <div v-if="replyTarget" class="mc-replyto">
          回复 @{{ replyTarget.name }}
          <button style="margin-left: auto; font-weight: 800" @click="replyTarget = null">×</button>
        </div>
        <input
          id="cmt-input" v-model="input" class="mc-field"
          :placeholder="replyTarget ? `回复 ${replyTarget.name}` : '说点什么…'"
          maxlength="500" @keyup.enter="send"
        >
      </div>
      <button class="mc-send" :disabled="!input.trim() || sending" @click="send">发送</button>
    </div>
  </div>
</template>

<style scoped>
.cbar { display: flex; align-items: center; justify-content: space-between; margin-top: 16px; }
.cbar .h { font-size: 14.5px; font-weight: 800; }
.mc-cmt:first-of-type { padding-top: 6px; }
</style>
