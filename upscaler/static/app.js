// 前端逻辑:上传 / 放大 / 进度 / 停止 / 下载 / 历史
const $ = (s) => document.querySelector(s);

// 每浏览器一个 cid,用于历史隔离
let CID = localStorage.getItem('upscaler_cid');
if (!CID) { CID = 'c' + Math.random().toString(36).slice(2, 10); localStorage.setItem('upscaler_cid', CID); }

// ---- 访问口令 ----
const PW = () => localStorage.getItem('upscaler_pw') || '';
function authFetch(url, opts = {}) {
  opts.headers = Object.assign({}, opts.headers, { 'X-Access': PW() });
  return fetch(url, opts).then(r => {
    if (r.status === 401) { showGate(); throw new Error('unauthorized'); }
    return r;
  });
}
function withKey(url) {  // 给 <img>/<a> 用,口令走 ?k=
  const k = encodeURIComponent(PW());
  return url + (url.includes('?') ? '&' : '?') + 'k=' + k;
}
function showGate() { $('#gate').classList.remove('hidden'); }
function hideGate() { $('#gate').classList.add('hidden'); }
async function doLogin() {
  const pw = $('#gatePw').value.trim();
  const fd = new FormData(); fd.append('password', pw);
  const r = await fetch('/api/login', { method: 'POST', body: fd });
  let ok = false; try { ok = (await r.json()).ok; } catch (e) { }
  if (r.ok && ok) {
    localStorage.setItem('upscaler_pw', pw);
    $('#gateErr').classList.add('hidden'); hideGate(); loadHistory();
  } else { $('#gateErr').classList.remove('hidden'); }
}

let curFile = null, curJob = null, poll = null, size = '4K';

const drop = $('#drop'), fileInput = $('#file'), preview = $('#preview'), go = $('#go');

// ---- 上传选择 ----
drop.addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', () => fileInput.files[0] && setFile(fileInput.files[0]));
['dragover', 'dragenter'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => {
  const f = e.dataTransfer.files[0];
  if (f && f.type.startsWith('image/')) setFile(f);
});

function setFile(f) {
  curFile = f;
  preview.src = URL.createObjectURL(f);
  drop.classList.add('has');
  go.disabled = false;
}

// ---- 尺寸档位 ----
$('#sizeSeg').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  [...e.currentTarget.children].forEach(x => x.classList.remove('on'));
  b.classList.add('on'); size = b.dataset.size;
});

// ---- 开始 ----
go.addEventListener('click', async () => {
  if (!curFile) return;
  go.disabled = true;
  $('#resultBox').classList.add('hidden');
  $('#prog').classList.remove('hidden');
  setBar(4, '上传中…');

  const fd = new FormData();
  fd.append('image', curFile);
  fd.append('size', size);
  fd.append('cid', CID);
  const key = $('#apikey').value.trim();
  if (key) fd.append('api_key', key);

  try {
    const r = await authFetch('/api/start', { method: 'POST', body: fd });
    const j = await r.json();
    if (j.error) throw new Error(j.error);
    curJob = j.job_id;
    poll = setInterval(checkProgress, 800);
  } catch (e) {
    setBar(0, '出错: ' + e.message); go.disabled = false;
  }
});

// ---- 停止 ----
$('#stop').addEventListener('click', async () => {
  if (!curJob) return;
  $('#stop').textContent = '停止中…';
  await authFetch('/api/stop/' + curJob, { method: 'POST' });
});

async function checkProgress() {
  if (!curJob) return;
  const r = await authFetch('/api/progress/' + curJob);
  const s = await r.json();
  setBar(s.percent || 0, s.label || '');
  if (s.status === 'done') {
    finishPoll();
    showResult(curJob, s);
    loadHistory();
  } else if (s.status === 'cancelled') {
    finishPoll(); setBar(0, '已停止'); go.disabled = false;
  } else if (s.status === 'error') {
    finishPoll(); setBar(0, '出错: ' + (s.error || '')); go.disabled = false;
  }
}

function finishPoll() {
  clearInterval(poll); poll = null;
  $('#stop').textContent = '停止生成';
}

function setBar(pct, label) {
  $('#barfill').style.width = Math.max(0, Math.min(100, pct)) + '%';
  $('#plabel').textContent = label;
}

function sizeCmp() {
  const wrap = $('#cmpWrap');
  const w = wrap.clientWidth, h = wrap.clientHeight;
  const o = $('#resultOrig');
  o.style.width = w + 'px';      // 原图拉到与 4K 显示同尺寸,精确叠加
  o.style.height = h + 'px';
}

function setCmpPos(pct) {
  pct = Math.max(0, Math.min(100, pct));
  $('#cmpTop').style.width = pct + '%';
  $('#cmpDivider').style.left = pct + '%';
}

function showResult(jobId, s) {
  $('#prog').classList.add('hidden');
  const bust = '?t=' + Date.now();
  const outUrl = '/api/file/' + jobId + '/out.png';
  const origUrl = '/api/file/' + jobId + '/orig.png';
  const res = $('#result'), orig = $('#resultOrig');
  res.onload = () => { sizeCmp(); setCmpPos(50); };
  res.src = withKey(outUrl + bust);
  orig.src = withKey(origUrl + bust);
  $('#openfull').href = withKey(outUrl);
  const dl = $('#download');
  dl.href = withKey(outUrl);
  dl.setAttribute('download', (s.name || 'image').replace(/\.[^.]+$/, '') + '_' + (s.size || '4K') + '.png');
  $('#rmeta').textContent = `${s.in_w}×${s.in_h}  →  ${s.out_w}×${s.out_h}  (${s.size})`;
  $('#resultBox').classList.remove('hidden');
  go.disabled = false;
}

// 悬停即跟随:鼠标移到哪,分割线到哪(触摸时点按/滑动跟随)
(function () {
  const wrap = $('#cmpWrap');
  const upd = (clientX) => {
    const r = wrap.getBoundingClientRect();
    setCmpPos(((clientX - r.left) / r.width) * 100);
  };
  wrap.addEventListener('pointermove', e => upd(e.clientX));
  wrap.addEventListener('pointerdown', e => upd(e.clientX));
})();
window.addEventListener('resize', () => {
  if (!$('#resultBox').classList.contains('hidden')) sizeCmp();
});

// ---- 历史 ----
async function loadHistory() {
  let j;
  try {
    const r = await authFetch('/api/history?cid=' + CID);
    j = await r.json();
  } catch (e) { return; }   // 401 已弹登录框
  const grid = $('#history'); grid.innerHTML = '';
  const items = j.items || [];
  $('#emptyHist').classList.toggle('hidden', items.length > 0);
  for (const it of items) {
    const card = document.createElement('div');
    card.className = 'card';
    const thumb = withKey('/api/file/' + it.id + '/thumb.png');
    card.innerHTML = `
      <img src="${thumb}" title="点击查看大图">
      <div class="meta"><b>${it.size || '4K'}</b> · ${it.out_w}×${it.out_h}<br>${it.created}</div>
      <button class="del" title="删除">✕</button>`;
    card.querySelector('img').addEventListener('click', () => {
      showResult(it.id, it);   // 在当前页面用对比器查看
      $('#resultBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    card.querySelector('.del').addEventListener('click', async () => {
      const fd = new FormData(); fd.append('cid', CID);
      await authFetch('/api/history/delete/' + it.id, { method: 'POST', body: fd });
      loadHistory();
    });
    grid.appendChild(card);
  }
}

$('#refresh').addEventListener('click', loadHistory);
$('#gateGo').addEventListener('click', doLogin);
$('#gatePw').addEventListener('keydown', e => { if (e.key === 'Enter') doLogin(); });

// 启动:无口令先弹登录,有则直接加载(失效会再弹)
if (!PW()) { showGate(); } else { loadHistory(); }
