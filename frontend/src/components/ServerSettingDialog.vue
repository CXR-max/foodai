<script setup lang="ts">
// App 内「服务器设置」弹窗：填写/测试后端地址，保存后立即生效（重载页面）
import AppIcon from '@/components/AppIcon.vue'
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getDefaultApiBase,
  getSavedApiBase,
  normalizeApiBase,
  pingServer,
  resetApiBase,
  saveApiBase,
} from '@/utils/serverConfig'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [v: boolean] }>()

const input = ref('')
const testing = ref(false)
const saving = ref(false)
const probe = ref<'idle' | 'ok' | 'fail'>('idle')

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    input.value = getSavedApiBase() || getDefaultApiBase() || ''
    probe.value = 'idle'
  },
)

function validUrl(apiBase: string): boolean {
  try {
    const u = new URL(apiBase)
    return u.protocol === 'http:' || u.protocol === 'https:'
  } catch {
    return false
  }
}

async function test() {
  const base = normalizeApiBase(input.value)
  if (!validUrl(base)) {
    ElMessage.warning('地址格式不对，示例：http://192.168.1.100:8000')
    return
  }
  testing.value = true
  probe.value = 'idle'
  try {
    probe.value = (await pingServer(base)) ? 'ok' : 'fail'
  } finally {
    testing.value = false
  }
}

async function save() {
  const base = normalizeApiBase(input.value)
  if (!base) {
    ElMessage.warning('请先填写后端地址')
    return
  }
  if (!validUrl(base)) {
    ElMessage.warning('地址格式不对，示例：http://192.168.1.100:8000')
    return
  }
  saving.value = true
  try {
    saveApiBase(base)
    emit('update:modelValue', false)
    ElMessage.success('已保存，正在连接…')
    // 接口地址在模块加载时读取，重新加载页面最稳妥
    setTimeout(() => window.location.reload(), 350)
  } finally {
    saving.value = false
  }
}

function useDefault() {
  resetApiBase()
  input.value = getDefaultApiBase() || ''
  probe.value = 'idle'
  if (!input.value) ElMessage.info('当前构建没有内置默认地址，请手动填写')
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    title="服务器设置"
    width="88%"
    align-center
    append-to-body
    class="srv-dialog"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <p class="srv-tip">
      手机 App 需要连接电脑上运行的后端服务。手机与电脑连同一个 Wi-Fi 时，填电脑的局域网地址即可。
    </p>
    <el-input
      v-model="input"
      size="large"
      clearable
      placeholder="例如 http://192.168.1.100:8000"
      @keyup.enter="save"
    >
      <template #prefix>
        <AppIcon name="link" :size="15" />
      </template>
    </el-input>
    <p class="srv-hint">
      只需填 <code>IP:端口</code>，会自动补全 <code>http://</code> 与 <code>/api</code>。
      若用公网/内网穿透地址，填对应的 HTTPS 地址。
    </p>
    <div v-if="probe !== 'idle'" class="srv-probe" :class="probe">
      <AppIcon :name="probe === 'ok' ? 'check' : 'alert'" :size="14" />
      {{ probe === 'ok' ? '连接成功，后端正常响应' : '连不上，请检查电脑后端是否启动、防火墙是否放行 8000 端口、是否同一 Wi-Fi' }}
    </div>
    <div class="srv-actions">
      <el-button :loading="testing" @click="test">
        <AppIcon name="bolt" :size="14" /> 测试连接
      </el-button>
      <el-button type="success" :loading="saving" @click="save">
        <AppIcon name="check" :size="14" /> 保存并连接
      </el-button>
    </div>
    <div class="srv-foot">
      <button type="button" class="srv-link" @click="useDefault">
        <AppIcon name="refresh" :size="13" /> 恢复内置默认地址
      </button>
      <span v-if="getDefaultApiBase()" class="srv-default">默认：{{ getDefaultApiBase() }}</span>
    </div>
  </el-dialog>
</template>

<style scoped>
.srv-tip { margin: 0 0 12px; font-size: 13px; line-height: 1.7; color: var(--ink-2, #3f4639); }
.srv-hint { margin: 8px 2px 0; font-size: 11.5px; line-height: 1.6; color: var(--muted, #6d7565); }
.srv-hint code { background: var(--mint, #e9f3cc); padding: 1px 5px; border-radius: 5px; font-size: 11px; }
.srv-probe {
  display: flex; align-items: flex-start; gap: 6px; margin-top: 10px;
  padding: 9px 11px; border-radius: 12px; font-size: 12px; line-height: 1.55; font-weight: 600;
}
.srv-probe.ok { background: #eef7dc; color: #5c7f1e; }
.srv-probe.fail { background: #fdeeec; color: #be4a3c; }
.srv-actions { display: flex; gap: 8px; margin-top: 16px; }
.srv-actions .el-button { flex: 1; margin: 0; height: 42px; border-radius: 999px; font-weight: 700; }
.srv-foot { display: flex; flex-direction: column; align-items: center; gap: 4px; margin-top: 14px; }
.srv-link {
  display: inline-flex; align-items: center; gap: 4px; border: 0; background: none;
  color: var(--green-tx, #6f9226); font-size: 12px; font-weight: 700; padding: 4px 8px; cursor: pointer;
}
.srv-default { font-size: 10.5px; color: var(--muted, #6d7565); word-break: break-all; text-align: center; }
</style>
