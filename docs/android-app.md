# Android App（混合应用）打包与分发说明

> 采用 **Capacitor 8 套壳**：把 `frontend/dist`（现有的 Vue 3 移动端页面）装进 Android WebView，外面加一层原生壳负责图标、启动页、权限、签名与安装。
> 后端仍然是现有的 FastAPI 服务，APK 里**不包含任何 API Key**。

## 1. 应用信息

| 项 | 值 |
|---|---|
| 应用名 | 识膳智行 |
| 包名（applicationId） | `com.shishanzhixing.app` |
| 版本 | `1.0.4`（versionCode 5，运动地图实时定位修复：定位中即显示真实位置） |
| 最低系统 | Android 7.0（minSdk 24） |
| 编译 / 目标 SDK | 36 |
| 图标 / 启动页 | 纸绿渐变 + 餐盘嫩芽 Logo（`frontend/android/app/src/main/res`） |
| 打包方式 | Capacitor 8（`frontend/capacitor.config.ts`），含 `@capacitor/app` 返回键适配 |
| 当前安装包 | `release/识膳智行-v1.0.4.apk`（约 16 MB，APK Signature Scheme v2 已签名） |
| 当前包 SHA-256 | `b54d143ee2949547dce57cd711e636adea33abc960982e8cbbb19176c02c77a1` |

## 2. 给别人的安装与使用（同一 Wi-Fi，A 方案）

1. 把你的电脑和对方手机连到**同一个 Wi-Fi**。
2. 电脑启动后端（必须监听 `0.0.0.0`，让局域网能访问）：`cd backend && ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
3. Windows 防火墙放行 TCP **8000** 端口（首次启动时弹窗选「允许」，或手动加入站规则）。
4. 把 `release/识膳智行-v1.0.4.apk` 发给对方（微信 / QQ / 网盘均可），对方点开并允许「安装未知来源应用」。
5. 打开 App：默认已内置打包时填写的服务器地址（本次为 `http://192.168.1.121:8000`，对应 `.../api`）。
   - 如果电脑 IP 变了或换了网络：在登录页点底部 **服务器设置**，填 `电脑IP:8000`（只填 `IP:端口` 即可，会自动补全 `http://` 和 `/api`），可先点「测试连接」，再「保存并连接」。
   - 对方手机浏览器也能先访问 `http://电脑IP:8000/docs` 验证网络是否通。

**注意：** 手机 App 只是前端，登录、识别、方案、社区等所有数据都来自电脑上的后端。电脑关机 / 后端没开 / 不在同一网络时，对方打不开也登不上。云端大模型的额度消耗的是你 `backend/.env` 里配置的 Key，人多时可能触发限流并自动降级为备用模型或「本地模拟」，请按演示人数控制使用。

如需对方在任何网络都能用：需要把后端部署到公网（HTTPS 域名或内网穿透），然后在 App 的服务器设置里填那个公网地址；正式上线时应使用 HTTPS，并把 `capacitor.config.ts` 里的 `cleartext` 关掉。

## 3. 服务器地址与 CORS

- 地址读取顺序（`frontend/src/utils/serverConfig.ts`）：App 内保存的地址（`localStorage.foodai_api_base`）→ 构建时注入的 `VITE_DEFAULT_SERVER` → `VITE_API_BASE` → `/api`。
- 构建默认地址：`VITE_DEFAULT_SERVER=http://<电脑IP>:8000 npm run build`（不用写 `/api`）。
- 后端 CORS 默认放行 `http://localhost`、`https://localhost`、`capacitor://localhost`（App 壳）以及本机开发地址；自定义域名时改 `backend/.env` 的 `CORS_ORIGINS`。
- 明文 HTTP：`capacitor.config.ts` 设 `androidScheme: 'http'`、`cleartext: true`，`AndroidManifest.xml` 设 `usesCleartextTraffic="true"`，这样 `http://局域网IP:8000` 可直接请求，不会触发混合内容拦截。

## 4. 重新打包步骤

环境要求：**JDK 21**、**Android SDK Platform 36**（Gradle 会再自动下载 Build-Tools 35/36 与 AndroidX 依赖）。本机已安装在 `C:\Users\cxrcx\AppData\Local\foodai-build\`（JDK / SDK / Gradle 发行包，不随仓库提交）。

```powershell
# 1) 构建前端（替换成当前电脑局域网 IP）
cd frontend
$env:VITE_DEFAULT_SERVER = "http://192.168.1.121:8000"
npm run build

# 2) 同步到 Android 工程（会复制 dist 到 app/src/main/assets/public）
npx cap sync android

# 3) 配置环境并打 release 包
$env:JAVA_HOME = "C:\Users\cxrcx\AppData\Local\foodai-build\jdk21\jdk-21.0.13.1+2"
$env:ANDROID_HOME = "C:\Users\cxrcx\AppData\Local\foodai-build\sdk"
cd android
.\gradlew.bat assembleRelease
```

产物：`frontend/android/app/build/outputs/apk/release/app-release.apk`，复制并改名为 `release/识膳智行-v<版本>.apk` 即可分发。

> 如果 `npx cap sync android` 更新静态资源时报安全删除失败，可手动把 `frontend/dist` 全量覆盖到 `frontend/android/app/src/main/assets/public/`（`index.html`、`assets/`、`favicon.svg`、`mediapipe/`、`models/`）。
>
> 新增 Capacitor 插件时如果 sync 在清理 `capacitor-cordova-android-plugins` 阶段中断，需要确认两处已写入：`android/capacitor.settings.gradle` 增加 `include ':capacitor-xxx'` 与 `projectDir`，`android/app/capacitor.build.gradle` 的 `dependencies` 增加 `implementation project(':capacitor-xxx')`（当前已含 `@capacitor/app`）。

### 签名说明

- 签名文件：`frontend/android/keystore/foodai-release.jks`，密码与别名在 `frontend/android/keystore.properties`；两者均已在 `.gitignore`，**绝不提交**。
- 这个签名是后续覆盖安装的身份凭证：**妥善备份**；若丢失，已安装旧版的手机无法直接升级（只能卸载重装）。
- 首次生成命令（如需重建，keytool 随 JDK 提供）：

```powershell
keytool -genkeypair -v -keystore keystore/foodai-release.jks -alias foodai ^
  -keyalg RSA -keysize 2048 -validity 10000 ^
  -dname "CN=ShiShan ZhiXing, OU=FoodAI, O=FoodAI, L=Shanghai, ST=Shanghai, C=CN"
```

`frontend/android/app/build.gradle` 会自动读取 `android/keystore.properties` 配置 `signingConfigs.release`。

### 发新版

1. 改 `frontend/android/app/build.gradle`：`versionCode +1`、更新 `versionName`。
2. 重新执行第 4 节步骤。
3. 同一签名的新 APK 可直接覆盖安装。

## 5. 权限与能力边界

`AndroidManifest.xml` 已声明：网络、相机（拍照拍食物 / 人脸登录）、定位（运动轨迹、领地跑）。相册/文件选择走系统选择器，不需要额外存储权限；App 仅竖屏、键盘弹出使用 `adjustResize`。

- ✅ 所有 Vue 页面与交互、拍照/选图、上传、ECharts、地图瓦片（需联网）均按网页方式工作。
- ✅ Android 硬件返回键已适配：页内有历史时后退一页，在最外层页面时退到后台（`@capacitor/app` + `main.ts` 监听 `backButton`）；App 内各页面自带的圆形返回按钮逻辑不变。
- ⚠️ 人脸登录用的是浏览器摄像头（`getUserMedia`），首次需授予相机权限；未在真机验证前，权限弹窗与具体机型兼容性需实测。
- ⚠️ 当前 APK 尚未在真机上安装走查（构建机没有连接 Android 手机/模拟器），Web 端已用手机视口验证页面与服务器设置流程；首次真机安装后建议检查相机/定位授权、键盘弹起与状态栏安全区。
- ❌ **Web Bluetooth 在 Android WebView 中不可用**：手环「浏览器蓝牙实时模式」不能在 APK 壳里使用；手环数据仍可通过设备页的导入/同步方案使用。若以后需要 App 直连手环，需另写 Capacitor 原生蓝牙插件。
- 明文 HTTP 与自签环境仅适合局域网演示；对外发布请换 HTTPS 后端。
