<script setup lang="ts">
// 社区帖子卡片（信息流 / 用户主页 / 帖子详情共用）
// 只负责展示与抛事件，点赞/删除的请求由父页面发，避免多个页面各写一套状态
import { computed, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { assetUrl } from '@/api/http'
import type { Post } from '@/api/community'
import { avatarColor, initial, timeAgo } from '@/utils/community'
import AppIcon from '@/components/AppIcon.vue'

const props = withDefaults(defineProps<{ post: Post; detail?: boolean }>(), { detail: false })
const emit = defineEmits<{
  like: [Post]
  comment: [Post]
  open: [Post]
  remove: [Post]
  user: [Post]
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
  <article class="mc-card post" :class="{ 'is-detail': detail }">
    <header class="mc-row">
      <button
        class="mc-av" type="button" :style="{ background: avatarColor(post.author.uid) }"
        :aria-label="`查看 ${post.author.nickname} 的主页`" @click.stop="emit('user', post)"
      >
        <img v-if="post.author.avatar_url" :src="assetUrl(post.author.avatar_url)" alt="">
        <template v-else>{{ initial(post.author.nickname) }}</template>
      </button>
      <div class="mc-col">
        <div class="mc-name">
          <span class="n" role="button" tabindex="0" @click.stop="emit('user', post)" @keydown.enter.prevent="emit('user', post)">
            {{ post.author.nickname }}
          </span>
          <span class="mc-badge">#{{ post.author.uid }}</span>
          <span v-if="post.visibility === 'friends'" class="mc-badge lk">仅好友</span>
        </div>
        <div class="sub">
          <AppIcon name="clock" :size="11" :stroke="2" />
          <span>{{ timeAgo(post.created_at) }}</span>
        </div>
      </div>
      <button v-if="post.is_mine" class="dots" type="button" aria-label="删除这条动态" @click.stop="onRemove">
        <AppIcon name="trash" :size="16" :stroke="1.9" />
      </button>
    </header>

    <p v-if="post.body" class="mc-text" :class="{ clamp: long && !expanded }">{{ post.body }}</p>
    <button v-if="long && !expanded" class="mc-more" type="button" @click.stop="expanded = true">展开全文</button>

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
      <button class="mc-act" :class="{ on: post.liked }" type="button" :aria-pressed="post.liked" @click.stop="emit('like', post)">
        <AppIcon class="i" :name="post.liked ? 'heart_fill' : 'heart'" :size="15" :stroke="1.9" />{{ post.like_count }}
      </button>
      <button class="mc-act" type="button" @click.stop="emit('comment', post)">
        <AppIcon class="i" name="comment" :size="15" :stroke="1.9" />{{ post.comment_count }}
      </button>
      <span class="sp" />
      <button v-if="!detail" class="mc-act detail" type="button" @click.stop="emit('open', post)">
        详情<AppIcon name="chevron-right" :size="13" :stroke="2.2" />
      </button>
    </div>
  </article>
</template>

<style scoped>
.post { padding: 14px; }
.sub {
  display: flex; align-items: center; gap: 4px;
  margin-top: 2px; font-size: 11px; color: var(--muted);
}
.mc-badge.lk { background: var(--amber-bg); color: var(--amber); }
.dots {
  flex: none;
  width: 32px; height: 32px; border-radius: 50%;
  display: grid; place-items: center;
  background: var(--soft); color: var(--muted);
  transition: background 0.15s ease, color 0.15s ease;
}
.dots:active { background: var(--mint); color: var(--ink); }
.sp { flex: 1; }
.mc-img :deep(.el-image) { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
.mc-name .n { max-width: 42vw; cursor: pointer; }
.mc-av { cursor: pointer; }
</style>
