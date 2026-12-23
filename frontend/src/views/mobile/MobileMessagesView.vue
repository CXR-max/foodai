<script setup lang="ts">
// 消息列表：一对一私聊会话（好友之间才能聊）
import '@/styles/community.css'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as api from '@/api/community'
import type { Conversation } from '@/api/community'
import { assetUrl } from '@/api/http'
import { avatarColor, initial, timeAgo } from '@/utils/community'

const router = useRouter()
const items = ref<Conversation[]>([])
const loading = ref(true)

onMounted(async () => {
  try {
    items.value = (await api.getConversations()).items
  } catch { /* 已提示 */ } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="mc-page immersive">
    <div class="mc-top">
      <button class="mc-back" @click="router.back()">‹</button>
      <div class="mc-top-title">消息</div>
      <button class="mc-top-act" @click="router.push('/m/friends')">找人</button>
    </div>

    <div class="mc-wrap" style="padding-top: 10px">
      <div v-if="loading" class="mc-loading">加载中…</div>
      <div v-else-if="!items.length" class="mc-empty">
        <span class="big">💬</span>
        还没有聊天，加个好友聊两句
        <div style="margin-top: 14px">
          <button class="mc-btn primary" @click="router.push('/m/friends')">去找人</button>
        </div>
      </div>
      <div v-else class="mc-card">
        <div
          v-for="c in items" :key="c.id" class="mc-item"
          @click="router.push(`/m/chat/${c.id}`)"
        >
          <div class="mc-av" :style="{ background: avatarColor(c.peer.uid) }">
            <img v-if="c.peer.avatar_url" :src="assetUrl(c.peer.avatar_url)" alt="">
            <template v-else>{{ initial(c.peer.nickname) }}</template>
          </div>
          <div class="mc-col">
            <div class="mc-name">
              <span class="n">{{ c.peer.nickname }}</span>
              <span class="mc-badge">#{{ c.peer.uid }}</span>
            </div>
            <div class="mc-uid one-line">{{ c.last_message || '还没有消息' }}</div>
          </div>
          <div class="right">
            <div class="t">{{ timeAgo(c.last_message_at) }}</div>
            <span v-if="c.unread" class="mc-dot">{{ c.unread }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.right { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; }
.right .t { font-size: 11px; color: var(--muted); }
.one-line { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
