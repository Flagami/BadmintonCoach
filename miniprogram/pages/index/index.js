const app = getApp();

Page({
  data: {
    phase: 'idle',      // 'idle' | 'processing' | 'error'
    selectedFile: null, // { name, sizeStr, path }
    progress: 0,
    progressMsg: '等待上传...',
    errorMsg: '',
  },

  _pollTimer: null,

  onUnload() {
    this._clearTimer();
  },

  _clearTimer() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
  },

  pickVideo() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['video'],
      sourceType: ['album', 'camera'],
      maxDuration: 600,
      success: (res) => {
        const file = res.tempFiles[0];
        if (file.size > 500 * 1024 * 1024) {
          wx.showToast({ title: '视频不能超过 500 MB', icon: 'error' });
          return;
        }
        const rawName = file.tempFilePath.split('/').pop() || 'video.mp4';
        const sizeStr = (file.size / 1024 / 1024).toFixed(1) + ' MB';
        this.setData({
          selectedFile: { path: file.tempFilePath, name: rawName, sizeStr },
        });
      },
      fail: (err) => {
        if (err.errMsg && !err.errMsg.includes('cancel')) {
          wx.showToast({ title: '选择视频失败', icon: 'none' });
        }
      },
    });
  },

  startAnalysis() {
    const { selectedFile } = this.data;
    if (!selectedFile) return;

    this.setData({ phase: 'processing', progress: 2, progressMsg: '上传视频中...' });

    wx.uploadFile({
      url: app.globalData.apiBase + '/api/analyze',
      filePath: selectedFile.path,
      name: 'file',
      success: (res) => {
        if (res.statusCode !== 200) {
          this._onError('服务器拒绝请求：HTTP ' + res.statusCode);
          return;
        }
        let body;
        try { body = JSON.parse(res.data); } catch {
          this._onError('服务器响应格式错误');
          return;
        }
        if (!body.task_id) {
          this._onError('未获取到任务 ID');
          return;
        }
        this._pollStatus(body.task_id);
      },
      fail: (err) => {
        this._onError('上传失败：' + (err.errMsg || '网络错误'));
      },
    });
  },

  _pollStatus(taskId) {
    this.setData({ progressMsg: '提取骨骼数据...' });
    this._pollTimer = setInterval(() => {
      wx.request({
        url: app.globalData.apiBase + '/api/status/' + taskId,
        method: 'GET',
        success: ({ statusCode, data }) => {
          if (statusCode !== 200 || !data) return;
          this.setData({ progress: data.progress || 0, progressMsg: data.message || '' });
          if (data.status === 'done') {
            this._clearTimer();
            app.globalData.analysisResult = data.result;
            wx.navigateTo({ url: '/pages/result/result' });
          } else if (data.status === 'error') {
            this._clearTimer();
            this._onError(data.message || '分析失败，请重试');
          }
        },
        // network hiccup: keep polling silently
      });
    }, 1500);
  },

  _onError(msg) {
    this._clearTimer();
    this.setData({ phase: 'error', errorMsg: msg });
  },

  resetPage() {
    this._clearTimer();
    this.setData({
      phase: 'idle',
      selectedFile: null,
      progress: 0,
      progressMsg: '等待上传...',
      errorMsg: '',
    });
  },
});
