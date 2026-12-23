<script setup lang="ts">
// 发帖面板（底部弹出）：文字 / 图文 / 纯图 / 视频 / 视频+文字
// 图片最多 9 张；选了视频就不能再选图片，两者互斥（后端也是这么校验的）
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { createPost } from '@/api/community'
import type { Post } from '@/api/community'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  'update:modelValue': [boolean]
  created: [Post]
}>()

const body = ref('')
const visibility = ref<'public' | 'friends'>('public')
const images = ref<{ file: File; url: string }[]>([])
const video = ref<{ file: File; url: string } | null>(null)
const busy = ref(false)
const imgInput = ref<HTMLInputElement>()
const vidInput = ref<HTMLInputElement>()

const canPost = computed(() => !busy.value && (body.value.trim() !== '' || images.value.length > 0 || !!video.value))

function close() {
  emit('update:modelValue', false)
}

function reset() {
  body.value = ''
  visibility.value = 'public'
  images.value.forEach(i => URL.revokeObjectURL(i.url))
  images.value = []
  if (video.value) URL.revokeObjectURL(video.value.url)
  video.value = null
}

watch(() => props.modelValue, (v) => { if (!v) setTimeout(reset, 200) })

function pickImages(e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  for (const f of files) {
    if (!f.type.startsWith('image/')) continue
    if (images.value.length >= 9) { ElMessage.warning('最多 9 张图片'); break }
    images.value.push({ file: f, url: URL.createObjectURL(f) })
  }
}

function pickVideo(e: Event) {
  const input = e.target as HTMLInputElement
  const f = (input.files || [])[0]
  input.value = ''
  if (!f) return
  if (!f.type.startsWith('video/')) { ElMessage.warning('请选择视频文件'); return }
  if (f.size > 200 * 1024 * 1024) { ElMessage.warning('视频不能超过 200MB'); return }
  if (images.value.length) { ElMessage.warning('视频和图片不能同时发'); return }
  if (video.value) URL.revokeObjectURL(video.value.url)
  video.value = { file: f, url: URL.createObjectURL(f) }
}

function dropImage(i: number) {
  URL.revokeObjectURL(images.value[i].url)
  images.value.splice(i, 1)
}

function dropVideo() {
  if (video.value) URL.revokeObjectURL(video.value.url)
  video.value = null
}

async function submit() {
  if (!canPost.value) return
  busy.value = true
  try {
    const post = await createPost({
      body: body.value.trim(),
      visibility: visibility.value,
      images: images.value.map(i => i.file),
      video: video.value?.file || null,
    })
    ElMessage.success('已发布')
    emit('created', post)
    close()
  } catch { /* 拦截器已提示 */ } finally {
    busy.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="modelValue" class="mc-theme mc-mask" @click.self="close">
      <div class="mc-sheet">
        <div class="mc-sheet-head">
          <h3>发布动态</h3>
          <button class="mc-btn sm" @click="close">取消</button>
        </div>

        <textarea
          v-model="body" class="mc-field" rows="4"
          maxlength="2000" placeholder="今天吃了什么、练了什么，说两句…"
        />

        <!-- 已选媒体预览 -->
        <div v-if="images.length || video" class="picks">
          <div v-for="(im, i) in images" :key="im.url" class="mc-pick">
            <img :src="im.url" alt="">
            <span class="x" @click="dropImage(i)">×</span>
          </div>
          <div v-if="video" class="mc-pick">
            <video :src="video.url" muted playsinline />
            <span class="x" @click="dropVideo">×</span>
          </div>
        </div>

        <div class="tools">
          <button class="tool" :disabled="!!video" @click="imgInput?.click()">
            🖼️ 图片<span v-if="images.length" class="num">{{ images.length }}/9</span>
          </button>
          <button class="tool" :disabled="images.length > 0" @click="vidInput?.click()">
            🎬 视频
          </button>
          <input ref="imgInput" type="file" accept="image/*" multiple hidden @change="pickImages">
          <input ref="vidInput" type="file" accept="video/*" hidden @change="pickVideo">
        </div>

        <div class="vis">
          <span class="lb">谁能看</span>
          <button class="opt" :class="{ on: visibility === 'public' }" @click="visibility = 'public'">公开</button>
          <button class="opt" :class="{ on: visibility === 'friends' }" @click="visibility = 'friends'">仅好友</button>
        </div>

        <button class="mc-btn primary block" style="margin-top: 14px" :disabled="!canPost" @click="submit">
          {{ busy ? '发布中…' : '发布' }}
        </button>
        <p class="tip">视频支持 mp4 / mov / webm，单个不超过 200MB；一条动态里视频和图片不能同时发。</p>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.picks { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 8px; }
.tools { display: flex; gap: 8px; margin-top: 10px; }
.tool {
  display: inline-flex; align-items: center; gap: 5px;
  height: 34px; padding: 0 14px; border-radius: 999px;
  background: #f7faee; border: 1px solid var(--line);
  font-size: 13px; font-weight: 700; color: var(--ink-2);
}
.tool[disabled] { opacity: 0.45; }
.tool .num { font-size: 11px; color: var(--muted); }
.vis { display: flex; align-items: center; gap: 8px; margin-top: 12px; }
.vis .lb { font-size: 12px; color: var(--muted); }
.opt {
  height: 28px; padding: 0 12px; border-radius: 999px;
  font-size: 12px; font-weight: 700; color: var(--ink-2);
  background: #f7faee; border: 1px solid var(--line);
}
.opt.on { background: var(--teal); border-color: var(--teal-dk); color: var(--ink); }
.tip { margin-top: 10px; font-size: 11.5px; color: var(--muted); line-height: 1.6; }
</style>
