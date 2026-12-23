<script setup lang="ts">
// 启动页：纸绿 + 青柠主题的极简开屏，点击「进入识膳智行」前往登录
import { useRouter } from 'vue-router'

const router = useRouter()

let entered = false
function enter() {
  if (entered) return
  entered = true
  router.replace({ name: 'login' })
}
</script>

<template>
  <div class="welcome">
    <span class="glow glow-top" aria-hidden="true"></span>
    <span class="glow glow-bottom" aria-hidden="true"></span>

    <main class="hero">
      <div class="mark">
        <img class="mark-img" src="/favicon.svg" alt="识膳智行" draggable="false" />
      </div>

      <h1 class="title">识膳智行</h1>
      <p class="subtitle">AI 健康管理平台</p>
      <p class="slogan">拍一张 · 算一餐 · 坚持下去</p>
    </main>

    <footer class="bottom">
      <button class="enter" type="button" @click="enter">进入识膳智行</button>
      <p class="footnote">识膳 · 知味 · 养生</p>
    </footer>
  </div>
</template>

<style scoped>
.welcome {
  --paper: #f0f7de;
  --lime: #c2e07c;
  --lime-lt: #d8ed9f;
  --ink: #171a14;
  --ink-2: #3f4639;
  --muted: #6d7565;
  --line: #e6edd6;

  position: relative;
  height: 100%;
  min-height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: var(--ink);
  background: var(--paper);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
}

.glow {
  position: absolute;
  border-radius: 50%;
  pointer-events: none;
  filter: blur(10px);
}

.glow-top {
  width: 420px;
  height: 420px;
  top: -180px;
  left: -120px;
  background: radial-gradient(circle, rgba(194, 224, 124, 0.55) 0%, rgba(194, 224, 124, 0) 68%);
}

.glow-bottom {
  width: 380px;
  height: 380px;
  right: -140px;
  bottom: -160px;
  background: radial-gradient(circle, rgba(216, 237, 159, 0.65) 0%, rgba(216, 237, 159, 0) 68%);
}

.hero {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 24px 28px 96px;
  width: 100%;
  max-width: 420px;
}

.mark {
  width: 104px;
  height: 104px;
  padding: 14px;
  display: grid;
  place-items: center;
  border-radius: 32px;
  background: #ffffff;
  border: 1px solid var(--line);
  box-shadow: 0 18px 40px rgba(122, 152, 40, 0.18);
  animation: pop 0.6s cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.mark-img {
  width: 100%;
  height: 100%;
  display: block;
  border-radius: 24px;
  user-select: none;
}

@keyframes pop {
  from {
    opacity: 0;
    transform: translateY(10px) scale(0.94);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

.title {
  margin: 26px 0 0;
  font-size: 34px;
  font-weight: 800;
  letter-spacing: 0.14em;
  text-indent: 0.14em;
  line-height: 1.2;
  color: var(--ink);
  animation: rise 0.6s 0.08s cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.subtitle {
  margin: 12px 0 0;
  font-size: 14px;
  letter-spacing: 0.2em;
  text-indent: 0.2em;
  color: var(--muted);
  animation: rise 0.6s 0.14s cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.slogan {
  margin: 26px 0 0;
  font-size: 13px;
  letter-spacing: 0.08em;
  color: var(--muted);
  animation: rise 0.6s 0.2s cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.bottom {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 0 24px calc(20px + env(safe-area-inset-bottom, 0px));
}

.enter {
  width: 100%;
  max-width: 342px;
  height: 50px;
  border: 0;
  border-radius: 16px;
  font-family: inherit;
  font-size: 16px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--ink);
  background: linear-gradient(135deg, var(--lime-lt) 0%, var(--lime) 100%);
  box-shadow: 0 8px 20px rgba(122, 152, 40, 0.2);
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, filter 0.18s ease;
  -webkit-tap-highlight-color: transparent;
  animation: rise 0.6s 0.26s cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.enter:active {
  transform: scale(0.985);
  filter: brightness(0.97);
}

.enter:focus-visible {
  outline: 2px solid #8fae45;
  outline-offset: 3px;
}

.footnote {
  margin: 14px 0 0;
  font-size: 11px;
  letter-spacing: 0.3em;
  text-indent: 0.3em;
  color: #9aa38f;
}

@media (max-width: 420px) {
  .title {
    font-size: 32px;
  }
}

@media (max-height: 640px) {
  .mark {
    width: 88px;
    height: 88px;
    padding: 12px;
    border-radius: 26px;
  }
  .title {
    margin-top: 18px;
    font-size: 30px;
  }
  .slogan {
    margin-top: 18px;
  }
  .hero {
    padding-bottom: 84px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .mark,
  .title,
  .subtitle,
  .slogan,
  .enter {
    animation: none !important;
  }
  .enter {
    transition: none;
  }
}
</style>
