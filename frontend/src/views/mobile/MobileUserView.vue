<script setup lang="ts">
// 用户主页：从帖子点头像/昵称进来，也可以搜号码进来
// 关系不同按钮不同：加好友 / 已申请 / 同意 / 发消息 / 编辑资料；陌生人也能看公开动态
import '@/styles/community.css'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as api from '@/api/community'
import type { Post, UserProfile } from '@/api/community'
import PostCard from '@/components/community/PostCard.vue'
import AppIcon from '@/components/AppIcon.vue'
import { assetUrl } from '@/api/http'
import { avatarColor, initial } from '@/utils/community'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const uid = Number(route.params.uid)

const me = ref<UserProfile | null>(null)
const posts = ref<Post[]>([])
const loading = ref(true)
const busy = ref(false)

const relation = computed(() => me.value?.relation || 'none')
const isSelf = computed(() => relation.value === 'self')
const actionText = computed(() => ({
  none: '加好友',
  outgoing: '已申请',
  incoming: '同意',
  friend: '发消息',
  self: '编辑资料',
}[relation.value] as string))
const actionIcon = computed(() => ({
  none: 'plus',
  outgoing: 'clock',
  incoming: 'check',
  friend: 'message',
  self: 'edit',
}[relation.value] as string))
const ctaTip = computed(() => ({
  none: '加为好友后可直接聊天、看全部动态',
  outgoing: '已发送申请，对方通过后即可聊天',
  incoming: '对方已申请加你，点「同意」直接成为好友',
  friend: '已是好友，点上面直接进入聊天',
  self: '点头像可换头像，昵称与个性签名会同步展示给好友',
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

// ---------- 编辑资料（仅本人）：头像 / 昵称 / 个性签名 ----------
const editOpen = ref(false)
const editNick = ref('')
const editBio = ref('')
const editFile = ref<File | null>(null)
const editPreview = ref('')
const saving = ref(false)
const avatarInput = ref<HTMLInputElement>()

function openEdit() {
  if (!me.value) return
  editNick.value = me.value.nickname || ''
  editBio.value = me.value.bio || ''
  editFile.value = null
  editPreview.value = me.value.avatar_url ? assetUrl(me.value.avatar_url) : ''
  editOpen.value = true
}

function closeEdit() {
  if (saving.value) return
  editOpen.value = false
}

function pickAvatar(e: Event) {
  const input = e.target as HTMLInputElement
  const f = (input.files || [])[0]
  input.value = ''
  if (!f) return
  if (!f.type.startsWith('image/')) {
    ElMessage.warning('请选择 jpg / png / webp 图片')
    return
  }
  if (f.size > 8 * 1024 * 1024) {
    ElMessage.warning('图片太大了，换一张 8MB 以内的')
    return
  }
  if (editPreview.value.startsWith('blob:')) URL.revokeObjectURL(editPreview.value)
  editFile.value = f
  editPreview.value = URL.createObjectURL(f)
}

async function saveEdit() {
  if (saving.value) return
  const nickname = editNick.value.trim()
  if (!nickname) {
    ElMessage.warning('昵称不能为空')
    return
  }
  saving.value = true
  try {
    if (editFile.value) {
      await api.uploadAvatar(editFile.value)
      editFile.value = null
    }
    const r = await api.updateMe({ nickname, bio: editBio.value.trim() })
    await auth.fetchMe().catch(() => {})
    ElMessage.success('资料已更新')
    editOpen.value = false
    await load()
    if (r.nickname) editNick.value = r.nickname
  } catch { /* 拦截器已提示 */ } finally {
    saving.value = false
  }
}

async function act() {
  if (!me.value || busy.value) return
  if (relation.value === 'self') {
    openEdit()
    return
  }
  busy.value = true
  try {
    if (relation.value === 'friend') {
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
onBeforeUnmount(() => {
  if (editPreview.value.startsWith('blob:')) URL.revokeObjectURL(editPreview.value)
})
</script>

<template>
  <div class="mc-page immersive">
    <div class="mc-top">
      <button class="mc-back" aria-label="返回" @click="router.back()"><AppIcon name="back" :size="22" :stroke="2" /></button>
      <div class="mc-top-title">{{ isSelf ? '我的主页' : '主页' }}</div>
    </div>

    <div v-if="loading" class="mc-loading">加载中…</div>

    <template v-else-if="me">
      <section class="mc-wrap" style="padding-top: 12px">
        <div class="mc-card head">
          <div class="mc-row">
            <button
              class="mc-av lg" :class="{ 'av-edit': isSelf }"
              :style="{ background: avatarColor(me.uid) }"
              :aria-label="isSelf ? '更换头像' : undefined" :disabled="!isSelf"
              @click="isSelf && openEdit()"
            >
              <img v-if="me.avatar_url" :src="assetUrl(me.avatar_url)" alt="">
              <template v-else>{{ initial(me.nickname) }}</template>
              <span v-if="isSelf" class="av-cam"><AppIcon name="camera" :size="13" :stroke="2.2" /></span>
            </button>
            <div class="mc-col">
              <div class="name">{{ me.nickname }}</div>
              <div class="uid">#{{ me.uid }}</div>
              <div v-if="me.bio" class="bio">{{ me.bio }}</div>
              <div v-else-if="isSelf" class="bio bio-empty">还没有个性签名，点编辑资料写一句吧</div>
            </div>
          </div>

          <div class="stats">
            <div><b>{{ me.post_count }}</b><span>动态</span></div>
            <div><b>{{ me.like_count }}</b><span>获赞</span></div>
            <div><b>{{ me.friend_count }}</b><span>好友</span></div>
          </div>

          <button class="mc-btn primary block cta-btn" :disabled="busy" @click="act">
            <AppIcon :name="actionIcon" :size="18" :stroke="2" /> {{ actionText }}
          </button>
          <p v-if="ctaTip" class="cta-tip">{{ ctaTip }}</p>
        </div>
      </section>

      <div class="mc-wrap sec">
        <h2><span class="sec-ic"><AppIcon name="edit" :size="14" :stroke="2" /></span>{{ isSelf ? '我的动态' : 'TA 的动态' }}</h2>
      </div>

      <div class="mc-wrap" style="display: flex; flex-direction: column; gap: 10px">
        <PostCard
          v-for="p in posts" :key="p.id" :post="p"
          @like="onLike" @comment="router.push(`/m/post/${p.id}`)"
          @open="router.push(`/m/post/${p.id}`)" @remove="() => {}"
          @user="router.push(`/m/user/${p.author.uid}`)"
        />
        <div v-if="!posts.length" class="mc-empty">
          <span class="big"><AppIcon name="edit" :size="24" :stroke="1.8" /></span>
          {{ relation === 'friend' || relation === 'self' ? '还没有发过动态' : 'TA 的动态仅好友可见' }}
          <span class="s-hint">{{ relation === 'friend' || relation === 'self' ? '去社区记录今天吃了什么' : '加为好友后可以查看全部动态' }}</span>
        </div>
      </div>
    </template>

    <!-- 编辑资料弹层（Teleport 到 body，复用社区主题变量） -->
    <Teleport to="body">
      <div v-if="editOpen" class="mc-theme mc-mask" @click.self="closeEdit">
        <div class="mc-sheet edit-sheet">
          <div class="mc-sheet-head">
            <h3>编辑资料</h3>
            <button class="mc-btn sm ghost" :disabled="saving" @click="closeEdit">取消</button>
          </div>

          <div class="ed-avatar-wrap">
            <button
              class="mc-av ed-avatar" :style="{ background: me ? avatarColor(me.uid) : '#e9f3cc' }"
              :disabled="saving" @click="avatarInput?.click()"
            >
              <img v-if="editPreview" :src="editPreview" alt="">
              <template v-else>{{ initial(editNick || (me?.nickname || '')) }}</template>
              <span class="av-cam"><AppIcon name="camera" :size="14" :stroke="2.2" /></span>
            </button>
            <div class="ed-avatar-tip">
              <b>换头像</b>
              <span>点击头像选择图片，支持 jpg / png / webp</span>
            </div>
            <input ref="avatarInput" type="file" accept="image/jpeg,image/png,image/webp" hidden @change="pickAvatar">
          </div>

          <label class="ed-label" for="ed-nick">昵称</label>
          <input
            id="ed-nick" v-model="editNick" class="mc-field ed-input"
            maxlength="20" placeholder="给自己起个名字" :disabled="saving"
          >

          <label class="ed-label" for="ed-bio">
            个性签名
            <em>{{ editBio.length }}/120</em>
          </label>
          <textarea
            id="ed-bio" v-model="editBio" class="mc-field ed-input" rows="3"
            maxlength="120" placeholder="写一句想吃好、练好的小目标…" :disabled="saving"
          />

          <button class="mc-btn primary block" style="margin-top: 16px" :disabled="saving" @click="saveEdit">
            {{ saving ? '保存中…' : '保存资料' }}
          </button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.head { padding: 18px 16px 14px; }
.cta-btn { display: flex; align-items: center; justify-content: center; gap: 6px; }
.cta-tip { margin: 8px 0 0; text-align: center; font-size: 11.5px; color: var(--muted); line-height: 1.5; }
.name { font-size: 18px; font-weight: 800; letter-spacing: -0.02em; }
.uid { font-size: 12px; color: var(--muted); margin-top: 1px; font-variant-numeric: tabular-nums; }
.bio { font-size: 12.5px; color: var(--ink-2); margin-top: 6px; line-height: 1.55; word-break: break-word; }
.bio-empty { color: var(--muted); }

/* 本人头像可点：右下角相机角标 */
.mc-av.lg { position: relative; overflow: visible; }
.mc-av.lg img { border-radius: 22px; }
.av-cam {
  position: absolute; right: -4px; bottom: -4px;
  width: 22px; height: 22px; border-radius: 50%;
  display: grid; place-items: center;
  background: var(--teal); color: var(--ink);
  border: 2px solid #fff;
  box-shadow: 0 4px 10px rgba(28, 36, 22, 0.18);
}

.stats {
  display: flex; gap: 26px; margin: 16px 0 14px; padding-top: 14px;
  border-top: 1px dashed var(--line);
}
.stats div { display: flex; flex-direction: column; }
.stats b { font-size: 17px; font-weight: 800; letter-spacing: -0.02em; }
.stats span { font-size: 11px; color: var(--muted); }
.sec { margin-top: 18px; }
.sec h2 { font-size: 14px; font-weight: 800; display: flex; align-items: center; gap: 7px; }
.sec-ic {
  width: 26px; height: 26px; border-radius: 9px;
  display: grid; place-items: center;
  background: var(--mint); color: #6f9226;
}

/* ---------- 编辑资料弹层 ---------- */
.edit-sheet { display: flex; flex-direction: column; gap: 4px; }
.ed-avatar-wrap {
  display: flex; align-items: center; gap: 12px;
  padding: 10px 2px 12px; margin-bottom: 2px;
  border-bottom: 1px dashed var(--line);
}
.ed-avatar {
  position: relative; width: 62px; height: 62px; border-radius: 50%;
  overflow: visible; box-shadow: 0 8px 18px rgba(28, 36, 22, 0.1);
}
.ed-avatar img { border-radius: 50%; }
.ed-avatar:disabled { opacity: 0.6; }
.ed-avatar-tip { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ed-avatar-tip b { font-size: 13px; font-weight: 800; color: var(--ink); }
.ed-avatar-tip span { font-size: 11px; color: var(--muted); line-height: 1.5; }

.ed-label {
  display: flex; align-items: center; justify-content: space-between;
  margin: 10px 2px 5px; font-size: 12px; font-weight: 700; color: var(--ink-2);
}
.ed-label em { font-style: normal; font-size: 10.5px; font-weight: 500; color: var(--muted); }
.ed-input { display: block; }
</style>
