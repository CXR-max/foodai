<script setup lang="ts">
// 聊天窗口：轮询拉新消息（不引 WebSocket，避免为了一个私聊再加一套连接管理）
import '@/styles/community.css'
import AppIcon from '@/components/AppIcon.vue'
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import * as api from '@/api/community'
import type { Author, ChatMessage } from '@/api/community'
import { assetUrl } from '@/api/http'
import { avatarColor, chatTime, initial } from '@/utils/community'

const route = useRoute()
const router = useRouter()
const cid = Number(route.params.id)

const peer = ref<Author | null>(null)
const list = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const loading = ref(true)
const hasMore = ref(false)
const bottom = ref<HTMLElement>()
let poll: number | undefined

async function scrollBottom() {
  await nextTick()
  bottom.value?.scrollIntoView({ block: 'end' })
}

async function loadLatest() {
  const res = await api.getMessages(cid)
  peer.value = res.peer
  list.value = res.items
  hasMore.value = res.has_more
  await scrollBottom()
  api.readConversation(cid).catch(() => {})
}

async function loadOlder() {
  const first = list.value[0]
  if (!first) return
  const res = await api.getMessages(cid, first.id)
  list.value = [...res.items, ...list.value]
  hasMore.value = res.has_more
}

async function pollNew() {
  if (document.hidden) return
  try {
    const res = await api.getMessages(cid)
    const lastOld = list.value[list.value.length - 1]?.id || 0
    const fresh = res.items.filter(m => m.id > lastOld)
    if (fresh.length) {
      list.value = [...list.value, ...fresh]
      await scrollBottom()
      if (fresh.some(m => !m.is_mine)) api.readConversation(cid).catch(() => {})
    }
  } catch { /* 轮询失败静默 */ }
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  sending.value = true
  try {
    const m = await api.sendMessage(cid, text)
    list.value = [...list.value, m]
    input.value = ''
    await scrollBottom()
  } catch { /* 已提示 */ } finally {
    sending.value = false
  }
}

onMounted(async () => {
  try {
    await loadLatest()
  } catch {
    router.back()
  } finally {
    loading.value = false
  }
  poll = window.setInterval(pollNew, 4000)
})

onBeforeUnmount(() => { if (poll) clearInterval(poll) })
</script>

<template>
  <div class="mc-page immersive">
    <div class="mc-top">
      <button class="mc-back" aria-label="返回" @click="router.back()"><AppIcon name="back" :size="22" :stroke="2" /></button>
      <div class="mc-top-title" @click="peer && router.push(`/m/user/${peer.uid}`)">
        {{ peer?.nickname || '聊天' }}
        <span v-if="peer" class="uid">#{{ peer.uid }}</span>
      </div>
      <button v-if="peer" class="mc-top-act" @click="router.push(`/m/user/${peer.uid}`)">主页</button>
    </div>

    <div v-if="loading" class="mc-loading">加载中…</div>

    <div v-else class="mc-chat">
      <!-- 消息少时贴着输入框显示，多时从顶部正常滚动 -->
      <div class="push" />
      <button v-if="hasMore" class="mc-btn ghost sm" style="align-self: center" @click="loadOlder">
        查看更早的消息
      </button>

      <div v-for="m in list" :key="m.id" class="mc-msg" :class="{ me: m.is_mine }">
        <div
          v-if="!m.is_mine" class="mc-av sm"
          :style="{ background: avatarColor(peer?.uid || 0) }"
        >
          <img v-if="peer?.avatar_url" :src="assetUrl(peer.avatar_url)" alt="">
          <template v-else>{{ initial(peer?.nickname) }}</template>
        </div>
        <div>
          <div class="mc-bubble">{{ m.body }}</div>
          <div class="mc-msg-time" :style="{ textAlign: m.is_mine ? 'right' : 'left' }">
            {{ chatTime(m.created_at) }}
          </div>
        </div>
      </div>

      <div v-if="!list.length" class="mc-empty">
        <span class="big"><AppIcon name="message" :size="26" :stroke="1.8" /></span>
        打个招呼开始聊天吧
        <span class="s-hint">消息只有你们两个人能看到</span>
      </div>
      <div ref="bottom" style="height: 1px" />
    </div>

    <div class="mc-inputbar">
      <input
        v-model="input" class="mc-field" placeholder="发消息…" maxlength="1000"
        @keyup.enter="send"
      >
      <button class="mc-send" :disabled="!input.trim() || sending" aria-label="发送消息" @click="send">
        <AppIcon name="send" :size="18" :stroke="1.9" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.mc-top-title { cursor: pointer; }
.uid { font-size: 11px; color: var(--muted); font-weight: 600; margin-left: 4px; }
/* 顶栏 50px + 输入条，撑满一屏，少量消息时贴在底部 */
.mc-chat { min-height: calc(100vh - 50px); }
.push { flex: 1 1 auto; min-height: 0; }
</style>
