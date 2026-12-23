<script setup lang="ts">
// 找人 / 加好友 / 好友列表
// 搜索支持昵称、用户名、6 位号码；号码是唯一标识，重名时靠它区分
import '@/styles/community.css'
import AppIcon from '@/components/AppIcon.vue'
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as api from '@/api/community'
import type { FriendItem, FriendRequestItem, UserCard } from '@/api/community'
import { assetUrl } from '@/api/http'
import { avatarColor, initial } from '@/utils/community'

const router = useRouter()
const keyword = ref('')
const results = ref<UserCard[]>([])
const searching = ref(false)
const requests = ref<FriendRequestItem[]>([])
const friends = ref<FriendItem[]>([])
const loading = ref(true)
const busyUid = ref(0)

let timer: number | undefined

async function loadBase() {
  loading.value = true
  try {
    const [r, f] = await Promise.all([api.getFriendRequests(), api.getFriends()])
    requests.value = r.items
    friends.value = f.items
  } catch { /* 已提示 */ } finally {
    loading.value = false
  }
}

watch(keyword, (v) => {
  if (timer) clearTimeout(timer)
  const key = v.trim()
  if (!key) { results.value = []; return }
  searching.value = true
  timer = window.setTimeout(async () => {
    try {
      results.value = (await api.searchUsers(key)).items
    } catch { /* 已提示 */ } finally {
      searching.value = false
    }
  }, 300)
})

async function add(u: UserCard) {
  if (busyUid.value) return
  busyUid.value = u.uid
  try {
    const res = await api.sendFriendRequest(u.uid)
    if (res.status === 'friend') {
      ElMessage.success('已加为好友')
      u.relation = 'friend'
      await loadBase()
    } else {
      ElMessage.success('申请已发送')
      u.relation = 'outgoing'
    }
  } catch { /* 已提示 */ } finally {
    busyUid.value = 0
  }
}

async function accept(req: FriendRequestItem) {
  try {
    await api.acceptFriendRequest(req.id)
    ElMessage.success('已同意')
    await loadBase()
  } catch { /* 已提示 */ }
}

async function reject(req: FriendRequestItem) {
  try {
    await api.rejectFriendRequest(req.id)
    requests.value = requests.value.filter(r => r.id !== req.id)
  } catch { /* 已提示 */ }
}

async function chat(uid: number) {
  try {
    const conv = await api.openConversation(uid)
    router.push(`/m/chat/${conv.conversation_id}`)
  } catch { /* 已提示 */ }
}

function relationText(u: UserCard) {
  if (u.relation === 'friend') return '已加'
  if (u.relation === 'outgoing') return '已申请'
  if (u.relation === 'incoming') return '同意'
  if (u.relation === 'self') return '自己'
  return '加好友'
}

onMounted(loadBase)
</script>

<template>
  <div class="mc-page immersive">
    <div class="mc-top">
      <button class="mc-back" aria-label="返回" @click="router.back()"><AppIcon name="back" :size="22" :stroke="2" /></button>
      <div class="mc-top-title">找人</div>
      <button class="mc-top-act" @click="router.push('/m/messages')">消息</button>
    </div>

    <div class="mc-wrap" style="padding-top: 10px">
      <label class="f-search">
        <AppIcon name="search" :size="17" :stroke="2" />
        <input v-model="keyword" placeholder="搜昵称 / 用户名 / 6 位号码">
      </label>
    </div>

    <!-- 搜索结果 -->
    <div v-if="keyword.trim()" class="mc-wrap sec">
      <h2>搜索「{{ keyword.trim() }}」</h2>
      <div v-if="searching" class="mc-loading">搜索中…</div>
      <div v-else-if="!results.length" class="mc-empty">
        <span class="big"><AppIcon name="search" :size="26" :stroke="1.8" /></span>
        没找到这个人，试试号码
        <span class="s-hint">可以搜昵称、用户名或主页上的 6 位号码</span>
      </div>
      <div v-else class="mc-card" style="margin-top: 8px">
        <div v-for="u in results" :key="u.uid" class="mc-item">
          <button
            class="mc-av sm" type="button" :aria-label="`${u.nickname} 的主页`"
            :style="{ background: avatarColor(u.uid) }"
            @click="router.push(`/m/user/${u.uid}`)"
          >
            <img v-if="u.avatar_url" :src="assetUrl(u.avatar_url)" alt="">
            <template v-else>{{ initial(u.nickname) }}</template>
          </button>
          <div class="mc-col u-link" @click="router.push(`/m/user/${u.uid}`)">
            <div class="mc-name"><span class="n">{{ u.nickname }}</span></div>
            <div class="mc-uid">#{{ u.uid }}{{ u.bio ? ` · ${u.bio}` : '' }}</div>
          </div>
          <button
            class="mc-btn sm" :class="u.relation === 'none' || u.relation === 'incoming' ? 'primary' : 'ghost'"
            :disabled="u.relation !== 'none' && u.relation !== 'incoming'"
            @click="add(u)"
          >
            {{ relationText(u) }}
          </button>
        </div>
      </div>
    </div>

    <template v-else>
      <!-- 待处理申请 -->
      <div v-if="requests.length" class="mc-wrap sec">
        <h2>好友申请 <span class="cnt">{{ requests.length }}</span></h2>
        <div class="mc-card" style="margin-top: 8px">
          <div v-for="r in requests" :key="r.id" class="mc-item">
            <div class="mc-av sm" :style="{ background: avatarColor(r.user.uid) }">
              <img v-if="r.user.avatar_url" :src="assetUrl(r.user.avatar_url)" alt="">
              <template v-else>{{ initial(r.user.nickname) }}</template>
            </div>
            <div class="mc-col">
              <div class="mc-name"><span class="n">{{ r.user.nickname }}</span></div>
              <div class="mc-uid">{{ r.message || `#${r.user.uid}` }}</div>
            </div>
            <button class="mc-btn sm ghost" @click="reject(r)">忽略</button>
            <button class="mc-btn sm primary" @click="accept(r)">
              <AppIcon name="check" :size="13" :stroke="2.2" /> 同意
            </button>
          </div>
        </div>
      </div>

      <!-- 好友列表 -->
      <div class="mc-wrap sec">
        <h2>我的好友 <span class="cnt">{{ friends.length }}</span></h2>
        <div v-if="loading" class="mc-loading">加载中…</div>
        <div v-else-if="!friends.length" class="mc-empty">
          <span class="big"><AppIcon name="users" :size="26" :stroke="1.8" /></span>
          还没有好友
          <span class="s-hint">用上面的搜索框加一个，互相监督打卡</span>
        </div>
        <div v-else class="mc-card" style="margin-top: 8px">
          <div v-for="f in friends" :key="f.uid" class="mc-item f-item" @click="chat(f.uid)">
            <div class="mc-av sm" :style="{ background: avatarColor(f.uid) }">
              <img v-if="f.avatar_url" :src="assetUrl(f.avatar_url)" alt="">
              <template v-else>{{ initial(f.nickname) }}</template>
            </div>
            <div class="mc-col">
              <div class="mc-name"><span class="n">{{ f.nickname }}</span></div>
              <div class="mc-uid">{{ f.last_message || `#${f.uid}` }}</div>
            </div>
            <span v-if="f.unread" class="mc-dot">{{ f.unread }}</span>
            <span v-else class="go-chat">
              发消息 <AppIcon name="chevron-right" :size="13" :stroke="2.2" />
            </span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.f-search {
  display: flex; align-items: center; gap: 8px;
  height: 44px; padding: 0 14px;
  background: #fff; border: 1px solid var(--line); border-radius: 16px;
  color: var(--muted);
  box-shadow: 0 4px 12px rgba(28, 36, 22, 0.04);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.f-search:focus-within {
  border-color: var(--teal-dk);
  box-shadow: 0 0 0 3px rgba(194, 224, 124, 0.25);
}
.f-search input {
  flex: 1; min-width: 0; height: 100%;
  border: none; outline: none; background: transparent;
  font-size: 14px; color: var(--ink);
}
.f-search input::placeholder { color: #9aa38f; }
.u-link { cursor: pointer; }
.sec { margin-top: 16px; }
.sec h2 { font-size: 14px; font-weight: 800; display: flex; align-items: center; gap: 6px; }
.cnt { font-size: 11.5px; color: var(--muted); font-weight: 600; }
.mc-item { gap: 8px; }
.f-item { cursor: pointer; }
.f-item:active { background: var(--soft); }
.go-chat {
  flex: none; display: inline-flex; align-items: center; gap: 1px;
  height: 26px; padding: 0 9px 0 10px; border-radius: 999px;
  background: var(--soft); border: 1px solid var(--line);
  font-size: 11.5px; font-weight: 700; color: var(--ink-2);
}
</style>
