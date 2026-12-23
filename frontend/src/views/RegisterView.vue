<script setup lang="ts">
// 注册页（注册成功自动登录）
import AppIcon from '@/components/AppIcon.vue'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import type { FormInstance } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { homePath } from '@/router'

const auth = useAuthStore()
const router = useRouter()
const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ username: '', password: '', confirm: '', nickname: '' })

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 2, max: 50, message: '用户名 2~50 个字符', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, message: '密码至少 6 位', trigger: 'blur' },
  ],
  confirm: [
    {
      validator: (_r: any, v: string, cb: any) =>
        v === form.password ? cb() : cb(new Error('两次密码不一致')),
      trigger: 'blur',
    },
  ],
}

async function submit() {
  await formRef.value?.validate()
  loading.value = true
  try {
    await auth.register(form.username, form.password, form.nickname)
    ElMessage.success('注册成功，欢迎使用！')
    router.push(homePath())
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="reg-page">
    <span class="glow glow-a" aria-hidden="true"></span>
    <span class="glow glow-b" aria-hidden="true"></span>

    <main class="reg-wrap">
      <header class="brand">
        <div class="mark">
          <img class="mark-img" src="/favicon.svg" alt="" draggable="false" />
        </div>
        <h1 class="brand-title">注册识膳智行</h1>
        <p class="brand-sub">开启你的个性化健康之旅</p>
      </header>

      <section class="reg-card">
        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          size="large"
          @submit.prevent="submit"
          @keyup.enter.prevent="submit"
        >
          <el-form-item prop="username">
            <el-input v-model="form.username" placeholder="用户名（2~50 个字符）">
              <template #prefix><AppIcon name="user" :size="17" /></template>
            </el-input>
          </el-form-item>
          <el-form-item prop="nickname">
            <el-input v-model="form.nickname" placeholder="昵称（可选，排行榜展示）">
              <template #prefix><AppIcon name="edit" :size="17" /></template>
            </el-input>
          </el-form-item>
          <el-form-item prop="password">
            <el-input v-model="form.password" type="password" show-password placeholder="密码（至少 6 位）">
              <template #prefix><AppIcon name="lock" :size="17" /></template>
            </el-input>
          </el-form-item>
          <el-form-item prop="confirm">
            <el-input v-model="form.confirm" type="password" show-password placeholder="确认密码">
              <template #prefix><AppIcon name="lock" :size="17" /></template>
            </el-input>
          </el-form-item>

          <el-button
            class="reg-btn"
            type="success"
            size="large"
            native-type="button"
            :loading="loading"
            @click="submit"
          >
            注 册
          </el-button>
        </el-form>
      </section>

      <div class="reg-footer">已有账号？<router-link to="/login">去登录</router-link></div>
    </main>
  </div>
</template>

<style scoped>
.reg-page {
  --paper: #f0f7de;
  --lime: #c2e07c;
  --lime-lt: #d8ed9f;
  --ink: #171a14;
  --muted: #6d7565;
  --line: #e6edd6;

  position: relative;
  min-height: 100vh;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 26px 20px calc(24px + env(safe-area-inset-bottom, 0px));
  background: var(--paper);
  color: var(--ink);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
}

.glow {
  position: absolute;
  border-radius: 50%;
  pointer-events: none;
  filter: blur(10px);
}

.glow-a {
  width: 420px;
  height: 420px;
  top: -190px;
  right: -140px;
  background: radial-gradient(circle, rgba(194, 224, 124, 0.55) 0%, rgba(194, 224, 124, 0) 68%);
}

.glow-b {
  width: 380px;
  height: 380px;
  left: -150px;
  bottom: -170px;
  background: radial-gradient(circle, rgba(216, 237, 159, 0.65) 0%, rgba(216, 237, 159, 0) 68%);
}

.reg-wrap {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 400px;
}

.brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  margin-bottom: 18px;
}

.mark {
  width: 68px;
  height: 68px;
  padding: 9px;
  display: grid;
  place-items: center;
  border-radius: 21px;
  background: #ffffff;
  border: 1px solid var(--line);
  box-shadow: 0 12px 26px rgba(122, 152, 40, 0.16);
}

.mark-img {
  width: 100%;
  height: 100%;
  display: block;
  border-radius: 15px;
  user-select: none;
}

.brand-title {
  margin: 14px 0 0;
  font-size: 23px;
  font-weight: 800;
  letter-spacing: 0.06em;
  line-height: 1.25;
  color: var(--ink);
}

.brand-sub {
  margin: 7px 0 0;
  font-size: 12.5px;
  letter-spacing: 0.04em;
  color: var(--muted);
}

.reg-card {
  padding: 22px 18px 4px;
  border-radius: 24px;
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid var(--line);
  box-shadow: 0 16px 40px rgba(40, 60, 20, 0.11);
}

.reg-card :deep(.el-form-item) {
  margin-bottom: 14px;
}

.reg-card :deep(.el-input__wrapper) {
  border-radius: 14px;
  background: #f7faee;
  box-shadow: 0 0 0 1px var(--line) inset;
  padding: 5px 12px;
  min-height: 48px;
}

.reg-card :deep(.el-input__wrapper.is-focus) {
  background: #fff;
  box-shadow: 0 0 0 1.5px var(--lime) inset, 0 0 0 4px rgba(194, 224, 124, 0.22);
}

.reg-card :deep(.el-input__prefix) {
  color: #9aa38f;
  margin-right: 2px;
}

.reg-card :deep(.el-input__wrapper.is-focus .el-input__prefix) {
  color: #6f9226;
}

.reg-card :deep(.el-input__inner) {
  font-size: 14.5px;
  color: var(--ink);
}

.reg-card :deep(.el-input__inner::placeholder) {
  color: #9aa38f;
}

.reg-btn.el-button {
  width: 100%;
  height: 50px;
  margin: 4px 0 18px;
  border: 0;
  border-radius: 16px;
  font-size: 16px;
  font-weight: 800;
  letter-spacing: 0.12em;
  color: var(--ink) !important;
  background: linear-gradient(135deg, var(--lime-lt) 0%, var(--lime) 100%);
  box-shadow: 0 10px 22px rgba(122, 152, 40, 0.24);
}

.reg-btn.el-button:hover,
.reg-btn.el-button:focus-visible {
  background: linear-gradient(135deg, #d2ea92, #b9da6c);
  color: var(--ink) !important;
}

.reg-btn.el-button:active {
  transform: scale(0.99);
}

.reg-footer {
  margin-top: 16px;
  text-align: center;
  font-size: 12.5px;
  color: var(--muted);
}

.reg-footer a {
  color: #5f7f22;
  font-weight: 700;
  text-decoration: none;
}

@media (max-height: 700px) {
  .reg-page {
    align-items: flex-start;
    padding-top: 18px;
  }

  .mark {
    width: 58px;
    height: 58px;
    padding: 8px;
    border-radius: 18px;
  }

  .brand {
    margin-bottom: 12px;
  }

  .brand-title {
    margin-top: 10px;
    font-size: 20px;
  }

  .reg-card {
    padding: 16px 16px 2px;
  }

  .reg-card :deep(.el-form-item) {
    margin-bottom: 10px;
  }

  .reg-card :deep(.el-input__wrapper) {
    min-height: 44px;
  }

  .reg-btn.el-button {
    height: 46px;
    margin-bottom: 14px;
  }

  .reg-footer {
    margin-top: 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .reg-btn.el-button {
    transition: none;
  }
}
</style>
