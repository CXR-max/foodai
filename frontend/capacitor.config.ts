import type { CapacitorConfig } from '@capacitor/cli'

// Capacitor 壳配置：把 frontend/dist 打包成 Android App
// - androidScheme: 'http' → 页面 origin 为 http://localhost，后端用局域网 http://ip:8000 时不会触发混合内容拦截
// - cleartext: true → 允许 http 明文请求（局域网/演示环境用；正式上线建议后端上 HTTPS 后关掉）
// - 后端地址不写死在这里：App 内「服务器设置」可改，构建时用 VITE_DEFAULT_SERVER 给默认值
const config: CapacitorConfig = {
  appId: 'com.shishanzhixing.app',
  appName: '识膳智行',
  webDir: 'dist',
  server: {
    androidScheme: 'http',
    cleartext: true,
  },
  android: {
    allowMixedContent: true,
  },
}

export default config
