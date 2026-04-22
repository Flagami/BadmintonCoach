# WeChat Mini Program Development Guide

> A practical walkthrough for developers new to the WeChat Mini Program ecosystem — from account registration to production release, with notes specific to this project's adaptation.

---

## 1. Account Registration

### 1.1 Register a Mini Program Account

1. Visit [mp.weixin.qq.com](https://mp.weixin.qq.com) and click **立即注册 (Register Now)**
2. Select account type: **小程序 (Mini Program)**
3. Fill in your email address and set a password (email must not already be bound to a WeChat Official Account)
4. Verify your email and complete identity verification (individual or enterprise)
5. After registration, log in to the admin console and note your **AppID** — you will need it in every project

> **Enterprise accounts** unlock payment, user data APIs, and higher daily request limits. For a personal training tool, an individual account is sufficient, though some APIs (e.g. live streaming) are enterprise-only.

### 1.2 Locate Your AppID

Settings → Development Settings → AppID (小程序ID)

---

## 2. Install the Developer Tools

Download **微信开发者工具 (WeChat DevTools)** from:
[developers.weixin.qq.com/miniprogram/dev/devtools/download.html](https://developers.weixin.qq.com/miniprogram/dev/devtools/download.html)

Choose the **Stable** build. Available for macOS and Windows.

After installation, scan the QR code with your WeChat mobile app to log in.

---

## 3. Create a New Project

1. Click **+** (New Project) in DevTools
2. Fill in:
   - **Project name**: BadmintonCoach
   - **Directory**: point to `miniprogram/` inside this repo
   - **AppID**: paste your AppID (or use the test AppID `wx...` for local testing without an account)
   - **Template**: Select **不使用模板 (No template)** — we write everything from scratch
3. Click **New**

DevTools opens the project with a built-in simulator (left panel), code editor (center), and console (bottom).

---

## 4. Mini Program File Structure

A Mini Program is composed of four file types per page:

| Extension | Role | Web equivalent |
|-----------|------|----------------|
| `.wxml` | Template markup | HTML |
| `.wxss` | Styles (subset of CSS) | CSS |
| `.js` | Page logic | JavaScript |
| `.json` | Page/component config | — |

Global files at the project root:

```
miniprogram/
├── app.js          # Global lifecycle hooks, global data
├── app.json        # Router (pages list), global window config, tabBar
├── app.wxss        # Global styles
├── project.config.json   # DevTools project settings (AppID, etc.)
└── pages/
    ├── index/      # Upload + analysis page
    │   ├── index.wxml
    │   ├── index.wxss
    │   ├── index.js
    │   └── index.json
    └── result/     # Report / radar card page
        ├── result.wxml
        ├── result.wxss
        ├── result.js
        └── result.json
```

### Key `app.json` fields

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

## 5. Core APIs Used in This Project

### 5.1 Video Selection

```js
wx.chooseMedia({
  count: 1,
  mediaType: ['video'],
  sourceType: ['album', 'camera'],
  maxDuration: 300,   // seconds
  success(res) {
    const tempFilePath = res.tempFiles[0].tempFilePath;
    // upload this path
  }
})
```

### 5.2 File Upload (to FastAPI backend)

Mini Programs cannot use `fetch` / `XMLHttpRequest`. Use `wx.uploadFile`:

```js
wx.uploadFile({
  url: 'https://your-backend.com/api/analyze',
  filePath: tempFilePath,
  name: 'file',                        // must match FastAPI's File(...) parameter name
  success(res) {
    const { task_id } = JSON.parse(res.data);
    pollStatus(task_id);
  }
})
```

### 5.3 Polling Task Status

```js
function pollStatus(taskId) {
  const timer = setInterval(() => {
    wx.request({
      url: `https://your-backend.com/api/status/${taskId}`,
      success({ data }) {
        if (data.status === 'done') {
          clearInterval(timer);
          // navigate to result page, passing data via globalData or wx.navigateTo params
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

### 5.4 Radar Chart via Canvas 2D

Mini Programs support two canvas contexts:

- **Legacy** `wx.createCanvasContext('id')` — deprecated but still widely used
- **New** `Canvas 2D` via `this.createSelectorQuery()` — recommended, matches web Canvas API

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

> Chart.js does **not** run in Mini Programs. The radar chart must be drawn with raw Canvas 2D calls or a Mini Program–compatible chart library such as **wx-charts** or **F2**.

### 5.5 Save Canvas as Image

```js
wx.canvasToTempFilePath({
  canvas: canvasNode,       // from Canvas 2D query
  success(res) {
    wx.saveImageToPhotosAlbum({
      filePath: res.tempFilePath,
      success() { wx.showToast({ title: '已保存到相册' }) }
    });
  }
})
```

Required permission in `app.json`:
```json
{
  "requiredPrivateInfos": ["saveImageToPhotosAlbum"]
}
```

### 5.6 Navigation Between Pages

```js
// push a new page
wx.navigateTo({ url: '/pages/result/result?taskId=abc123' })

// pass large data via globalData instead of URL params
getApp().globalData.analysisResult = result;
```

---

## 6. Network Request Constraints

Mini Programs enforce **HTTPS-only** requests in production. During development you can bypass this:

DevTools → Details (右上角详情) → Local Settings → ☑ **不校验合法域名** (Don't validate domain names)

For production, the backend domain must be added to the whitelist:

Mini Program Admin Console → 开发 → 开发管理 → 服务器域名 → `request合法域名` / `uploadFile合法域名`

Add your deployed backend domain (e.g. `https://api.badmintoncoach.com`).

---

## 7. Backend Deployment Requirements

The existing FastAPI backend (`web/`) works without code changes. It must be:

1. **Deployed to a public server** (not localhost) with a domain name
2. **Served over HTTPS** (SSL certificate required — use Let's Encrypt or a cloud provider's managed cert)
3. **Domain registered** in the Mini Program admin console (see Section 6)

Typical deployment options:

| Option | Ease | Cost |
|--------|------|------|
| Tencent Cloud CVM + Nginx | Medium | Low |
| Railway / Render (Docker) | Easy | Free tier available |
| Aliyun ECS | Medium | Low |

For local development and testing, use an HTTPS tunnel:
```bash
# ngrok (free tier)
ngrok http 8000
# copy the https://xxxx.ngrok.io URL into DevTools
```

---

## 8. Development Workflow

```
1. Edit .wxml / .wxss / .js in DevTools (hot reload, no restart needed)
2. Simulator preview — most features work; camera/album use real device
3. Real device preview:
   DevTools → Preview → scan QR with WeChat → opens on phone
4. Debug on device:
   DevTools → Real Device Debugging → connect phone via USB or QR
```

---

## 9. Permissions & Privacy

Mini Programs that access album, camera, or microphone must declare usage descriptions. Add to `app.json`:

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

The first time a user triggers a permission-gated API, WeChat shows a system dialog automatically.

---

## 10. Release Process

1. **DevTools → Upload** — uploads the current code to the Mini Program Admin Console as a draft
2. **Admin Console → 版本管理** — submit the draft for review
3. WeChat review takes **1–3 business days** (usually faster for updates)
4. After approval, click **发布 (Release)** to go live

For internal testing before review:
- Add tester WeChat IDs in Admin Console → 开发者管理 → 体验成员
- Testers scan the QR in Admin Console to access the experience version

---

## 11. This Project's Adaptation Plan

The web frontend (`web/static/index.html`) will be **replaced** by a Mini Program. The Python backend (`web/`) stays unchanged — it runs on a server the Mini Program calls over HTTPS.

| Web component | Mini Program equivalent |
|---------------|------------------------|
| Drag-and-drop upload area | `wx.chooseMedia` button |
| `fetch('/api/analyze')` | `wx.uploadFile` |
| `setInterval` + `fetch('/api/status')` | `setInterval` + `wx.request` |
| Chart.js radar chart | Canvas 2D raw drawing |
| `canvas.toDataURL()` PNG export | `wx.canvasToTempFilePath` + `wx.saveImageToPhotosAlbum` |
| Avatar `<img>` | `<image>` component with `clip-path` via canvas |
| Language toggle button | Same pattern, `this.setData({ lang })` |
| Dark theme CSS | WXSS with same CSS variables |

New directory structure (added alongside existing `web/`):

```
miniprogram/
├── app.js
├── app.json
├── app.wxss
├── project.config.json
└── pages/
    ├── index/          # Upload, progress, waiting
    └── result/         # Radar card, coach report, save PNG
```
