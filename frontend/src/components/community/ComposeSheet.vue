<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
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
  if (busy.value) return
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
    emit('update:modelValue', false)
  } catch { /* 拦截器已提示 */ } finally {
    busy.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="modelValue" class="mc-theme mc-mask" @click.self="close">
      <div class="mc-sheet compose">
        <div class="sheet-handle" />
        <div class="mc-sheet-head">
          <h3><AppIcon name="edit" :size="18" :stroke="1.9" /> 发布动态</h3>
          <button class="mc-sheet-close" type="button" aria-label="关闭" @click="close">
            <AppIcon name="close" :size="16" :stroke="2" />
          </button>
        </div>

        <textarea
          v-model="body" class="mc-field editor" rows="4"
          maxlength="2000" placeholder="今天吃了什么、练了什么，说两句…"
        />

        <!-- 已选媒体预览 -->
        <div v-if="images.length || video" class="picks">
          <div v-for="(im, i) in images" :key="im.url" class="mc-pick">
            <img :src="im.url" alt="">
            <button class="x" type="button" aria-label="移除图片" @click="dropImage(i)">×</button>
          </div>
          <div v-if="video" class="mc-pick">
            <video :src="video.url" muted playsinline />
            <button class="x" type="button" aria-label="移除视频" @click="dropVideo">×</button>
          </div>
        </div>

        <div class="tools">
          <button class="tool" type="button" :disabled="!!video" @click="imgInput?.click()">
            <span class="tic"><AppIcon name="image" :size="19" :stroke="1.9" /></span>
            <span class="tt">图片<em v-if="images.length"> {{ images.length }}/9</em></span>
          </button>
          <button class="tool" type="button" :disabled="images.length > 0" @click="vidInput?.click()">
            <span class="tic"><AppIcon name="video" :size="19" :stroke="1.9" /></span>
            <span class="tt">视频</span>
          </button>
          <input ref="imgInput" type="file" accept="image/*" multiple hidden @change="pickImages">
          <input ref="vidInput" type="file" accept="video/*" hidden @change="pickVideo">
        </div>

        <div class="vis">
          <span class="lb"><AppIcon name="eye" :size="15" :stroke="1.9" /> 谁能看</span>
          <div class="vis-seg">
            <button class="opt" :class="{ on: visibility === 'public' }" type="button" @click="visibility = 'public'">公开</button>
            <button class="opt" :class="{ on: visibility === 'friends' }" type="button" @click="visibility = 'friends'">仅好友</button>
          </div>
        </div>

        <button class="mc-btn primary block" style="margin-top: 16px" type="button" :disabled="!canPost" @click="submit">
          <AppIcon v-if="!busy" name="send" :size="16" :stroke="1.9" />
          {{ busy ? '发布中…' : '发布动态' }}
        </button>
        <p class="tip">视频支持 mp4 / mov / webm，单个不超过 200MB；一条动态里视频和图片不能同时发。</p>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.compose { padding-bottom: calc(20px + env(safe-area-inset-bottom, 0px)); }
.editor { min-height: 108px; display: block; font-size: 14px; }
.picks { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 10px; }
.tools { display: flex; gap: 8px; margin-top: 10px; }
.tool {
  flex: 1;
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  height: 44px; border-radius: 14px;
  background: var(--soft);
  border: 1px solid var(--line);
  font-size: 12.5px; font-weight: 700; color: var(--ink-2);
}
.tool:active { background: var(--mint); }
.tool[disabled] { opacity: 0.42; }
.tic {
  width: 28px; height: 28px; border-radius: 9px;
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--mint); color: #5d7c1f;
}
.tt em { font-style: normal; font-size: 11px; font-weight: 600; color: var(--muted); }
.vis {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin-top: 14px;
}
.vis .lb {
  display: inline-flex; align-items: center; gap: 5px;
  font-size: 12px; font-weight: 700; color: var(--ink-2);
}
.vis-seg { display: inline-flex; gap: 2px; padding: 3px; background: var(--mint); border-radius: 999px; }
.opt {
  height: 28px; padding: 0 14px; border-radius: 999px;
  font-size: 12px; font-weight: 700; color: var(--ink-2);
}
.opt.on { background: var(--teal); color: var(--ink); font-weight: 800; box-shadow: 0 4px 10px rgba(122, 152, 40, 0.18); }
.tip { margin: 10px 2px 0; font-size: 11px; color: var(--muted); line-height: 1.6; text-align: center; }
</style>
