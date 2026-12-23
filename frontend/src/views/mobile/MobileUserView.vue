<script setup lang="ts">
// 用户主页：从帖子点头像/昵称进来，也可以搜号码进来
// 关系不同按钮不同：加好友 / 已申请 / 同意 / 发消息；陌生人也能看公开动态
import '@/styles/community.css'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as api from '@/api/community'
import type { Post, UserProfile } from '@/api/community'
import PostCard from '@/components/community/PostCard.vue'
import { assetUrl } from '@/api/http'
import { avatarColor, initial } from '@/utils/community'

const route = useRoute()
const router = useRouter()
const uid = Number(route.params.uid)

const me = ref<UserProfile | null>(null)
const posts = ref<Post[]>([])
const loading = ref(true)
const busy = ref(false)

const relation = computed(() => me.value?.relation || 'none')
const actionText = computed(() => ({
  none: '加好友',
  outgoing: '已申请',
  incoming: '同意',
  friend: '发消息',
  self: '编辑资料',
}[relation.value] as string))

async function load() {
  loading.value = true
  try {
    me.value = await api.getUserProfile(uid)
    const res = await api.getFeed({ author_uid: uid, limit: 20 })
    posts.value = res.items
  } catch {
    router.back()
  } finally {
    loading.value = false
  }
}

async function act() {
  if (!me.value || busy.value) return
  busy.value = true
  try {
    if (relation.value === 'self') {
      router.push('/m/me')
    } else if (relation.value === 'friend') {
      const conv = await api.openConversation(uid)
      router.push(`/m/chat/${conv.conversation_id}`)
    } else if (relation.value === 'outgoing') {
      ElMessage.info('已发送申请，等对方同意')
    } else {
      // none / incoming：后端在「对方已申请我」时会直接互加
      const res = await api.sendFriendRequest(uid)
      if (res.status === 'friend') {
        ElMessage.success('已经是好友了')
        await load()
      } else {
        ElMessage.success('申请已发送')
        me.value.relation = 'outgoing'
      }
    }
  } catch { /* 已提示 */ } finally {
    busy.value = false
  }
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

onMounted(load)
</script>

<template>
  <div class="mc-page immersive">
    <div class="mc-top">
      <button class="mc-back" @click="router.back()">‹</button>
      <div class="mc-top-title">主页</div>
    </div>

    <div v-if="loading" class="mc-loading">加载中…</div>

    <template v-else-if="me">
      <section class="mc-wrap" style="padding-top: 12px">
        <div class="mc-card head">
          <div class="mc-row">
            <div class="mc-av lg" :style="{ background: avatarColor(me.uid) }">
              <img v-if="me.avatar_url" :src="assetUrl(me.avatar_url)" alt="">
              <template v-else>{{ initial(me.nickname) }}</template>
            </div>
            <div class="mc-col">
              <div class="name">{{ me.nickname }}</div>
              <div class="uid">#{{ me.uid }}</div>
              <div v-if="me.bio" class="bio">{{ me.bio }}</div>
            </div>
          </div>

          <div class="stats">
            <div><b>{{ me.post_count }}</b><span>动态</span></div>
            <div><b>{{ me.like_count }}</b><span>获赞</span></div>
            <div><b>{{ me.friend_count }}</b><span>好友</span></div>
          </div>

          <button class="mc-btn primary block" :disabled="busy" @click="act">{{ actionText }}</button>
        </div>
      </section>

      <div class="mc-wrap sec">
        <h2>TA 的动态</h2>
      </div>

      <div class="mc-wrap" style="display: flex; flex-direction: column; gap: 10px">
        <PostCard
          v-for="p in posts" :key="p.id" :post="p"
          @like="onLike" @comment="router.push(`/m/post/${p.id}`)"
          @open="router.push(`/m/post/${p.id}`)" @remove="() => {}"
        />
        <div v-if="!posts.length" class="mc-empty">
          {{ relation === 'friend' || relation === 'self' ? '还没有发过动态' : 'TA 的动态仅好友可见' }}
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.head { padding: 18px 16px 14px; }
.name { font-size: 18px; font-weight: 800; letter-spacing: -0.02em; }
.uid { font-size: 12px; color: var(--muted); margin-top: 1px; font-variant-numeric: tabular-nums; }
.bio { font-size: 12.5px; color: var(--ink-2); margin-top: 6px; line-height: 1.55; }
.stats {
  display: flex; gap: 26px; margin: 16px 0 14px; padding-top: 14px;
  border-top: 1px dashed var(--line);
}
.stats div { display: flex; flex-direction: column; }
.stats b { font-size: 17px; font-weight: 800; letter-spacing: -0.02em; }
.stats span { font-size: 11px; color: var(--muted); }
.sec { margin-top: 18px; }
.sec h2 { font-size: 14px; font-weight: 800; }
</style>
