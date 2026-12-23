<script setup lang="ts">
// AI 教练：右下角悬浮入口 + 居中弹窗对话（不占满屏，纸绿主题）
// 与普通聊天机器人的区别：后端每轮都会把「今日摄入/消耗/步数/睡眠」塞进 system prompt，
// 所以它开口就带数字，问「我还能吃多少」能直接答。
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { coachChat } from '@/api/coach'
import type { ChatMessage } from '@/api/coach'
import AppIcon from '@/components/AppIcon.vue'

const visible = ref(false)
const input = ref('')
const sending = ref(false)
const listEl = ref<HTMLElement | null>(null)
const messages = ref<ChatMessage[]>([
  {
    role: 'assistant',
    content: '我是你的 AI 教练，已经看到你今天的手环和饮食数据。想问「还能吃多少」「今晚吃什么」都可以直接说。',
  },
])

const QUICK = ['我今天还能吃多少？', '看看我今天的整体状态', '晚饭吃什么比较好？', '怎么改善睡眠？']

async function scrollBottom() {
  await nextTick()
  if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
}

async function send(text?: string) {
  const content = (text ?? input.value).trim()
  if (!content || sending.value) return
  input.value = ''
  messages.value.push({ role: 'user', content })
  sending.value = true
  await scrollBottom()
  try {
    // 只把最近 8 条发给后端，控制上下文长度
    const history = messages.value.slice(-8)
    const r = await coachChat(history)
    messages.value.push({ role: 'assistant', content: r.reply || '我这边暂时没想出合适的回答，换个问法再试试？' })
  } catch {
    messages.value.push({ role: 'assistant', content: '刚才网络有点问题，稍后再问我一次吧。' })
  } finally {
    sending.value = false
    await scrollBottom()
  }
}

function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape' && visible.value) visible.value = false
}

watch(visible, (v) => {
  if (v) scrollBottom()
})

onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <!-- 悬浮入口 -->
  <button class="coach-fab" :class="{ open: visible }" aria-label="AI 教练" @click="visible = !visible">
    <AppIcon class="fab-icon" :name="visible ? 'close' : 'robot'" :size="19" :stroke="2" />
    <span class="fab-text">{{ visible ? '收起' : 'AI 教练' }}</span>
  </button>

  <!-- 居中对话窗：宽 92vw / 高约 64vh，不遮挡成整屏 -->
  <Teleport to="body">
    <Transition name="coach-pop">
      <div v-if="visible" class="coach-mask" @click.self="visible = false">
        <section class="coach-win" role="dialog" aria-modal="true" aria-label="AI 教练">
          <header class="coach-head">
            <div class="coach-avatar"><AppIcon name="robot" :size="19" :stroke="2" /></div>
            <div class="coach-info">
              <b>AI 教练</b>
              <span>已接入今日摄入 / 消耗 / 步数 / 睡眠</span>
            </div>
            <button class="coach-close" aria-label="收起" @click="visible = false">
              <AppIcon name="close" :size="17" :stroke="2" />
            </button>
          </header>

          <div ref="listEl" class="coach-list">
            <div v-for="(m, i) in messages" :key="i" class="msg" :class="m.role">
              <div class="bubble">{{ m.content }}</div>
            </div>
            <div v-if="sending" class="msg assistant">
              <div class="bubble typing"><i /><i /><i /></div>
            </div>
          </div>

          <div class="coach-quick">
            <button v-for="q in QUICK" :key="q" class="chip" @click="send(q)">{{ q }}</button>
          </div>

          <form class="coach-input" @submit.prevent="send()">
            <input
              v-model="input" class="coach-field" type="text"
              placeholder="问问你的吃、动、睡…" maxlength="200" :disabled="sending"
            >
            <button type="submit" class="coach-send" :disabled="sending || !input.trim()">
              {{ sending ? '…' : '发送' }}
            </button>
          </form>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
/* ============ 悬浮入口（全站共用主题色） ============ */
.coach-fab {
  position: fixed; right: 22px; bottom: 26px; z-index: 2000;
  display: flex; align-items: center; gap: 7px;
  padding: 11px 17px; border: none; border-radius: 24px; cursor: pointer;
  background: #c2e07c;
  color: #171a14; font-size: 14px; font-weight: 700;
  box-shadow: 0 10px 24px rgba(122, 152, 40, .32);
  transition: transform .18s ease, box-shadow .18s ease, background .18s ease;
}
.coach-fab:hover { transform: translateY(-2px); box-shadow: 0 14px 28px rgba(122, 152, 40, .4); }
.coach-fab.open { background: #e9f3cc; }
.fab-icon { display: inline-flex; }

/* ============ 弹窗 ============ */
.coach-mask {
  position: fixed; inset: 0; z-index: 2100;
  display: grid; place-items: center;
  padding: 18px;
  background: rgba(20, 26, 14, 0.42);
  -webkit-backdrop-filter: blur(3px);
  backdrop-filter: blur(3px);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
}
.coach-win {
  width: min(92vw, 420px);
  height: min(64vh, 580px);
  display: flex; flex-direction: column;
  background: #fbfdf6;
  color: #171a14;
  border: 1px solid #e6edd6;
  border-radius: 24px;
  overflow: hidden;
  box-shadow: 0 24px 60px rgba(28, 36, 22, 0.24), 0 4px 12px rgba(28, 36, 22, 0.08);
}
.coach-win * { box-sizing: border-box; }

.coach-head {
  display: flex; align-items: center; gap: 10px;
  padding: 12px 12px 12px 14px;
  background: linear-gradient(135deg, #e9f3cc 0%, #f3f9e2 70%, #fbfdf6 100%);
  border-bottom: 1px solid #e6edd6;
}
.coach-avatar {
  width: 38px; height: 38px; border-radius: 50%; flex: none;
  display: flex; align-items: center; justify-content: center;
  background: #c2e07c; color: #171a14;
  box-shadow: 0 6px 14px rgba(122, 152, 40, 0.24);
}
.coach-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.coach-info b { font-size: 14.5px; font-weight: 800; letter-spacing: -0.01em; color: #171a14; }
.coach-info span {
  font-size: 10.5px; color: #6d7565; line-height: 1.4;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.coach-close {
  width: 30px; height: 30px; flex: none; border: 1px solid #e6edd6; border-radius: 50%;
  background: rgba(255, 255, 255, 0.78); color: #3f4639;
  display: grid; place-items: center; cursor: pointer;
}
.coach-close:active { background: #fff; transform: scale(0.94); }

.coach-list {
  flex: 1; overflow-y: auto; padding: 12px 12px 6px;
  display: flex; flex-direction: column; gap: 9px;
  overscroll-behavior: contain;
}
.msg { display: flex; }
.msg.user { justify-content: flex-end; }
.bubble {
  max-width: 86%; padding: 9px 12px; border-radius: 15px;
  font-size: 13px; line-height: 1.65; white-space: pre-wrap; word-break: break-word;
  color: #171a14;
}
.msg.assistant .bubble {
  background: #ffffff; border: 1px solid #e6edd6;
  border-top-left-radius: 5px;
  box-shadow: 0 3px 10px rgba(28, 36, 22, 0.04);
}
.msg.user .bubble {
  background: #c2e07c; border: 1px solid #b4d46a;
  border-top-right-radius: 5px;
  font-weight: 600;
}
.typing { display: flex; gap: 4px; align-items: center; }
.typing i {
  width: 6px; height: 6px; border-radius: 50%; background: #97b34a;
  animation: blink 1.2s infinite ease-in-out;
}
.typing i:nth-child(2) { animation-delay: .18s; }
.typing i:nth-child(3) { animation-delay: .36s; }
@keyframes blink { 0%, 80%, 100% { opacity: .25 } 40% { opacity: 1 } }

.coach-quick {
  display: flex; flex-wrap: wrap; gap: 6px;
  padding: 8px 12px 8px;
  border-top: 1px dashed #e6edd6;
}
.chip {
  border: 1px solid #d9e6bf; background: #f4f9e4; color: #3f4639;
  border-radius: 999px; padding: 5px 10px;
  font-size: 11.5px; font-weight: 700; line-height: 1.3; cursor: pointer;
}
.chip:active { background: #e9f3cc; border-color: #b4d46a; }

.coach-input {
  display: flex; align-items: center; gap: 8px;
  padding: 9px 12px 12px;
  background: #ffffff;
  border-top: 1px solid #e6edd6;
}
.coach-field {
  flex: 1; min-width: 0; height: 38px;
  padding: 0 12px; border-radius: 12px;
  border: 1px solid #e6edd6; background: #f7faee;
  font-size: 13px; color: #171a14; outline: none;
  font-family: inherit;
}
.coach-field::placeholder { color: #9aa38f; }
.coach-field:focus { border-color: #b4d46a; background: #fff; box-shadow: 0 0 0 3px rgba(194, 224, 124, 0.25); }
.coach-send {
  flex: none; height: 38px; padding: 0 16px;
  border: none; border-radius: 12px;
  background: #c2e07c; color: #171a14;
  font-size: 13px; font-weight: 800; cursor: pointer;
  box-shadow: 0 6px 14px rgba(122, 152, 40, 0.22);
}
.coach-send:active { background: #b4d46a; transform: scale(0.97); }
.coach-send:disabled { opacity: 0.5; box-shadow: none; }

/* 弹出动画 */
.coach-pop-enter-active, .coach-pop-leave-active { transition: opacity .16s ease; }
.coach-pop-enter-active .coach-win, .coach-pop-leave-active .coach-win {
  transition: transform .18s ease, opacity .16s ease;
}
.coach-pop-enter-from, .coach-pop-leave-to { opacity: 0; }
.coach-pop-enter-from .coach-win, .coach-pop-leave-to .coach-win {
  transform: translateY(10px) scale(0.96); opacity: 0;
}

@media (max-width: 768px) {
  /* 手机底部有悬浮 tabBar（60px + 10px 悬浮边距 + 安全区），悬浮按钮必须抬到它上面，否则点不到 */
  .coach-fab {
    right: 14px;
    bottom: calc(88px + env(safe-area-inset-bottom, 0px));
    /* 手机上收成圆形图标，少挡内容 */
    padding: 0; width: 46px; height: 46px; border-radius: 50%;
    justify-content: center;
  }
  .coach-fab .fab-text { display: none; }
  .coach-fab .fab-icon { display: inline-flex; }
  .coach-win { width: min(92vw, 400px); height: min(64vh, 560px); border-radius: 22px; }
  .bubble { font-size: 12.5px; }
}
</style>
