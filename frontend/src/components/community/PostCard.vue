<script setup lang="ts">
// 社区帖子卡片（信息流 / 用户主页共用）
// 只负责展示与抛事件，点赞/删除的请求由父页面发，避免两个页面各写一套状态
import { computed, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { assetUrl } from '@/api/http'
import type { Post } from '@/api/community'
import { avatarColor, initial, timeAgo } from '@/utils/community'

const props = withDefaults(defineProps<{ post: Post; detail?: boolean }>(), { detail: false })
const emit = defineEmits<{
  like: [Post]
  comment: [Post]
  open: [Post]
  remove: [Post]
}>()

const expanded = ref(false)
const long = computed(() => (props.post.body || '').length > 110)
const imgUrls = computed(() => props.post.media.filter(m => m.type === 'image').map(m => assetUrl(m.url)))
const video = computed(() => props.post.media.find(m => m.type === 'video'))
const gridClass = computed(() => {
  const n = imgUrls.value.length
  if (n === 1) return 'g1'
  if (n === 2 || n === 4) return 'g2'
  return 'g3'
})

async function onRemove() {
  try {
    await ElMessageBox.confirm('删除后不可恢复', '删除这条动态？', {
      confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
    })
    emit('remove', props.post)
  } catch { /* 取消 */ }
}
</script>

<template>
  <article class="mc-card post">
    <header class="mc-row">
      <div class="mc-av" :style="{ background: avatarColor(post.author.uid) }">
        <img v-if="post.author.avatar_url" :src="assetUrl(post.author.avatar_url)" alt="">
        <template v-else>{{ initial(post.author.nickname) }}</template>
      </div>
      <div class="mc-col">
        <div class="mc-name">
          <span class="n" @click.stop="emit('open', post)">{{ post.author.nickname }}</span>
          <span class="mc-badge">#{{ post.author.uid }}</span>
          <span v-if="post.visibility === 'friends'" class="mc-badge">仅好友</span>
        </div>
        <div class="mc-uid">{{ timeAgo(post.created_at) }}</div>
      </div>
      <button v-if="post.is_mine" class="dots" @click.stop="onRemove">⋯</button>
    </header>

    <p v-if="post.body" class="mc-text" :class="{ clamp: long && !expanded }">{{ post.body }}</p>
    <button v-if="long && !expanded" class="mc-more" @click.stop="expanded = true">展开</button>

    <!-- 图片：1 张大图、2/4 张两列、其余三列；点开可左右滑 -->
    <div v-if="imgUrls.length" class="mc-imgs" :class="gridClass">
      <div v-for="(u, i) in imgUrls" :key="u" class="mc-img">
        <el-image
          :src="u" fit="cover" :preview-src-list="imgUrls" :initial-index="i"
          preview-teleported hide-on-click-modal
        />
      </div>
    </div>

    <!-- 视频：与文字同帖，内嵌播放 -->
    <div v-if="video" class="mc-video">
      <video
        :src="assetUrl(video.url) + '#t=0.1'"
        controls playsinline preload="metadata"
        @click.stop
      />
      <span class="vtip">视频</span>
    </div>

    <div class="mc-acts">
      <button class="mc-act" :class="{ on: post.liked }" @click.stop="emit('like', post)">
        <span class="i">{{ post.liked ? '♥' : '♡' }}</span>{{ post.like_count }}
      </button>
      <button class="mc-act" @click.stop="emit('comment', post)">
        <span class="i">💬</span>{{ post.comment_count }}
      </button>
      <span style="flex: 1" />
      <button v-if="!detail" class="mc-act" style="color: var(--muted)" @click.stop="emit('open', post)">详情 ›</button>
    </div>
  </article>
</template>

<style scoped>
.post { padding: 14px 14px 10px; }
.dots {
  width: 30px; height: 30px; border-radius: 10px;
  color: var(--muted); font-size: 18px; line-height: 1;
}
.dots:active { background: var(--mint); }
.mc-img :deep(.el-image) { position: absolute; inset: 0; width: 100%; height: 100%; }
.mc-name .n { max-width: 45vw; }
</style>
