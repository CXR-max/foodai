// 应用入口：注册路由、状态管理、Element Plus（中文语言包）
import { createPinia } from 'pinia'
import { createApp } from 'vue'
import { Capacitor } from '@capacitor/core'
import { App as NativeApp } from '@capacitor/app'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import './style.css'
import './styles/mobile-skin.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn })
app.mount('#app')

// Android App 硬件返回键：有站内历史就后退，已经在最外层页面时退到后台（不直接杀进程）
if (Capacitor.isNativePlatform()) {
  NativeApp.addListener('backButton', () => {
    const state = window.history.state as { back?: string | null } | null
    if (state?.back) router.back()
    else void NativeApp.minimizeApp()
  })
}
