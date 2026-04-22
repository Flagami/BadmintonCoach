// ── Constants ────────────────────────────────────────────────────────────────

const DIM_KEYS = [
  'arm_power', 'footwork', 'core_stability',
  'strike_precision', 'coordination', 'consistency',
];

const DIM_LABELS = {
  en: {
    arm_power:        { full: 'Arm Power',      short: 'Arm' },
    footwork:         { full: 'Footwork',        short: 'Foot' },
    core_stability:   { full: 'Core Stability',  short: 'Core' },
    strike_precision: { full: 'Precision',       short: 'Strike' },
    coordination:     { full: 'Coordination',    short: 'Coord' },
    consistency:      { full: 'Consistency',     short: 'Stay' },
  },
  zh: {
    arm_power:        { full: '手臂爆发力', short: '爆发力' },
    footwork:         { full: '步法灵活度', short: '步法' },
    core_stability:   { full: '躯干稳定性', short: '稳定性' },
    strike_precision: { full: '击球精准度', short: '精准度' },
    coordination:     { full: '身体协调性', short: '协调性' },
    consistency:      { full: '动作一致性', short: '一致性' },
  },
};

const UI = {
  en: {
    scoreLabel:    'Overall Score',
    cardTitle:     '🏸 Battle Report',
    btnSave:       '📸 Save Card',
    btnReset:      '↩ Re-analyze',
    coachTitle:    'Coach Review',
    strengthsHdr:  '✅ Strengths',
    issuesHdr:     '❗ Issues',
    suggestionsHdr:'💡 Tips',
  },
  zh: {
    scoreLabel:    '综合评分',
    cardTitle:     '🏸 实力战报',
    btnSave:       '📸 保存战绩图',
    btnReset:      '↩ 重新分析',
    coachTitle:    '教练点评',
    strengthsHdr:  '✅ 动作亮点',
    issuesHdr:     '❗ 存在问题',
    suggestionsHdr:'💡 训练建议',
  },
};

const TITLES = {
  en: {
    arm_power:        '🔥 Power Aesthete',
    footwork:         '👻 Ghost Steps',
    core_stability:   '⚓ Iron Anchor',
    strike_precision: '🎯 Precision Fort',
    coordination:     '🌊 Fluid Motion',
    consistency:      '🛡️ Steady Force',
    allround:         '👑 All-Round Champion',
  },
  zh: {
    arm_power:        '🔥 暴力美学家',
    footwork:         '👻 鬼步舞王',
    core_stability:   '⚓ 定海神针',
    strike_precision: '🎯 神准铁壁',
    coordination:     '🌊 行云流水',
    consistency:      '🛡️ 实力稳健',
    allround:         '👑 全能王者',
  },
};

// ── Helpers ──────────────────────────────────────────────────────────────────

function scoreColor(s) {
  return s >= 80 ? '#10b981' : s >= 60 ? '#f59e0b' : '#f43f5e';
}

function pickTitle(lang, dims) {
  const vals = DIM_KEYS.map(k => dims[k] ?? 60);
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  if (avg >= 80) return TITLES[lang].allround;
  const topKey = DIM_KEYS.reduce(
    (best, k) => (dims[k] ?? 0) > (dims[best] ?? 0) ? k : best,
    DIM_KEYS[0],
  );
  return TITLES[lang][topKey] || '';
}

function buildDims(lang, dims) {
  return DIM_KEYS.map(key => ({
    key,
    label:      DIM_LABELS[lang][key].full,
    labelShort: DIM_LABELS[lang][key].short,
    score:      dims[key] ?? 60,
    color:      scoreColor(dims[key] ?? 60),
  }));
}

// ── Radar drawing (pure Canvas 2D — no external dependencies) ────────────────

function drawRadar(ctx, size, scores, labels, palette) {
  const n  = scores.length;
  const cx = size / 2;
  const cy = size / 2;
  const r  = size * 0.36;
  const STEP  = (Math.PI * 2) / n;
  const START = -Math.PI / 2;

  function pt(i, radius) {
    const a = START + i * STEP;
    return [cx + radius * Math.cos(a), cy + radius * Math.sin(a)];
  }

  // Grid rings
  ctx.lineWidth = 1;
  [0.25, 0.5, 0.75, 1].forEach(ratio => {
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const [x, y] = pt(i, r * ratio);
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.strokeStyle = palette.grid;
    ctx.stroke();
  });

  // Axis lines
  for (let i = 0; i < n; i++) {
    const [x, y] = pt(i, r);
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(x, y);
    ctx.strokeStyle = palette.grid;
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  // Filled data polygon
  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const [x, y] = pt(i, r * (scores[i] / 100));
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  }
  ctx.closePath();
  ctx.fillStyle = palette.fill;
  ctx.fill();
  ctx.strokeStyle = palette.border;
  ctx.lineWidth = 2;
  ctx.stroke();

  // Data points
  for (let i = 0; i < n; i++) {
    const [x, y] = pt(i, r * (scores[i] / 100));
    ctx.beginPath();
    ctx.arc(x, y, 4, 0, Math.PI * 2);
    ctx.fillStyle = palette.point;
    ctx.fill();
  }

  // Axis labels
  const fontSize = Math.round(size * 0.043);
  ctx.font      = `bold ${fontSize}px sans-serif`;
  ctx.fillStyle = palette.text;
  ctx.textAlign    = 'center';
  ctx.textBaseline = 'middle';
  const lblR = r + fontSize * 1.8;
  for (let i = 0; i < n; i++) {
    const [x, y] = pt(i, lblR);
    ctx.fillText(labels[i], x, y);
  }
}

// ── Export card drawing ───────────────────────────────────────────────────────

function drawExportCard(ctx, W, H, exportData, avatarImg) {
  const { overallScore, dims, lang } = exportData;
  const ui = UI[lang];
  const palette = {
    grid: 'rgba(99,102,241,0.2)', fill: 'rgba(99,102,241,0.28)',
    border: '#818cf8', point: '#f59e0b', text: '#e2e8f0',
  };

  // Background
  ctx.fillStyle = '#1e293b';
  ctx.fillRect(0, 0, W, H);

  // Accent gradient band at top
  const grad = ctx.createLinearGradient(0, 0, W, 155);
  grad.addColorStop(0, 'rgba(99,102,241,0.35)');
  grad.addColorStop(1, 'rgba(245,158,11,0.07)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, 155);

  // Outer border
  ctx.strokeStyle = '#334155';
  ctx.lineWidth = 2;
  ctx.strokeRect(1, 1, W - 2, H - 2);

  // Avatar + score layout
  const hasAvatar = !!avatarImg;
  const AV_R = 38;
  const CENTER_X = W / 2;
  const scoreX = hasAvatar ? CENTER_X + AV_R + 8 : CENTER_X;

  if (hasAvatar) {
    const AV_CX = CENTER_X - AV_R - 8;
    const AV_CY = 78;
    ctx.save();
    ctx.beginPath();
    ctx.arc(AV_CX, AV_CY, AV_R, 0, Math.PI * 2);
    ctx.clip();
    ctx.drawImage(avatarImg, AV_CX - AV_R, AV_CY - AV_R, AV_R * 2, AV_R * 2);
    ctx.restore();
    // Ring around avatar
    ctx.beginPath();
    ctx.arc(AV_CX, AV_CY, AV_R + 3, 0, Math.PI * 2);
    ctx.strokeStyle = '#6366f1';
    ctx.lineWidth = 3;
    ctx.stroke();
  }

  // Overall score
  ctx.fillStyle = '#f59e0b';
  ctx.font = 'bold 70px sans-serif';
  ctx.textAlign    = 'center';
  ctx.textBaseline = 'top';
  ctx.fillText(String(overallScore), scoreX, 22);

  // Score label
  ctx.fillStyle = '#94a3b8';
  ctx.font = '15px sans-serif';
  ctx.fillText(ui.scoreLabel, scoreX, 106);

  // Card title
  ctx.fillStyle = '#e2e8f0';
  ctx.font = 'bold 17px sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(ui.cardTitle, CENTER_X, 128);

  // Divider
  ctx.strokeStyle = '#334155';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(28, 156);
  ctx.lineTo(W - 28, 156);
  ctx.stroke();

  // Radar
  const radarSize = 290;
  const radarLeft = (W - radarSize) / 2;
  const radarTop  = 162;
  const scores  = dims.map(d => d.score);
  const labels  = dims.map(d => d.labelShort);
  ctx.save();
  ctx.translate(radarLeft, radarTop);
  drawRadar(ctx, radarSize, scores, labels, palette);
  ctx.restore();

  // Dimension bars
  const barsTop = radarTop + radarSize + 8;
  const PAD   = 28;
  const LBL_W = 80;
  const VAL_W = 34;
  const BAR_W = W - PAD * 2 - LBL_W - VAL_W - 12;
  const ROW_H = 26;

  dims.forEach((dim, i) => {
    const y = barsTop + i * ROW_H;
    ctx.fillStyle = '#94a3b8';
    ctx.font = '12px sans-serif';
    ctx.textAlign    = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(dim.labelShort, PAD, y + ROW_H / 2);

    // Track
    ctx.fillStyle = '#273549';
    ctx.fillRect(PAD + LBL_W, y + 7, BAR_W, 10);
    // Fill
    ctx.fillStyle = dim.color;
    ctx.fillRect(PAD + LBL_W, y + 7, BAR_W * (dim.score / 100), 10);
    // Value
    ctx.fillStyle = dim.color;
    ctx.textAlign = 'right';
    ctx.fillText(String(dim.score), W - PAD, y + ROW_H / 2);
  });

  // Footer
  ctx.fillStyle  = '#475569';
  ctx.font       = '11px sans-serif';
  ctx.textAlign  = 'center';
  ctx.textBaseline = 'bottom';
  ctx.fillText('BadmintonCoach · Powered by YOLOv8 + LLM', CENTER_X, H - 12);
}

// ── Page ─────────────────────────────────────────────────────────────────────

Page({
  data: {
    lang:         'en',
    ui:           UI.en,
    overallScore: 0,
    playerTitle:  '',
    avatarImage:  '',
    summary:      '',
    strengths:    [],
    issues:       [],
    suggestions:  [],
    dims:         [],
  },

  _result:      null,
  _radarReady:  false,

  onLoad() {
    const result = getApp().globalData.analysisResult;
    if (!result) {
      wx.navigateBack();
      return;
    }
    this._result = result;
    this._applyLang('en');
  },

  onReady() {
    this._drawRadarCanvas();
  },

  // Apply language: update all text data + coach review text
  _applyLang(lang) {
    const r    = this._result;
    const dims = buildDims(lang, r.dimensions || {});
    this.setData({
      lang,
      ui:           UI[lang],
      overallScore: r.overall_score ?? 0,
      playerTitle:  pickTitle(lang, r.dimensions || {}),
      avatarImage:  r._pose_stats?.avatar_image || '',
      summary:      r['summary_'     + lang] || r.summary_zh     || '',
      strengths:    r['strengths_'   + lang] || r.strengths_zh   || [],
      issues:       r['issues_'      + lang] || r.issues_zh      || [],
      suggestions:  r['suggestions_' + lang] || r.suggestions_zh || [],
      dims,
    });
    if (this._radarReady) this._drawRadarCanvas();
  },

  // Draw the visible radar chart using Canvas 2D API
  _drawRadarCanvas() {
    const query = this.createSelectorQuery();
    query.select('#radarCanvas').fields({ node: true, size: true }).exec(res => {
      if (!res || !res[0] || !res[0].node) return;
      const canvas  = res[0].node;
      const cssSize = res[0].width || 300;
      const { pixelRatio: dpr = 1 } = wx.getSystemInfoSync();
      const px = Math.round(cssSize * dpr);

      canvas.width  = px;
      canvas.height = px;
      const ctx = canvas.getContext('2d');
      ctx.scale(dpr, dpr);

      const { dims } = this.data;
      const scores = dims.map(d => d.score);
      const labels = dims.map(d => d.labelShort);
      drawRadar(ctx, cssSize, scores, labels, {
        grid:   'rgba(99,102,241,0.2)',
        fill:   'rgba(99,102,241,0.28)',
        border: '#818cf8',
        point:  '#f59e0b',
        text:   '#e2e8f0',
      });
      this._radarReady = true;
    });
  },

  setLang(e) {
    const lang = e.currentTarget.dataset.lang;
    if (lang === this.data.lang) return;
    this._applyLang(lang);
  },

  // Export the full radar card as a PNG and save to album
  saveCard() {
    wx.showLoading({ title: this.data.lang === 'zh' ? '生成中...' : 'Generating...' });

    const query = this.createSelectorQuery();
    query.select('#exportCanvas').fields({ node: true, size: true }).exec(res => {
      if (!res || !res[0] || !res[0].node) {
        wx.hideLoading();
        wx.showToast({ title: 'Canvas error', icon: 'error' });
        return;
      }

      const canvas = res[0].node;
      const W = 600, H = 820;
      canvas.width  = W;
      canvas.height = H;
      const ctx = canvas.getContext('2d');

      const exportData = {
        overallScore: this.data.overallScore,
        dims:         this.data.dims,
        lang:         this.data.lang,
      };

      const doSave = () => {
        wx.canvasToTempFilePath({
          canvas,
          success: ({ tempFilePath }) => {
            wx.hideLoading();
            wx.saveImageToPhotosAlbum({
              filePath: tempFilePath,
              success:  () => wx.showToast({
                title: this.data.lang === 'zh' ? '已保存到相册' : 'Saved to album',
                icon: 'success',
              }),
              fail: err => {
                console.error('saveImageToPhotosAlbum', err);
                wx.showToast({
                  title: this.data.lang === 'zh' ? '请开启相册权限' : 'Allow album access',
                  icon: 'none',
                });
              },
            });
          },
          fail: err => {
            wx.hideLoading();
            console.error('canvasToTempFilePath', err);
            wx.showToast({ title: 'Export failed', icon: 'error' });
          },
        });
      };

      const avatarSrc = this.data.avatarImage;
      if (avatarSrc) {
        const img    = canvas.createImage();
        img.onload   = () => { drawExportCard(ctx, W, H, exportData, img); doSave(); };
        img.onerror  = () => { drawExportCard(ctx, W, H, exportData, null); doSave(); };
        img.src      = avatarSrc;
      } else {
        drawExportCard(ctx, W, H, exportData, null);
        doSave();
      }
    });
  },

  reanalyze() {
    getApp().globalData.analysisResult = null;
    wx.navigateBack();
  },
});
