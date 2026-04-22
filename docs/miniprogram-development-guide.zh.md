# 微信小程序开发指南

> 面向小程序生态新手的实操手册——从账号注册到正式发布，附本项目适配说明。

---

## 1. 账号注册

### 1.1 注册小程序账号

1. 访问 [mp.weixin.qq.com](https://mp.weixin.qq.com)，点击 **立即注册**
2. 账号类型选择 **小程序**
3. 填写邮箱并设置密码（该邮箱不能已绑定公众号）
4. 验证邮箱，完成主体身份认证（个人或企业）
5. 注册完成后登录管理后台，记录你的 **AppID**——每个项目都需要用到

> **企业主体**可解锁微信支付、用户数据接口及更高的每日调用限额。个人训练工具使用个人主体即可，但直播等少数接口仅对企业开放。

### 1.2 查找 AppID

设置 → 开发设置 → 小程序 ID

---

## 2. 安装开发者工具

从以下地址下载 **微信开发者工具**：
[developers.weixin.qq.com/miniprogram/dev/devtools/download.html](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)

选择 **稳定版**，支持 macOS 和 Windows。

安装完成后，用微信扫码登录。

---

## 3. 创建新项目

1. 在开发者工具中点击 **+**（新建项目）
2. 填写以下信息：
   - **项目名称**：BadmintonCoach
   - **目录**：指向本仓库的 `miniprogram/` 目录
   - **AppID**：填入你的 AppID（无账号时可填测试 AppID `wx...` 进行本地调试）
   - **模板**：选择 **不使用模板**——代码全部手写
3. 点击 **新建**

开发者工具打开后，左侧为模拟器，中间为代码编辑器，底部为控制台。

---

## 4. 小程序文件结构

每个页面由四种类型的文件组成：

| 扩展名 | 作用 | Web 对应 |
|--------|------|---------|
| `.wxml` | 模板标记 | HTML |
| `.wxss` | 样式（CSS 子集） | CSS |
| `.js` | 页面逻辑 | JavaScript |
| `.json` | 页面/组件配置 | — |

项目根目录的全局文件：

```
miniprogram/
├── app.js          # 全局生命周期钩子、全局数据
├── app.json        # 路由（页面列表）、全局窗口配置、tabBar
├── app.wxss        # 全局样式
├── project.config.json   # 开发者工具项目配置（AppID 等）
└── pages/
    ├── index/      # 上传 + 分析页
    │   ├── index.wxml
    │   ├── index.wxss
    │   ├── index.js
    │   └── index.json
    └── result/     # 战报 / 雷达图页
        ├── result.wxml
        ├── result.wxss
        ├── result.js
        └── result.json
```

### `app.json` 关键字段

```json
{
  "pages": [
    "pages/index/index",
    "pages/result/result"
  ],
  "window": {
    "navigationBarTitleText": "BadmintonCoach",
    "navigationBarBackgroundColor": "#0f172a",
    "navigationBarTextStyle": "white",
    "backgroundColor": "#0f172a"
  }
}
```

---

## 5. 本项目使用的核心 API

### 5.1 视频选择

```js
wx.chooseMedia({
  count: 1,
  mediaType: ['video'],
  sourceType: ['album', 'camera'],
  maxDuration: 300,   // 秒
  success(res) {
    const tempFilePath = res.tempFiles[0].tempFilePath;
    // 上传这个路径
  }
})
```

### 5.2 文件上传（到 FastAPI 后端）

小程序不能使用 `fetch` / `XMLHttpRequest`，需使用 `wx.uploadFile`：

```js
wx.uploadFile({
  url: 'https://your-backend.com/api/analyze',
  filePath: tempFilePath,
  name: 'file',   // 必须与 FastAPI 的 File(...) 参数名一致
  success(res) {
    const { task_id } = JSON.parse(res.data);
    pollStatus(task_id);
  }
})
```

### 5.3 轮询任务状态

```js
function pollStatus(taskId) {
  const timer = setInterval(() => {
    wx.request({
      url: `https://your-backend.com/api/status/${taskId}`,
      success({ data }) {
        if (data.status === 'done') {
          clearInterval(timer);
          // 跳转结果页，通过 globalData 或 wx.navigateTo 参数传递数据
        }
        if (data.status === 'error') {
          clearInterval(timer);
          wx.showToast({ title: data.message, icon: 'error' });
        }
      }
    });
  }, 1500);
}
```

### 5.4 Canvas 2D 雷达图

小程序支持两种 Canvas 上下文：

- **旧版** `wx.createCanvasContext('id')` — 已废弃但仍被广泛使用
- **新版** `Canvas 2D`，通过 `this.createSelectorQuery()` 获取——**推荐使用**，与 Web Canvas API 基本一致

```js
// result.js
const query = this.createSelectorQuery();
query.select('#radarCanvas')
  .fields({ node: true, size: true })
  .exec((res) => {
    const canvas = res[0].node;
    const ctx = canvas.getContext('2d');
    drawRadar(ctx, canvas.width, canvas.height, scores);
  });
```

```xml
<!-- result.wxml -->
<canvas type="2d" id="radarCanvas" style="width:300px;height:300px;" />
```

> Chart.js **无法**在小程序中运行。雷达图必须用原生 Canvas 2D 手动绘制，或使用小程序兼容的图表库，如 **wx-charts** 或 **F2**。

### 5.5 保存画布为图片

```js
wx.canvasToTempFilePath({
  canvas: canvasNode,   // 来自 Canvas 2D query 的节点
  success(res) {
    wx.saveImageToPhotosAlbum({
      filePath: res.tempFilePath,
      success() { wx.showToast({ title: '已保存到相册' }) }
    });
  }
})
```

需在 `app.json` 中声明权限：
```json
{
  "requiredPrivateInfos": ["saveImageToPhotosAlbum"]
}
```

### 5.6 页面间跳转

```js
// 跳转到新页面
wx.navigateTo({ url: '/pages/result/result?taskId=abc123' })

// 传递大量数据时用 globalData，避免 URL 参数长度限制
getApp().globalData.analysisResult = result;
```

---

## 6. 网络请求限制

小程序生产环境**强制要求 HTTPS**。开发阶段可临时关闭校验：

开发者工具 → 右上角**详情** → 本地设置 → 勾选 **不校验合法域名**

正式发布前，需将后端域名加入白名单：

小程序管理后台 → 开发 → 开发管理 → 服务器域名 → `request 合法域名` / `uploadFile 合法域名`

填入你部署的后端域名（如 `https://api.badmintoncoach.com`）。

---

## 7. 后端部署要求

现有的 FastAPI 后端（`web/`）无需改动任何代码，但必须满足：

1. **部署在公网服务器**（非 localhost），具备域名
2. **通过 HTTPS 提供服务**（需 SSL 证书——可使用 Let's Encrypt 或云厂商托管证书）
3. **域名已在小程序管理后台登记**（见第 6 节）

常见部署方案对比：

| 方案 | 难度 | 费用 |
|------|------|------|
| 腾讯云轻量服务器 + Nginx | 中 | 低（约 40 元/月起） |
| Railway / Render（Docker） | 低 | 有免费额度 |
| 阿里云 ECS | 中 | 低（约 40 元/月起） |

本地开发阶段可使用 HTTPS 隧道工具代替服务器：
```bash
# ngrok（免费版）
ngrok http 8000
# 将生成的 https://xxxx.ngrok.io 地址填入开发者工具
```

---

## 8. 开发调试流程

```
1. 在开发者工具中编辑 .wxml / .wxss / .js（热重载，无需重启）
2. 模拟器预览——大多数功能可用；摄像头/相册需真机调试
3. 真机预览：
   开发者工具 → 预览 → 手机微信扫码 → 手机打开
4. 真机调试：
   开发者工具 → 真机调试 → USB 连接或扫码连接手机
```

---

## 9. 权限与隐私

访问相册、摄像头或麦克风的小程序，必须在 `app.json` 中声明用途说明：

```json
{
  "permission": {
    "scope.album": {
      "desc": "用于保存您的训练战绩图"
    },
    "scope.writePhotosAlbum": {
      "desc": "保存战绩图到相册"
    }
  }
}
```

用户首次触发需授权的 API 时，微信会自动弹出系统权限对话框。

---

## 10. 发布流程

1. **开发者工具 → 上传** — 将当前代码上传到管理后台，生成开发版草稿
2. **管理后台 → 版本管理** — 提交审核
3. 微信审核周期约 **1~3 个工作日**（更新版本通常更快）
4. 审核通过后，点击 **发布** 正式上线

正式发布前可进行内测：
- 在管理后台 → 开发者管理 → 体验成员 中添加测试者微信号
- 测试者扫描管理后台提供的二维码即可访问体验版

---

## 11. 本项目的适配方案

Web 前端（`web/static/index.html`）由小程序完整替代，Python 后端（`web/`）保持不变——部署在服务器上，由小程序通过 HTTPS 调用。

| Web 组件 | 小程序对应实现 |
|---------|--------------|
| 拖拽上传区域 | `wx.chooseMedia` 按钮 |
| `fetch('/api/analyze')` | `wx.uploadFile` |
| `setInterval` + `fetch('/api/status')` | `setInterval` + `wx.request` |
| Chart.js 雷达图 | Canvas 2D 手动绘制 |
| `canvas.toDataURL()` PNG 导出 | `wx.canvasToTempFilePath` + `wx.saveImageToPhotosAlbum` |
| 头像 `<img>` | `<image>` 组件，圆形裁剪通过 canvas arc+clip 实现 |
| 语言切换按钮 | 相同逻辑，`this.setData({ lang })` |
| 深色主题 CSS | WXSS 使用同一套色彩变量 |

新增目录结构（与现有 `web/` 并列）：

```
miniprogram/
├── app.js
├── app.json
├── app.wxss
├── project.config.json
└── pages/
    ├── index/          # 上传、进度、等待
    └── result/         # 雷达图战报、教练点评、保存 PNG
```
