<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// 登录页：账号密码登录 + 人脸登录
import { defineAsyncComponent, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { homePath } from '@/router'
import * as faceApi from '@/api/face'
import ServerSettingDialog from '@/components/ServerSettingDialog.vue'
import { getDefaultApiBase, getSavedApiBase, isNativeApp } from '@/utils/serverConfig'

// 人脸组件内部依赖 MediaPipe（约 20MB WASM），静态引入会把整个登录页首屏拖住
// 改成点击「人脸登录」时才按需加载，账号密码登录不受影响
const FaceCaptureDialog = defineAsyncComponent(() => import('@/components/FaceCaptureDialog.vue'))

const auth = useAuthStore()
const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ username: '', password: '' })

const faceVisible = ref(false)
const faceLoading = ref(false)
const faceMock = ref(false)

// App 端服务器设置：原生壳且完全没配过地址时自动弹出，引导先连后端
const serverVisible = ref(false)
const nativeApp = isNativeApp()
onMounted(() => {
  if (nativeApp && !getSavedApiBase() && !getDefaultApiBase()) serverVisible.value = true
})

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (loading.value) return
  await formRef.value?.validate()
  loading.value = true
  try {
    await auth.login(form.username, form.password)
    ElMessage.success('登录成功')
    // 手机自带浏览器 / 内网穿透下 history 路由偶发不跳转；
    // 登录后整页进入对应首页最稳（token 已写 localStorage，守卫会放行）。
    window.location.replace(homePath())
  } finally {
    loading.value = false
  }
}

/** 点人脸登录：先确认这个账号绑过脸，再唤起摄像头 */
async function openFace() {
  if (!form.username.trim()) {
    ElMessage.warning('请先输入用户名，再刷脸登录')
    return
  }
  faceLoading.value = true
  try {
    const s = await faceApi.faceStatus(form.username.trim())
    faceMock.value = s.mock
    if (!s.registered) {
      ElMessage.warning('该账号还没绑定人脸，请先用密码登录，在「我的」里绑定')
      return
    }
    faceVisible.value = true
  } catch {
    /* http.ts 已经统一提示过错误 */
  } finally {
    faceLoading.value = false
  }
}

/** 拿到现场照 → 1:1 比对 → ticket → 换 token */
async function onFaceCaptured(images: string[]) {
  faceLoading.value = true
  try {
    const { ticket } = await faceApi.faceVerify(form.username.trim(), images)
    const data = await faceApi.faceLogin(ticket)
    auth.setSession(data.token, data.user)
    ElMessage.success('刷脸登录成功')
    window.location.replace(homePath())
  } catch {
    /* 错误提示已统一处理 */
  } finally {
    faceLoading.value = false
  }
}
</script>

<template>
  <div class="auth-page">
    <el-card class="auth-card">
      <h2 class="auth-title"><AppIcon name="plate" :size="18" /> 识膳智行</h2>
      <p class="auth-sub">AI 健康管理平台 · 爱吃才是最好的营养师</p>
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="large"
        @submit.prevent="submit"
        @keyup.enter.prevent="submit"
      >
        <el-form-item prop="username">
          <el-input v-model="form.username" placeholder="用户名" />
        </el-form-item>
        <el-form-item prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="密码" />
        </el-form-item>
        <el-button
          class="login-btn"
          type="success"
          size="large"
          style="width: 100%"
          native-type="button"
          :loading="loading"
          @click="submit"
        >
          登 录
        </el-button>
      </el-form>

      <el-divider class="auth-divider">或</el-divider>

      <el-button class="face-btn" size="large" style="width: 100%" :loading="faceLoading" @click="openFace">
        <AppIcon name="user" :size="18" /> 人脸登录
      </el-button>
      <p class="face-note">
        首次使用需先用密码登录，在「我的」里绑定人脸
        <el-tag v-if="faceMock" size="small" type="info" effect="plain" class="mock-tag">演示模式</el-tag>
      </p>

      <div class="auth-footer">
        还没有账号？<router-link to="/register">立即注册</router-link>
      </div>

      <button type="button" class="srv-entry" @click="serverVisible = true">
        <AppIcon name="link" :size="13" /> 服务器设置
      </button>
    </el-card>

    <FaceCaptureDialog
      v-model:visible="faceVisible"
      title="人脸登录"
      :tip="faceMock ? '当前为演示模式，未做真实人脸比对' : ''"
      @captured="onFaceCaptured"
    />
    <ServerSettingDialog v-model="serverVisible" />
  </div>
</template>

<style scoped>
.auth-page {
  min-height: 100%; display: flex; align-items: center; justify-content: center;
  padding: 28px 18px; position: relative; overflow: hidden;
  background:
    radial-gradient(360px 300px at 90% -8%, rgba(194, 224, 124, .55), transparent 70%),
    radial-gradient(320px 260px at -10% 100%, rgba(211, 231, 159, .6), transparent 72%),
    #f0f7de;
}
.auth-card {
  width: 100%; max-width: 380px; padding: 0; border-radius: 26px;
  border: 1px solid #e6edd6; background: rgba(255, 255, 255, .94);
  box-shadow: 0 18px 46px rgba(40, 60, 20, .12);
}
.auth-card :deep(.el-card__body) { padding: 30px 24px 22px; }
.auth-title {
  display: flex; align-items: center; justify-content: center; gap: 8px;
  margin: 0 0 6px; font-size: 22px; font-weight: 800; color: var(--ink, #171a14);
}
.auth-sub { text-align: center; color: var(--muted, #6d7565); font-size: 12.5px; margin: 0 0 24px; }
.auth-card :deep(.el-form-item) { margin-bottom: 16px; }
.auth-card :deep(.el-input__wrapper) {
  border-radius: 14px; background: #f7faee; box-shadow: 0 0 0 1px #e6edd6 inset;
  padding: 5px 14px; min-height: 46px;
}
.auth-card :deep(.el-input__wrapper.is-focus) {
  background: #fff; box-shadow: 0 0 0 1.5px #c2e07c inset, 0 0 0 4px rgba(194, 224, 124, .22);
}
.login-btn.el-button {
  height: 48px; border: 0; border-radius: 999px; font-size: 15px; font-weight: 800;
  color: #171a14 !important; letter-spacing: 2px;
  background: linear-gradient(135deg, #d8ed9f, #c2e07c);
  box-shadow: 0 10px 20px rgba(150, 190, 70, .28);
}
.login-btn.el-button:hover, .login-btn.el-button:focus-visible {
  background: linear-gradient(135deg, #d2ea92, #b9da6c); color: #171a14;
}
.auth-divider { margin: 18px 0 14px; }
.auth-divider :deep(.el-divider__text) { color: var(--muted, #6d7565); font-size: 12px; background: #fff; }
.face-btn.el-button {
  height: 46px; border-radius: 999px; background: #f7faee;
  border-color: #e0eaca; color: #5f7f22; font-weight: 700;
}
.face-btn.el-button:hover { background: #eef7dc; border-color: #c2e07c; color: #4f6d18; }
.face-btn :deep(.app-icon) { margin-right: 6px; }
.face-note { margin: 10px 0 0; font-size: 11px; color: #9aa391; text-align: center; line-height: 1.6; }
.mock-tag { margin-left: 4px; }
.auth-footer { text-align: center; margin-top: 16px; font-size: 12.5px; color: var(--muted, #6d7565); }
.auth-footer a { color: #5f7f22; font-weight: 700; text-decoration: none; }
.srv-entry {
  display: flex; align-items: center; justify-content: center; gap: 5px;
  margin: 14px auto 0; padding: 4px 10px; border: 0; background: none;
  color: #8a937e; font-size: 11.5px; font-weight: 600; cursor: pointer;
}
.srv-entry:active { color: #5f7f22; }
@media (max-width: 480px) {
  .auth-card { max-width: 100%; }
  .auth-card :deep(.el-card__body) { padding: 26px 18px 18px; }
}
</style>
