// ============ 流动粒子 ============
const cvs=document.getElementById('particles'),ctx=cvs.getContext('2d');let parts=[];
function resize(){cvs.width=innerWidth;cvs.height=innerHeight;}addEventListener('resize',resize);resize();
function mk(){return{x:Math.random()*cvs.width,y:cvs.height+Math.random()*cvs.height,r:Math.random()*2.2+.6,s:Math.random()*.5+.15,a:Math.random()*.5+.2,h:Math.random()*60+200};}
for(let i=0;i<90;i++){const p=mk();p.y=Math.random()*cvs.height;parts.push(p);}
(function tick(){ctx.clearRect(0,0,cvs.width,cvs.height);for(const p of parts){p.y-=p.s;p.x+=Math.sin(p.y*.01)*.3;if(p.y<-10)Object.assign(p,mk());ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,7);ctx.fillStyle=`hsla(${p.h},90%,70%,${p.a})`;ctx.shadowBlur=8;ctx.shadowColor=`hsla(${p.h},90%,70%,${p.a})`;ctx.fill();}requestAnimationFrame(tick);})();

// ============ 铁环 ============
const orbit=document.getElementById('orbit');
['▣','◈','✦','◆','▦','✚','◉','❖','▤','✧'].forEach((ic,i,arr)=>{const a=(i/arr.length)*Math.PI*2,R=46,c=document.createElement('div');c.className='chip';c.textContent=ic;c.style.left=(50+Math.cos(a)*R)+'%';c.style.top=(50+Math.sin(a)*R)+'%';c.style.animation='spin 26s linear infinite reverse';orbit.appendChild(c);});

// ============ 用户标识(每个浏览器一个) ============
let CID=localStorage.getItem('layerize_cid');
if(!CID){CID=(crypto.randomUUID?crypto.randomUUID():'u'+Date.now()+Math.random().toString(16).slice(2));localStorage.setItem('layerize_cid',CID);}

// ============ 密钥 ============
const apiKeyEl=document.getElementById('apiKey'),keyState=document.getElementById('keyState');
function refreshKey(){const k=localStorage.getItem('layerize_key')||'';if(k){apiKeyEl.value=k;keyState.textContent='已保存 ✓';keyState.classList.add('ok');}else{keyState.textContent='未设置';keyState.classList.remove('ok');}}
document.getElementById('keySave').onclick=()=>{localStorage.setItem('layerize_key',apiKeyEl.value.trim());refreshKey();};
apiKeyEl.oninput=()=>{keyState.textContent='未保存';keyState.classList.remove('ok');};
refreshKey();

// ============ 图层卡片(选择/编辑/选模型) ============
const LAYERS=[
  {key:'人物主体',label:'人物主体',ico:'👤'},
  {key:'Logo',label:'Logo 标识',ico:'❖'},
  {key:'标题',label:'标题副标题',ico:'🅣'},
  {key:'辅助文字',label:'辅助文字',ico:'¶'},
  {key:'装饰元素',label:'装饰元素',ico:'✦'},
  {key:'背景',label:'背景',ico:'▦'},
];
const MODEL_SHORT={'gpt-image-2':'image2','gemini-3-pro-image':'Nano Banana','doubao-seedance-2-0-260128':'Seedance'};
let DEFAULTS={};                 // key -> 默认提示词
let selected=new Set(LAYERS.map(l=>l.key));
let overrides=JSON.parse(localStorage.getItem('layerize_ov')||'{}'); // key->{prompt,model}
function saveOv(){localStorage.setItem('layerize_ov',JSON.stringify(overrides));}

const grid=document.getElementById('layerSel');
function modelOf(key){return (overrides[key]&&overrides[key].model)||'gpt-image-2';}
function renderCards(){
  grid.innerHTML='';
  LAYERS.forEach(l=>{
    const on=selected.has(l.key);
    const card=document.createElement('div');
    card.className='ls-card'+(on?'':' off');
    card.innerHTML=`<span class="tick">${on?'✓':''}</span><span class="pen">✎</span>
      <div class="ls-ico">${l.ico}</div><div class="ls-name">${l.label}</div>
      <div class="ls-model">${MODEL_SHORT[modelOf(l.key)]}</div>`;
    let t=null;
    card.addEventListener('click',()=>{clearTimeout(t);t=setTimeout(()=>{
      if(selected.has(l.key))selected.delete(l.key);else selected.add(l.key);renderCards();
    },220);});
    card.addEventListener('dblclick',()=>{clearTimeout(t);openEditor(l);});
    grid.appendChild(card);
  });
}
fetch('/api/defaults').then(r=>r.json()).then(d=>{d.forEach(x=>DEFAULTS[x.key]=x.what);renderCards();}).catch(()=>renderCards());

// ============ 编辑弹层 ============
const modal=document.getElementById('editModal'),edTitle=document.getElementById('editTitle'),
  edModel=document.getElementById('editModel'),edPrompt=document.getElementById('editPrompt');
let editingKey=null;
function openEditor(l){
  editingKey=l.key;
  edTitle.textContent='编辑图层 · '+l.label;
  edModel.value=modelOf(l.key);
  edPrompt.value=(overrides[l.key]&&overrides[l.key].prompt)||DEFAULTS[l.key]||'';
  modal.classList.remove('hidden');
}
document.getElementById('editCancel').onclick=()=>modal.classList.add('hidden');
document.getElementById('editReset').onclick=()=>{edPrompt.value=DEFAULTS[editingKey]||'';edModel.value='gpt-image-2';};
document.getElementById('editSave').onclick=()=>{
  const p=edPrompt.value.trim(),m=edModel.value;
  overrides[editingKey]={prompt:(p&&p!==DEFAULTS[editingKey])?p:'',model:m};
  if(!overrides[editingKey].prompt&&m==='gpt-image-2')delete overrides[editingKey];
  saveOv();renderCards();modal.classList.add('hidden');
};
modal.addEventListener('click',e=>{if(e.target===modal)modal.classList.add('hidden');});

// ============ 分层流程 ============
const dz=document.getElementById('dropzone'),fileInput=document.getElementById('fileInput'),
  progEl=document.getElementById('progress'),resEl=document.getElementById('result'),
  ringFg=document.getElementById('ringFg'),ringPct=document.getElementById('ringPct'),
  progLabel=document.getElementById('progLabel'),btnStop=document.getElementById('btnStop');
const RING=327;let curJob=null,poller=null;
const show=e=>e.classList.remove('hidden'),hide=e=>e.classList.add('hidden');
dz.onclick=()=>fileInput.click();
dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('drag');});
dz.addEventListener('dragleave',()=>dz.classList.remove('drag'));
dz.addEventListener('drop',e=>{e.preventDefault();dz.classList.remove('drag');if(e.dataTransfer.files[0])startJob(e.dataTransfer.files[0]);});
fileInput.onchange=e=>{if(e.target.files[0])startJob(e.target.files[0]);};

async function startJob(file){
  if(!selected.size){alert('请至少选择一个图层');return;}
  const key=(localStorage.getItem('layerize_key')||apiKeyEl.value||'').trim();
  hide(dz);hide(resEl);show(progEl);setProgress(0,'上传中…');
  const fd=new FormData();fd.append('image',file);
  fd.append('cid',CID);
  if(key)fd.append('api_key',key);
  fd.append('layers',[...selected].join(','));
  const prompts={},models={};
  [...selected].forEach(k=>{const o=overrides[k];if(o){if(o.prompt)prompts[k]=o.prompt;if(o.model)models[k]=o.model;}});
  fd.append('prompts',JSON.stringify(prompts));
  fd.append('models',JSON.stringify(models));
  const r=await fetch('/api/start',{method:'POST',body:fd});const j=await r.json();
  if(j.error){progLabel.textContent='错误:'+j.error;return;}
  curJob=j.job_id;poller=setInterval(poll,900);
}
function setProgress(p,l){ringFg.style.strokeDashoffset=RING*(1-p/100);ringPct.textContent=p+'%';if(l!==undefined)progLabel.textContent=l;}
async function poll(){
  if(!curJob)return;const s=await(await fetch('/api/progress/'+curJob)).json();
  setProgress(s.percent||0,s.label||'');
  if(s.status==='done'){clearInterval(poller);showResult(curJob,s.result);loadHistory();}
  else if(s.status==='error'){clearInterval(poller);progLabel.textContent='出错:'+(s.error||'');}
  else if(s.status==='cancelled'){clearInterval(poller);resetUpload('已停止分层');}
}
btnStop.onclick=async()=>{if(!curJob)return;btnStop.textContent='停止中…';await fetch('/api/stop/'+curJob,{method:'POST'});};
function resetUpload(msg){hide(progEl);hide(resEl);show(dz);btnStop.textContent='停止分层';if(msg)dz.querySelector('.dz-sub').textContent=msg+',可重新上传';}
document.getElementById('againBtn').onclick=()=>resetUpload();
const fileUrl=(j,n)=>'/api/file/'+j+'/'+encodeURIComponent(n);
const resultPreview=document.getElementById('resultPreview'),resultCap=document.getElementById('resultCap');

function showResult(job,res){
  hide(progEl);show(resEl);
  const items=[{n:'_预览.png',t:'合成预览'}].concat((res?.layers||[]).map(n=>({n,t:n.replace('.png','')})));
  resultPreview.src=fileUrl(job,'_预览.png')+'?t='+Date.now();resultCap.textContent='合成预览';
  document.getElementById('dlPsd').href=fileUrl(job,'分层.psd');
  const wrap=document.getElementById('layerThumbs');wrap.innerHTML='';
  items.forEach((it,idx)=>{
    const d=document.createElement('div');d.className='lt'+(idx===0?' active':'');
    d.innerHTML=`<img src="${fileUrl(job,it.n)}"><span>${it.t}</span>`;
    d.onclick=()=>{resultPreview.src=fileUrl(job,it.n)+'?t='+Date.now();resultCap.textContent=it.t;
      [...wrap.children].forEach(c=>c.classList.remove('active'));d.classList.add('active');};
    wrap.appendChild(d);
  });
}

// ============ 历史(按用户隔离 / 管理员看全部) ============
const adminTok=document.getElementById('adminTok'),histTitle=document.getElementById('histTitle');
adminTok.value=localStorage.getItem('layerize_admin')||'';
adminTok.oninput=()=>{localStorage.setItem('layerize_admin',adminTok.value.trim());loadHistory();};
async function loadHistory(){
  const admin=encodeURIComponent(adminTok.value.trim());
  const res=await(await fetch(`/api/history?cid=${encodeURIComponent(CID)}&admin=${admin}`)).json();
  const items=res.items||[];
  histTitle.textContent=res.admin?'全部历史(管理员)':'我的历史记录';
  const list=document.getElementById('histList');list.innerHTML='';
  if(!items.length){list.innerHTML='<div style="color:var(--dim);font-size:12px;padding:10px">暂无记录</div>';}
  items.forEach(it=>{
    const d=document.createElement('div');d.className='hist-item';
    const own=res.admin?`<span class="own">${(it.cid||'').slice(0,6)||'?'}</span>`:'';
    d.innerHTML=`
      <img class="hthumb" src="${fileUrl(it.id,'_预览.png')}" onerror="this.style.visibility='hidden'">
      <div class="hist-meta"><div class="nm">${it.name||'未命名'} ${own}</div>
        <div class="tm">${it.created||''} · diff ${it.diff??'-'}</div></div>
      <div class="hist-act">
        <a class="hbtn" href="${fileUrl(it.id,'分层.psd')}" download title="下载 PSD" onclick="event.stopPropagation()">⬇</a>
        <button class="hbtn del" title="删除" data-id="${it.id}">✕</button>
      </div>`;
    d.onclick=()=>{curJob=it.id;showResult(it.id,{layers:['人物主体.png','Logo.png','标题.png','辅助文字.png','装饰元素.png','背景.png']});};
    d.querySelector('.del').onclick=async(e)=>{
      e.stopPropagation();
      if(!confirm('删除这条历史记录及其文件?')) return;
      const a=encodeURIComponent(adminTok.value.trim());
      await fetch(`/api/history/delete/${it.id}?cid=${encodeURIComponent(CID)}&admin=${a}`,{method:'POST'});
      loadHistory();
    };
    list.appendChild(d);
  });
}
loadHistory();
