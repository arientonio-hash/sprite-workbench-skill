// 精灵表一键工作台 - 前端交互逻辑 (static/app.js)

let APP = {
  state: { projectName: "", tasks: [] },
  env: null,
  activeTaskId: null,
  step: 1,
  filter: "all",
  // Crop state
  sampleImgObj: null,
  cropBox: null, // {x,y,w,h} normalized 0..1
  draggingCrop: false,
  cropStart: null,
  // Dreamina pending credit confirm
  pendingCredit: null,
  jobPoller: null,
  // Step 3 sprite preview state
  previewBg: "dark",
  previewPlaying: true,
  previewFrameIdx: 0,
  previewSheetImg: null,
  previewMeta: null,
  selectedFrames: [],
  // Step 4 gallery state
  galleryBg: "dark",
  galleryPlaying: true,
  galleryCanvases: [],
  // Requirement doc selective picker state
  pickerSelectedIndices: new Set(),
};

// ---------------- Utilities ----------------
function escapeHtml(str) {
  return String(str == null ? "" : str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function toast(msg, ms = 2600) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), ms);
}

async function apiJson(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `请求失败 (${res.status})`);
  }
  return data;
}

function getActiveTask() {
  return APP.state.tasks.find((t) => t.id === APP.activeTaskId) || null;
}

function statusLabel(st) {
  return (
    {
      draft: "待传样图",
      green_ready: "绿幕就绪",
      video_ready: "待确认视频",
      video_confirmed: "待抽精灵表",
      done: "已出精灵表 ✓",
    }[st] || st
  );
}

function fileUrl(taskId, relPath, bust = true) {
  if (!relPath) return "";
  const q = bust ? `?t=${Date.now()}` : "";
  return `/files/${encodeURIComponent(taskId)}/${relPath.split("/").map(encodeURIComponent).join("/")}${q}`;
}

function openModal(id) {
  document.getElementById(id).classList.add("open");
}
function closeModal(id) {
  document.getElementById(id).classList.remove("open");
}

// ---------------- Init & Environment ----------------
async function init() {
  bindEvents();
  await Promise.all([loadStateFromServer(), refreshEnv(false)]);
  startAnimationLoops();
}

function bindEvents() {
  // Project name save on blur / Enter
  const pInput = document.getElementById("projNameInput");
  pInput.addEventListener("change", async () => {
    try {
      const r = await apiJson("/api/project", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ projectName: pInput.value }),
      });
      APP.state = r.state;
      toast("项目名称已保存");
    } catch (e) {
      toast(e.message);
    }
  });

  // Requirement document import
  document.getElementById("docFileInput").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    await importRequirementDoc(file);
  });

  // Sample images multi-upload & drag-drop (works on both empty dropzone AND cropWrap!)
  const sInput = document.getElementById("sampleFileInput");
  sInput.addEventListener("change", async (e) => {
    const files = Array.from(e.target.files || []);
    e.target.value = "";
    if (files.length) await uploadSampleFiles(files);
  });
  setupDropzone("sampleDropzone", (files) => uploadSampleFiles(files), true);
  setupDropzone("cropWrap", (files) => uploadSampleFiles(files), true);

  // Video upload & drag-drop
  const vInput = document.getElementById("videoFileInput");
  vInput.addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) await uploadVideoFile(file);
  });
  setupDropzone("videoDropzone", (f) => uploadVideoFile(f), false);

  // External sprite sheet import (FrameRonin return)
  document.getElementById("extSheetFileInput").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) await uploadExternalSheet(file);
  });

  // Interactive crop canvas mouse events
  const c = document.getElementById("cropCanvas");
  c.addEventListener("mousedown", onCropMouseDown);
  window.addEventListener("mousemove", onCropMouseMove);
  window.addEventListener("mouseup", onCropMouseUp);
}

function setupDropzone(elId, onFiles, multi = false) {
  const dz = document.getElementById(elId);
  if (!dz) return;
  ["dragenter", "dragover"].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    })
  );
  ["dragleave", "drop"].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
    })
  );
  dz.addEventListener("drop", (e) => {
    const list = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
    if (!list.length) return;
    if (multi) onFiles(list);
    else onFiles(list[0]);
  });
}

async function loadStateFromServer() {
  const r = await apiJson("/api/state");
  APP.state = r.state;
  document.getElementById("projNameInput").value = APP.state.projectName || "";
  if (!APP.activeTaskId && APP.state.tasks.length > 0) {
    APP.activeTaskId = APP.state.tasks[0].id;
  } else if (APP.activeTaskId && !APP.state.tasks.some((t) => t.id === APP.activeTaskId)) {
    APP.activeTaskId = APP.state.tasks[0] ? APP.state.tasks[0].id : null;
  }
  renderAll();
}

async function refreshEnv(showToast = false) {
  try {
    const r = await apiJson("/api/env");
    APP.env = r.env;
    const dm = r.env.dreamina;
    const dmEl = document.getElementById("envDreamina");
    if (dm.installed && dm.loggedIn) {
      const cr = dm.credits != null ? ` · ${dm.credits}积分` : "";
      dmEl.innerHTML = `<span class="dot ok"></span><span>即梦就绪：${dm.accountName}${cr}</span>`;
      const modelSel = document.getElementById("videoModel");
      if (dm.defaultModel && modelSel.querySelector(`option[value="${dm.defaultModel}"]`)) {
        modelSel.value = dm.defaultModel;
      }
    } else if (dm.installed) {
      dmEl.innerHTML = `<span class="dot warn"></span><span>即梦未登录（可用手动MP4）</span>`;
    } else {
      dmEl.innerHTML = `<span class="dot off"></span><span>通用手动MP4模式</span>`;
    }

    const fr = r.env.frameRonin;
    const frEl = document.getElementById("envFrameRonin");
    if (fr.localOnline) {
      frEl.innerHTML = `<span class="dot ok"></span><span>FrameRonin 本地在线</span>`;
    } else if (fr.localDirExists && fr.nodeModulesInstalled && fr.hasNpm) {
      frEl.innerHTML = `<span class="dot warn"></span><span>FrameRonin 本地可启动</span>`;
    } else {
      frEl.innerHTML = `<span class="dot off"></span><span>FrameRonin 未装本地</span>`;
    }
    if (showToast) toast("环境状态已刷新");
  } catch (e) {
    if (showToast) toast("环境检测失败：" + e.message);
  }
}

// ---------------- Task CRUD & Doc Selective Import ----------------
async function importRequirementDoc(file) {
  try {
    toast(`正在解析需求文档：${file.name}...`);
    const buf = await file.arrayBuffer();
    const r = await apiJson("/api/parse-doc", {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name) },
      body: buf,
    });
    APP.state = r.state;
    APP.pickerSelectedIndices = new Set();
    renderDocCatalogButtons();
    openDocPickerModal();
    toast(`已解析出 ${r.catalog.items.length} 条素材，请先勾选本次要跑哪几个！`, 3200);
  } catch (e) {
    toast("解析失败：" + e.message, 4000);
  }
}

function renderDocCatalogButtons() {
  const cat = APP.state.docCatalog;
  const has = Boolean(cat && Array.isArray(cat.items) && cat.items.length > 0);
  const topBtn = document.getElementById("btnReopenDoc");
  const empBtn = document.getElementById("btnEmptyReopenDoc");
  if (topBtn) topBtn.classList.toggle("hidden", !has);
  if (empBtn) empBtn.classList.toggle("hidden", !has);
  if (has) {
    document.getElementById("docCatCnt").textContent = cat.items.length;
  }
}

function openDocPickerModal() {
  const cat = APP.state.docCatalog;
  if (!cat || !cat.items || !cat.items.length) {
    return document.getElementById("docFileInput").click();
  }
  APP.pickerSelectedIndices = new Set();
  document.getElementById("pickerSearch").value = "";
  document.getElementById("pickerDocInfo").innerHTML =
    `当前文档：<b>${cat.filename}</b> · 共识别出 <b>${cat.items.length}</b> 条可用素材（载入于 ${cat.loadedAt}）。默认不勾选，只挑你现在想做的几项加入工作区即可。`;
  renderDocPickerTable();
  openModal("modalDocPicker");
}

function _isItemAlreadyInWorkspace(item) {
  return APP.state.tasks.some((t) => t.code === item.code || t.name === item.name);
}

function _getVisiblePickerRows() {
  const cat = APP.state.docCatalog;
  if (!cat || !cat.items) return [];
  const kw = (document.getElementById("pickerSearch").value || "").trim().toLowerCase();
  const hideExists = document.getElementById("pickerHideExists").checked;
  const out = [];
  cat.items.forEach((it, idx) => {
    const exists = _isItemAlreadyInWorkspace(it);
    if (hideExists && exists) return;
    if (kw) {
      const hay = `${it.name} ${it.code} ${it.action} ${it.notes || ""}`.toLowerCase();
      if (!hay.includes(kw)) return;
    }
    out.push({ idx, item: it, exists });
  });
  return out;
}

function renderDocPickerTable() {
  const tbody = document.getElementById("pickerTbody");
  const rows = _getVisiblePickerRows();
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; padding:26px; color:var(--muted);">没有符合筛选条件的条目</td></tr>`;
  } else {
    tbody.innerHTML = rows
      .map(({ idx, item, exists }) => {
        const checked = APP.pickerSelectedIndices.has(idx);
        return `
          <tr class="${checked ? "checked" : ""} ${exists ? "exists" : ""}" onclick="togglePickerRow(${idx})">
            <td style="text-align:center;">
              <input type="checkbox" ${checked ? "checked" : ""} onclick="event.stopPropagation(); togglePickerRow(${idx})" />
            </td>
            <td><b>${item.name}</b>${exists ? `<span class="badge-exists">已在工作区</span>` : ""}</td>
            <td style="font-family:Consolas,monospace; font-size:11.5px; color:var(--muted);">${item.code || "-"}</td>
            <td>${item.action || "原地循环移动"}</td>
            <td style="text-align:center; font-family:Consolas,monospace; font-size:11.5px;">${item.frames}帧 · ${item.cellSize}px · ${item.fps || 10}fps</td>
            <td style="color:var(--muted); font-size:11.5px;">${item.notes || ""}</td>
          </tr>
        `;
      })
      .join("");
  }
  const cnt = APP.pickerSelectedIndices.size;
  document.getElementById("pickerSelSummary").textContent =
    cnt > 0 ? `已勾选 ${cnt} 项素材，点击右侧确认后立即加入工作区` : "已勾选 0 项（点任意行勾选，只导入你想先做的）";
  const btn = document.getElementById("btnConfirmPicker");
  btn.disabled = cnt === 0;
  btn.textContent = `✓ 确认加入工作区 (${cnt})`;
}

function togglePickerRow(idx) {
  if (APP.pickerSelectedIndices.has(idx)) {
    APP.pickerSelectedIndices.delete(idx);
  } else {
    APP.pickerSelectedIndices.add(idx);
  }
  renderDocPickerTable();
}

function pickerSelectVisible(selectAll) {
  const rows = _getVisiblePickerRows();
  if (!selectAll) {
    rows.forEach((r) => APP.pickerSelectedIndices.delete(r.idx));
  } else {
    rows.forEach((r) => {
      if (!r.exists) APP.pickerSelectedIndices.add(r.idx);
    });
  }
  renderDocPickerTable();
}

async function confirmAddSelectedFromDoc() {
  const cat = APP.state.docCatalog;
  if (!cat || APP.pickerSelectedIndices.size === 0) return;
  const indices = Array.from(APP.pickerSelectedIndices).sort((a, b) => a - b);
  const chosen = indices.map((i) => cat.items[i]).filter(Boolean);
  try {
    const r = await apiJson("/api/tasks/add-selected", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: chosen }),
    });
    APP.state = r.state;
    APP.activeTaskId = r.firstTaskId;
    APP.step = 1;
    closeModal("modalDocPicker");
    renderAll();
    toast(`已按你的勾选加入 ${r.addedCount} 项任务，随时可点顶部「从文档选做」继续挑下一批！`, 3500);
  } catch (e) {
    toast("加入失败：" + e.message, 4000);
  }
}

function openNewTaskModal() {
  document.getElementById("ntName").value = "";
  document.getElementById("ntCode").value = "";
  document.getElementById("ntAction").value = "原地循环奔跑";
  document.getElementById("ntNotes").value = "";
  openModal("modalNewTask");
  setTimeout(() => document.getElementById("ntName").focus(), 60);
}

async function submitNewTask() {
  const name = document.getElementById("ntName").value.trim();
  if (!name) return toast("请填写素材名称");
  try {
    const r = await apiJson("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        code: document.getElementById("ntCode").value.trim(),
        category: document.getElementById("ntCat").value.trim(),
        action: document.getElementById("ntAction").value.trim(),
        targetFrames: parseInt(document.getElementById("ntFrames").value, 10),
        cellSize: parseInt(document.getElementById("ntCell").value, 10),
        fps: parseInt(document.getElementById("ntFps").value, 10) || 10,
        direction: document.getElementById("ntDir").value.trim(),
        notes: document.getElementById("ntNotes").value.trim(),
      }),
    });
    APP.state = r.state;
    APP.activeTaskId = r.task.id;
    APP.step = 1;
    closeModal("modalNewTask");
    renderAll();
    toast(`已创建任务「${r.task.name}」`);
  } catch (e) {
    toast(e.message);
  }
}

async function deleteTask(id, ev) {
  ev.stopPropagation();
  const t = APP.state.tasks.find((x) => x.id === id);
  if (!confirm(`确定删除素材任务「${t ? t.name : id}」及其本地文件吗？`)) return;
  try {
    const r = await apiJson(`/api/tasks/${id}/delete`, { method: "POST" });
    APP.state = r.state;
    if (APP.activeTaskId === id) {
      APP.activeTaskId = APP.state.tasks[0] ? APP.state.tasks[0].id : null;
    }
    renderAll();
    toast("已删除任务");
  } catch (e) {
    toast(e.message);
  }
}

async function clearAllTasks() {
  if (!APP.state.tasks.length) return;
  if (!confirm("确定清空当前工作区的全部任务吗？（导出的 ZIP 文件不受影响）")) return;
  try {
    const r = await apiJson("/api/tasks/clear", { method: "POST" });
    APP.state = r.state;
    APP.activeTaskId = null;
    renderAll();
    toast("已清空工作区");
  } catch (e) {
    toast(e.message);
  }
}

function setFilter(f) {
  APP.filter = f;
  document.querySelectorAll(".filter-tab").forEach((b) => b.classList.toggle("active", b.dataset.filter === f));
  renderSidebar();
}

function selectTask(id) {
  APP.activeTaskId = id;
  const t = getActiveTask();
  if (t && APP.step === 4) {
    APP.step = t.deliverables ? 3 : t.videoConfirmed ? 3 : t.videoFile ? 2 : 1;
  }
  renderAll();
}

function goStep(step) {
  APP.step = step;
  renderAll();
  if (step === 3) {
    const t = getActiveTask();
    if (t && t.videoFile && APP.selectedFrames.length > 0) {
      refreshSpritePreview();
    }
  }
}

// ---------------- Rendering ----------------
function renderAll() {
  renderDocCatalogButtons();
  renderSidebar();
  renderStepper();

  const tasks = APP.state.tasks;
  const t = getActiveTask();

  const emptyEl = document.getElementById("emptyState");
  const p1 = document.getElementById("panelStep1");
  const p2 = document.getElementById("panelStep2");
  const p3 = document.getElementById("panelStep3");
  const p4 = document.getElementById("panelStep4");

  [emptyEl, p1, p2, p3, p4].forEach((el) => el.classList.add("hidden"));

  if (APP.step === 4) {
    p4.classList.remove("hidden");
    renderGallery();
    return;
  }
  if (!t || tasks.length === 0) {
    emptyEl.classList.remove("hidden");
    return;
  }

  if (APP.step === 1) {
    p1.classList.remove("hidden");
    renderStep1(t);
  } else if (APP.step === 2) {
    p2.classList.remove("hidden");
    renderStep2(t);
  } else if (APP.step === 3) {
    p3.classList.remove("hidden");
    renderStep3(t);
  }
}

function renderSidebar() {
  const list = document.getElementById("taskList");
  const tasks = APP.state.tasks;
  const doneCnt = tasks.filter((t) => t.deliverables).length;
  document.getElementById("taskCountLbl").textContent = tasks.length;
  document.getElementById("doneStats").textContent = `已完成 ${doneCnt} / ${tasks.length}`;
  document.getElementById("galleryCount").textContent = doneCnt;

  const filtered = tasks.filter((t) => {
    if (APP.filter === "done") return Boolean(t.deliverables);
    if (APP.filter === "todo") return !t.deliverables;
    return true;
  });

  if (!filtered.length) {
    list.innerHTML = `<div style="text-align:center; padding:24px 10px; color:var(--muted); font-size:12px;">暂无任务，点击上方「导入需求文档」或「+ 新建任务」开始</div>`;
    return;
  }

  list.innerHTML = filtered
    .map((t) => {
      let thumbHtml = "🎨";
      let thumbCls = "task-thumb";
      if (t.deliverables && t.deliverables.gifFile) {
        thumbHtml = `<img src="${fileUrl(t.id, t.deliverables.gifFile, false)}" alt="" />`;
        thumbCls += " dark-bg";
      } else if (t.greenImage) {
        thumbHtml = `<img src="${fileUrl(t.id, t.greenImage, false)}" alt="" />`;
      } else if (t.sampleImage) {
        thumbHtml = `<img src="${fileUrl(t.id, t.sampleImage, false)}" alt="" />`;
      }
      return `
        <div class="task-card ${t.id === APP.activeTaskId ? "active" : ""}" onclick="selectTask('${t.id}')">
          <div class="${thumbCls}">${thumbHtml}</div>
          <div class="task-info">
            <div class="task-name" title="${t.name}">${t.name}</div>
            <div class="task-sub">${t.code} · ${t.targetFrames}帧 · ${t.cellSize}px</div>
            <span class="status-chip st-${t.status}">${statusLabel(t.status)}</span>
          </div>
          <button class="task-del" title="删除任务" onclick="deleteTask('${t.id}', event)">×</button>
        </div>
      `;
    })
    .join("");
}

function renderStepper() {
  const t = getActiveTask();
  for (let i = 1; i <= 4; i++) {
    const b = document.getElementById(`tabStep${i}`);
    b.classList.toggle("active", APP.step === i);
    let done = false;
    if (t) {
      if (i === 1 && t.greenImage) done = true;
      if (i === 2 && t.videoConfirmed) done = true;
      if (i === 3 && t.deliverables) done = true;
    }
    if (i === 4 && APP.state.tasks.some((x) => x.deliverables)) done = true;
    b.classList.toggle("done", done && APP.step !== i);
  }
}

// ---------------- STEP 1: Multi-Sample & Crop & Green Screen ----------------
function getTaskSamples(t) {
  if (!t) return [];
  if (Array.isArray(t.samples) && t.samples.length) return t.samples;
  if (t.sampleImage) {
    return [{
      id: "s_legacy",
      file: t.sampleImage,
      origName: t.sampleImage,
      size: t.sampleSize || [0, 0],
      cropBox: t.cropBox || null,
      greenFile: t.greenImage || null,
      greenMode: t.greenMode || "auto_cutout",
      useForVideo: true,
    }];
  }
  return [];
}

function getActiveSample(t) {
  const arr = getTaskSamples(t);
  if (!arr.length) return null;
  return arr.find((s) => s.id === t.activeSampleId) || arr[0];
}

function renderStep1(t) {
  document.getElementById("fName").value = t.name || "";
  document.getElementById("fCode").value = t.code || "";
  document.getElementById("fAction").value = t.action || "";
  document.getElementById("fFrames").value = String(t.targetFrames || 4);
  document.getElementById("fCellSize").value = String(t.cellSize || 160);
  document.getElementById("fFps").value = String(t.fps || 10);

  const samples = getTaskSamples(t);
  const act = getActiveSample(t);
  document.getElementById("sampleCountLbl").textContent = samples.length;
  document.getElementById("greenMode").value = (act && act.greenMode) || t.greenMode || "auto_cutout";

  const tray = document.getElementById("sampleTray");
  const dz = document.getElementById("sampleDropzone");
  const wrap = document.getElementById("cropWrap");
  const hint = document.getElementById("cropHint");
  const btnAll = document.getElementById("btnPrepAllGreen");

  if (samples.length > 0 && act) {
    tray.classList.remove("hidden");
    tray.innerHTML =
      samples
        .map((s, idx) => {
          const isAct = s.id === act.id;
          return `
            <div class="sample-chip ${isAct ? "active" : ""}" onclick="sampleAction('${s.id}', 'select')" title="${s.origName || "样图"}">
              <button class="sample-chip-del" title="删除此样图" onclick="event.stopPropagation(); sampleAction('${s.id}', 'delete')">×</button>
              <img src="${fileUrl(t.id, s.file, false)}" alt="" />
              <div class="sample-chip-bar">
                <span>图 ${idx + 1}</span>
                <span class="${s.greenFile ? "g-ok" : ""}">${s.greenFile ? "绿幕✓" : "原图"}</span>
              </div>
            </div>
          `;
        })
        .join("") +
      `<button class="sample-add-btn" onclick="document.getElementById('sampleFileInput').click()" title="继续上传更多样图"><span style="font-size:18px;">+</span><span>继续加图</span></button>`;

    dz.classList.add("hidden");
    wrap.classList.remove("hidden");
    hint.classList.remove("hidden");
    btnAll.classList.toggle("hidden", samples.length < 2);
    APP.cropBox = act.cropBox ? { ...act.cropBox } : null;

    const img = new Image();
    img.onload = () => {
      APP.sampleImgObj = img;
      drawCropCanvas();
    };
    img.src = fileUrl(t.id, act.file, true);
  } else {
    tray.classList.add("hidden");
    tray.innerHTML = "";
    dz.classList.remove("hidden");
    wrap.classList.add("hidden");
    hint.classList.add("hidden");
    btnAll.classList.add("hidden");
    APP.sampleImgObj = null;
    APP.cropBox = null;
  }

  const gImg = document.getElementById("greenPreviewImg");
  const gPh = document.getElementById("greenPlaceholder");
  const gDl = document.getElementById("btnDownloadGreen");
  const gFile = (act && act.greenFile) || t.greenImage;
  if (gFile) {
    gImg.src = fileUrl(t.id, gFile, true);
    gImg.classList.remove("hidden");
    gPh.classList.add("hidden");
    gDl.classList.remove("hidden");
  } else {
    gImg.classList.add("hidden");
    gPh.classList.remove("hidden");
    gDl.classList.add("hidden");
  }
}

async function sampleAction(sampleId, op, extra = {}) {
  const t = getActiveTask();
  if (!t) return;
  try {
    const r = await apiJson(`/api/tasks/${t.id}/sample-action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sampleId, op, ...extra }),
    });
    APP.state = r.state;
    renderAll();
  } catch (e) {
    toast(e.message);
  }
}

function drawCropCanvas() {
  const img = APP.sampleImgObj;
  const canvas = document.getElementById("cropCanvas");
  if (!img || !canvas) return;
  const maxW = 540;
  const maxH = 390;
  const scale = Math.min(maxW / img.width, maxH / img.height, 1.0);
  canvas.width = Math.max(1, Math.round(img.width * scale));
  canvas.height = Math.max(1, Math.round(img.height * scale));
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

  const b = APP.cropBox;
  const lbl = document.getElementById("cropCoordsTxt");
  if (b && b.w > 0.01 && b.h > 0.01) {
    const rx = b.x * canvas.width;
    const ry = b.y * canvas.height;
    const rw = b.w * canvas.width;
    const rh = b.h * canvas.height;
    ctx.fillStyle = "rgba(0,0,0,0.48)";
    ctx.fillRect(0, 0, canvas.width, ry);
    ctx.fillRect(0, ry + rh, canvas.width, canvas.height - (ry + rh));
    ctx.fillRect(0, ry, rx, rh);
    ctx.fillRect(rx + rw, ry, canvas.width - (rx + rw), rh);
    ctx.strokeStyle = "#FF5A3C";
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 3]);
    ctx.strokeRect(rx, ry, rw, rh);
    ctx.setLineDash([]);
    lbl.textContent = `已框选局部：${Math.round(b.w * img.width)}×${Math.round(b.h * img.height)} px`;
  } else {
    lbl.textContent = `当前范围：整张样图（${img.width}×${img.height} px，可按住鼠标拖动框选局部）`;
  }
}

function _canvasNormPt(ev) {
  const c = document.getElementById("cropCanvas");
  const rect = c.getBoundingClientRect();
  return {
    x: Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width)),
    y: Math.max(0, Math.min(1, (ev.clientY - rect.top) / rect.height)),
  };
}

function onCropMouseDown(ev) {
  if (!APP.sampleImgObj) return;
  APP.draggingCrop = true;
  APP.cropStart = _canvasNormPt(ev);
  APP.cropBox = { x: APP.cropStart.x, y: APP.cropStart.y, w: 0, h: 0 };
  drawCropCanvas();
}
function onCropMouseMove(ev) {
  if (!APP.draggingCrop || !APP.cropStart) return;
  const pt = _canvasNormPt(ev);
  APP.cropBox = {
    x: Math.min(APP.cropStart.x, pt.x),
    y: Math.min(APP.cropStart.y, pt.y),
    w: Math.abs(pt.x - APP.cropStart.x),
    h: Math.abs(pt.y - APP.cropStart.y),
  };
  drawCropCanvas();
}
function onCropMouseUp() {
  if (!APP.draggingCrop) return;
  APP.draggingCrop = false;
  if (APP.cropBox && (APP.cropBox.w < 0.02 || APP.cropBox.h < 0.02)) {
    APP.cropBox = null;
    drawCropCanvas();
  }
}
function resetCropBox() {
  APP.cropBox = null;
  drawCropCanvas();
}

async function saveTaskMeta(regenPrompt = false) {
  const t = getActiveTask();
  if (!t) return;
  try {
    const r = await apiJson(`/api/tasks/${t.id}/update`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("fName").value.trim(),
        code: document.getElementById("fCode").value.trim(),
        action: document.getElementById("fAction").value.trim(),
        targetFrames: parseInt(document.getElementById("fFrames").value, 10),
        cellSize: parseInt(document.getElementById("fCellSize").value, 10),
        fps: parseInt(document.getElementById("fFps").value, 10) || 10,
        regenPrompt,
      }),
    });
    APP.state = r.state;
    renderSidebar();
    if (regenPrompt) toast("规格已保存，提示词已同步更新");
  } catch (e) {
    toast(e.message);
  }
}

async function uploadSampleFiles(files) {
  const t = getActiveTask();
  if (!t) return toast("请先新建或选择一个素材任务");
  const imgFiles = files.filter((f) => !f.type || f.type.startsWith("image/"));
  if (!imgFiles.length) return toast("请选择图片文件（PNG / JPG / WebP）");
  try {
    toast(`正在上传 ${imgFiles.length} 张样图...`);
    let lastState = null;
    for (const file of imgFiles) {
      const buf = await file.arrayBuffer();
      const r = await apiJson(`/api/tasks/${t.id}/upload-sample`, {
        method: "POST",
        headers: { "X-Filename": encodeURIComponent(file.name) },
        body: buf,
      });
      lastState = r.state;
    }
    if (lastState) APP.state = lastState;
    renderAll();
    toast(`已上传 ${imgFiles.length} 张样图！可点缩略图分别裁切或一键全部垫绿幕`, 3200);
  } catch (e) {
    toast("样图上传失败：" + e.message, 4000);
  }
}

async function runPrepareGreen(runAll = false) {
  const t = getActiveTask();
  if (!t) return;
  const samples = getTaskSamples(t);
  const act = getActiveSample(t);
  if (!samples.length || !act) return toast("请先上传至少 1 张样图");
  await saveTaskMeta(false);
  try {
    toast(runAll ? `正在为全部 ${samples.length} 张样图批量生成纯绿幕...` : "正在抠像并生成 1024×1024 纯绿幕底图...");
    const r = await apiJson(`/api/tasks/${t.id}/prepare-green`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        all: runAll,
        sampleId: act.id,
        cropBox: APP.cropBox,
        mode: document.getElementById("greenMode").value,
        bgTol: parseFloat(document.getElementById("slBgTol").value),
        heightRatio: parseFloat(document.getElementById("slHeightRatio").value) / 100.0,
        footYRatio: parseFloat(document.getElementById("slFootY").value) / 100.0,
      }),
    });
    APP.state = r.state;
    renderAll();
    toast(runAll ? `全部 ${r.processedCount} 张纯绿幕底图已生成！` : "当前图纯绿幕底图已生成！可以进入第 2 步制作视频");
  } catch (e) {
    toast("绿幕处理失败：" + e.message, 4000);
  }
}

function downloadGreenPng() {
  const t = getActiveTask();
  const act = getActiveSample(t);
  const gFile = (act && act.greenFile) || (t && t.greenImage);
  if (!t || !gFile) return toast("当前样图尚未生成绿幕底图");
  const a = document.createElement("a");
  a.href = `/files/${encodeURIComponent(t.id)}/${gFile.split("/").map(encodeURIComponent).join("/")}?download=${encodeURIComponent(t.code + "_green_1024.png")}`;
  a.click();
}

const ROLE_OPTIONS = [
  { val: "appearance", label: "角色外观" },
  { val: "style", label: "画风笔触" },
  { val: "pose", label: "动作姿势" },
  { val: "prop", label: "武器/细节" },
  { val: "first_frame", label: "首帧" },
  { val: "last_frame", label: "尾帧" },
];

// ---------------- STEP 2: Video Generation & Confirmation ----------------
function renderStep2(t) {
  document.getElementById("videoPrompt").value = t.prompt || "";

  // Render multi-reference image strip with flexible per-image role selectors
  const samples = getTaskSamples(t);
  const usedList = samples.filter((s) => s.useForVideo !== false);
  document.getElementById("refUsedCount").textContent = usedList.length;
  const refStrip = document.getElementById("step2RefStrip");
  if (!samples.length) {
    refStrip.innerHTML = `<div style="color:var(--muted); font-size:12px; padding:10px;">尚未上传样图，请先回到第 1 步上传 1 张或多张样图</div>`;
  } else {
    let ord = 0;
    refStrip.innerHTML = samples
      .map((s, idx) => {
        const used = s.useForVideo !== false;
        if (used) ord += 1;
        const imgFile = s.greenFile || s.file;
        const role = s.role || "appearance";
        const optsHtml = ROLE_OPTIONS.map(
          (o) => `<option value="${o.val}" ${o.val === role ? "selected" : ""}>${o.label}</option>`
        ).join("");
        return `
          <div class="ref-card ${used ? "used" : "unused"}">
            ${used ? `<span class="ref-ord">图${ord}</span>` : ""}
            <img src="${fileUrl(t.id, imgFile, false)}" alt="" title="点击插入 图${ord} 到提示词" onclick="${used ? `insertRefTag(${ord})` : ""}" style="cursor:${used ? "pointer" : "default"};" />
            <select class="ref-role-sel" title="设置此图用途" onchange="onChangeSampleRole('${s.id}', this.value)">
              ${optsHtml}
            </select>
            <div class="ref-card-meta">
              <label style="display:flex; align-items:center; gap:3px; cursor:pointer;">
                <input type="checkbox" ${used ? "checked" : ""} onchange="sampleAction('${s.id}', 'toggle_video')" />
                <span>${s.greenFile ? "绿幕" : "原图"}</span>
              </label>
              <div>
                ${idx > 0 ? `<button class="ref-mini-btn" title="左移" onclick="sampleAction('${s.id}', 'move_left')">◀</button>` : ""}
                ${idx < samples.length - 1 ? `<button class="ref-mini-btn" title="右移" onclick="sampleAction('${s.id}', 'move_right')">▶</button>` : ""}
              </div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  // Only auto-switch to multi-image model if user is VIP; for non-VIP keep seedance_pro_fast & show clear hint!
  const isVip = Boolean(APP.env && APP.env.dreamina && APP.env.dreamina.isVip);
  const modelSel = document.getElementById("videoModel");
  if (usedList.length >= 2 && isVip && modelSel.value === "seedance_pro_fast") {
    modelSel.value = "seedance_2.0_mini";
  }
  updateStep2VipHint();

  const linkCv = document.getElementById("linkCanvas");
  const cvUrl = (t.dreamina && t.dreamina.canvasUrl) || (APP.env && APP.env.dreamina && APP.env.dreamina.canvasUrl);
  if (cvUrl) {
    linkCv.href = cvUrl;
    linkCv.classList.remove("hidden");
  } else {
    linkCv.classList.add("hidden");
  }

  const vp = document.getElementById("videoPlayer");
  const vph = document.getElementById("videoPlaceholder");
  const metaTxt = document.getElementById("videoMetaTxt");
  const btnConf = document.getElementById("btnConfirmVideo");

  if (t.videoFile) {
    const src = fileUrl(t.id, t.videoFile, true);
    if (vp.dataset.srcKey !== `${t.id}_${t.updatedAt}`) {
      vp.src = src;
      vp.dataset.srcKey = `${t.id}_${t.updatedAt}`;
    }
    vp.classList.remove("hidden");
    vph.classList.add("hidden");
    btnConf.disabled = false;
    const m = t.videoMeta;
    metaTxt.textContent = m
      ? `${m.width}×${m.height} · ${m.fps}fps · ${m.durationSec}秒 · 共 ${m.totalFrames} 帧 ${t.videoConfirmed ? "（已确认 ✓）" : "（待确认）"}`
      : "视频已就绪";
  } else {
    vp.classList.add("hidden");
    vp.removeAttribute("src");
    vph.classList.remove("hidden");
    btnConf.disabled = true;
    metaTxt.textContent = "尚未生成或上传视频";
  }

  // Check if a Dreamina job is currently polling for this task
  pollJobOnce(t.id);
}

function setVideoSpeed(rate) {
  const vp = document.getElementById("videoPlayer");
  vp.playbackRate = rate;
  document.getElementById("spd10").classList.toggle("active", rate === 1.0);
  document.getElementById("spd05").classList.toggle("active", rate === 0.5);
}

function updateStep2VipHint() {
  const t = getActiveTask();
  const bar = document.getElementById("vipHintBar");
  const txt = document.getElementById("vipHintText");
  if (!t || !bar) return;
  const dm = APP.env && APP.env.dreamina;
  const isVip = Boolean(dm && dm.isVip);
  const usedList = getTaskSamples(t).filter((s) => s.useForVideo !== false);
  const model = document.getElementById("videoModel").value;

  if (dm && dm.loggedIn && !isVip) {
    if (model !== "seedance_pro_fast" || usedList.length >= 2) {
      txt.textContent =
        `当前即梦账号「${dm.accountName}」为非会员，CLI 仅支持「Seedance 1.0 Fast (720p · 单张图)」。多图参考需即梦 VIP，或可导出绿幕+提示词去 Google Flow 生成后拖回 MP4。`;
      bar.classList.remove("hidden");
      return;
    }
  }
  bar.classList.add("hidden");
}

async function keepOnlyFirstRef() {
  const t = getActiveTask();
  if (!t) return;
  const samples = getTaskSamples(t);
  let keptOne = false;
  for (const s of samples) {
    const shouldUse = !keptOne;
    if (shouldUse) keptOne = true;
    const cur = s.useForVideo !== false;
    if (cur !== shouldUse) {
      await apiJson(`/api/tasks/${t.id}/sample-action`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sampleId: s.id, op: "toggle_video" }),
      });
    }
  }
  document.getElementById("videoModel").value = "seedance_pro_fast";
  document.getElementById("videoResolution").value = "720P";
  document.getElementById("videoMode").value = "auto";
  await loadStateFromServer();
  generateFlexiblePrompt("smart");
  toast("已切为只用图1 + Seedance 1.0 Fast (720p)，现在可以直接点一键生成！");
}

async function onChangeSampleRole(sampleId, role) {
  await sampleAction(sampleId, "set_role", { role });
  generateFlexiblePrompt("smart");
}

function insertRefTag(ord) {
  const ta = document.getElementById("videoPrompt");
  const tag = `图${ord}`;
  const start = ta.selectionStart ?? ta.value.length;
  const end = ta.selectionEnd ?? ta.value.length;
  ta.value = ta.value.slice(0, start) + tag + ta.value.slice(end);
  ta.focus();
  ta.selectionStart = ta.selectionEnd = start + tag.length;
  toast(`已插入引用「${tag}」`);
}

function generateFlexiblePrompt(preset = "smart") {
  const t = getActiveTask();
  if (!t) return;
  const used = getTaskSamples(t).filter((s) => s.useForVideo !== false);
  const name = t.name || "角色";
  const action = t.action || "原地循环移动";
  const dir = t.direction || "朝右";
  const note = t.notes ? `额外要求：${t.notes}。` : "";
  const tail = `固定正侧面平视镜头，镜头绝对静止不推进不晃动，人物居中且脚底保持在同一水平位置不漂移。背景保持100%纯平亮绿色绿幕(#00FF00)，无阴影、无烟雾、无文字水印。${note}`;
  const modeSel = document.getElementById("videoMode");

  let text = "";
  if (used.length <= 1) {
    text = `2D游戏精灵动画素材，以图1为角色参考，保持「${name}」原有外观、服装与线条质感一致，面向${dir}在原地做流畅自然的「${action}」无缝循环动作。${tail}`;
    modeSel.value = "auto";
  } else if (preset === "flf") {
    text = `2D游戏精灵动画素材，从图1的起手姿态自然流畅地过渡到图2的结束姿态，完成「${name}」的「${action}」动作（面向${dir}），全程保持服装武器与画风稳定不变形。${tail}`;
    modeSel.value = "first_last_frame";
  } else if (preset === "appearance") {
    const refs = used.map((_, i) => `图${i + 1}`).join("、");
    text = `2D游戏精灵动画素材，综合参考${refs}中同一角色「${name}」的多角度外观、服饰与配色结构，保持形象高度统一，面向${dir}在原地做流畅自然的「${action}」无缝循环动作。${tail}`;
    modeSel.value = "m2v";
  } else if (preset === "style_mix") {
    const others = used.slice(1).map((_, i) => `图${i + 2}`).join("、");
    text = `2D游戏精灵动画素材，角色「${name}」的造型结构与服装严格参考图1，整体笔触质感、线条粗细与色彩氛围参考${others}，面向${dir}在原地做流畅自然的「${action}」无缝循环动作。${tail}`;
    modeSel.value = "m2v";
  } else if (preset === "pose_loop") {
    const refs = used.map((_, i) => `图${i + 1}`).join("、");
    text = `2D游戏精灵动画素材，参考${refs}的动作姿态与肢体节奏，保持「${name}」外观与画风完全统一，面向${dir}在原地连贯循环演绎「${action}」动作。${tail}`;
    modeSel.value = "m2v";
  } else {
    // smart: build tailored clauses directly from each image's chosen role!
    const groups = { appearance: [], style: [], pose: [], prop: [], first_frame: [], last_frame: [] };
    used.forEach((s, i) => {
      const r = s.role || "appearance";
      (groups[r] || groups.appearance).push(`图${i + 1}`);
    });
    const clauses = [];
    if (groups.first_frame.length && groups.last_frame.length) {
      clauses.push(`从${groups.first_frame.join("、")}起手姿态流畅过渡到${groups.last_frame.join("、")}结束姿态`);
      modeSel.value = used.length === 2 ? "first_last_frame" : "m2v";
    } else {
      modeSel.value = "m2v";
      if (groups.first_frame.length) clauses.push(`以${groups.first_frame.join("、")}作为起始主参考`);
      if (groups.last_frame.length) clauses.push(`收尾姿态参考${groups.last_frame.join("、")}`);
    }
    if (groups.appearance.length) clauses.push(`角色「${name}」的外观、服饰与轮廓严格参考${groups.appearance.join("、")}`);
    if (groups.style.length) clauses.push(`笔触质感与画风氛围参考${groups.style.join("、")}`);
    if (groups.pose.length) clauses.push(`动作姿态与发力节奏参考${groups.pose.join("、")}`);
    if (groups.prop.length) clauses.push(`武器与配饰细节参考${groups.prop.join("、")}`);
    text = `2D游戏精灵动画素材，${clauses.join("，")}；面向${dir}在原地完成流畅自然的「${action}」循环动作。${tail}`;
  }

  document.getElementById("videoPrompt").value = text;
  savePromptOnly(true);
}

async function savePromptOnly(silent = false) {
  const t = getActiveTask();
  if (!t) return;
  const prompt = document.getElementById("videoPrompt").value.trim();
  try {
    const r = await apiJson(`/api/tasks/${t.id}/update`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
    APP.state = r.state;
    if (!silent) toast("提示词已保存");
  } catch (e) {
    if (!silent) toast(e.message);
  }
}

async function copyPrompt() {
  const txt = document.getElementById("videoPrompt").value;
  try {
    await navigator.clipboard.writeText(txt);
    toast("提示词已复制到剪贴板！");
  } catch {
    toast("复制失败，请手动全选文本框复制");
  }
}

async function triggerDreaminaVideo(creditCeiling = null) {
  const t = getActiveTask();
  if (!t) return;
  const samples = getTaskSamples(t).filter((s) => s.useForVideo !== false);
  if (!samples.length && !t.greenImage) {
    toast("请先在第 1 步上传至少 1 张样图并生成绿幕底图");
    return goStep(1);
  }
  const prompt = document.getElementById("videoPrompt").value.trim();
  const payload = {
    prompt,
    model: document.getElementById("videoModel").value,
    videoMode: document.getElementById("videoMode").value,
    duration: parseInt(document.getElementById("videoDuration").value, 10),
    ratio: document.getElementById("videoRatio").value,
    resolution: document.getElementById("videoResolution").value,
  };
  if (creditCeiling !== null) payload.creditCeiling = creditCeiling;

  const btn = document.getElementById("btnGenVideo");
  btn.disabled = true;
  showJobBanner("正在向即梦提交视频任务...", "", "");
  try {
    const r = await apiJson(`/api/tasks/${t.id}/generate-video`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (r.status === "needs_credit_confirm") {
      APP.pendingCredit = {
        taskId: t.id,
        ceiling: r.minimumCreditCeiling,
      };
      document.getElementById("creditModalText").textContent =
        r.message || `本次即梦视频生成最多消耗约 ${r.minimumCreditCeiling} 积分，是否确认继续提交？`;
      openModal("modalCredit");
      hideJobBanner();
      btn.disabled = false;
      return;
    }
    if (r.status === "running") {
      toast("任务已成功提交即梦，正在等待生成...");
      startJobPolling(t.id);
    }
  } catch (e) {
    showJobBanner(e.message, "", "err");
    btn.disabled = false;
  }
}

async function confirmCreditAndRun() {
  if (!APP.pendingCredit) return;
  const ceiling = APP.pendingCredit.ceiling;
  closeModal("modalCredit");
  await triggerDreaminaVideo(ceiling);
}

function showJobBanner(msg, timerTxt, cls) {
  const b = document.getElementById("videoJobBanner");
  b.className = "job-banner" + (cls ? " " + cls : "");
  document.getElementById("videoJobMsg").textContent = msg;
  document.getElementById("videoJobTimer").textContent = timerTxt;
}
function hideJobBanner() {
  document.getElementById("videoJobBanner").classList.add("hidden");
}

function startJobPolling(taskId) {
  clearInterval(APP.jobPoller);
  APP.jobPoller = setInterval(() => pollJobOnce(taskId), 3000);
  pollJobOnce(taskId);
}

async function pollJobOnce(taskId) {
  try {
    const r = await apiJson(`/api/tasks/${taskId}/job`);
    const job = r.job;
    const btn = document.getElementById("btnGenVideo");
    if (!job || job.status === "idle") {
      hideJobBanner();
      btn.disabled = false;
      return;
    }
    if (job.status === "running") {
      btn.disabled = true;
      showJobBanner(job.stage || "视频生成中...", `${job.elapsed || 0}s`, "");
      if (!APP.jobPoller) startJobPolling(taskId);
    } else if (job.status === "done") {
      clearInterval(APP.jobPoller);
      APP.jobPoller = null;
      btn.disabled = false;
      APP.state = r.state;
      showJobBanner(job.stage || "视频已下载完成！", "✓ 完成", "ok");
      renderSidebar();
      renderStepper();
      if (APP.step === 2 && APP.activeTaskId === taskId) {
        const t = getActiveTask();
        if (t && t.videoFile) {
          const vp = document.getElementById("videoPlayer");
          vp.src = fileUrl(t.id, t.videoFile, true);
          vp.classList.remove("hidden");
          document.getElementById("videoPlaceholder").classList.add("hidden");
          document.getElementById("btnConfirmVideo").disabled = false;
          const m = t.videoMeta;
          if (m) {
            document.getElementById("videoMetaTxt").textContent =
              `${m.width}×${m.height} · ${m.fps}fps · ${m.durationSec}秒 · 共 ${m.totalFrames} 帧（待确认）`;
          }
        }
      }
    } else if (job.status === "failed") {
      clearInterval(APP.jobPoller);
      APP.jobPoller = null;
      btn.disabled = false;
      showJobBanner(job.error || "生成失败", "✕", "err");
    }
  } catch {
    // ignore transient poll errors
  }
}

async function uploadVideoFile(file) {
  const t = getActiveTask();
  if (!t) return;
  try {
    toast(`正在上传并拆解视频帧：${file.name}...`, 4000);
    const buf = await file.arrayBuffer();
    const r = await apiJson(`/api/tasks/${t.id}/upload-video`, {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name) },
      body: buf,
    });
    APP.state = r.state;
    renderAll();
    toast(`视频已导入（共 ${r.meta.totalFrames} 帧），请播放确认满意后进入抽帧！`, 3500);
  } catch (e) {
    toast("视频导入失败：" + e.message, 4000);
  }
}

async function confirmVideoAndGo() {
  const t = getActiveTask();
  if (!t || !t.videoFile) return;
  try {
    const r = await apiJson(`/api/tasks/${t.id}/confirm-video`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirmed: true }),
    });
    APP.state = r.state;
    APP.step = 3;
    renderAll();
    await refreshSpritePreview();
    toast("视频已确认！已为你自动推荐循环帧，可直接微调或送进 FrameRonin");
  } catch (e) {
    toast(e.message);
  }
}

// ---------------- STEP 3: Frame Extraction & FrameRonin ----------------
function renderStep3(t) {
  const cfg = t.extractSettings || {};
  document.getElementById("exCellSize").value = String(cfg.cellSize || t.cellSize || 160);
  document.getElementById("exFps").value = String(cfg.fps || t.fps || 10);
  const tol = Math.round(cfg.greenTolerance ?? 56);
  const foot = Math.round((cfg.footBaseline ?? 0.92) * 100);
  const usable = Math.round((cfg.usableRatio ?? 0.84) * 100);
  document.getElementById("exTol").value = tol;
  document.getElementById("valExTol").textContent = tol;
  document.getElementById("exFoot").value = foot;
  document.getElementById("valExFoot").textContent = foot + "%";
  document.getElementById("exUsable").value = usable;
  document.getElementById("valExUsable").textContent = usable + "%";
  document.getElementById("exRemoveWm").checked = cfg.removeWatermark !== false;
  document.getElementById("exDespill").checked = cfg.despill !== false;
  document.getElementById("exFlipH").checked = Boolean(cfg.flipH);

  APP.selectedFrames = Array.isArray(t.selectedFrames) ? [...t.selectedFrames] : [];
  if (APP.selectedFrames.length === 0 && t.videoMeta && t.videoMeta.recommendedFrames) {
    APP.selectedFrames = [...t.videoMeta.recommendedFrames];
  }

  renderFilmstrip(t);
  renderSelectedStrip();

  if (t.videoFile && APP.selectedFrames.length > 0) {
    refreshSpritePreview();
  } else {
    APP.previewSheetImg = null;
    APP.previewMeta = null;
    document.getElementById("spriteEmptyHint").classList.remove("hidden");
  }
}

function renderFilmstrip(t) {
  const el = document.getElementById("filmstrip");
  const hint = document.getElementById("filmstripHint");
  if (!t.videoMeta || !t.videoMeta.thumbs || !t.videoMeta.thumbs.length) {
    el.innerHTML = `<div style="grid-column:1/-1; text-align:center; padding:26px; color:var(--muted);">尚未加载视频，请先在第 2 步生成或上传 MP4（也可直接点右上角回传 FrameRonin 精灵表）</div>`;
    hint.textContent = "等待视频加载";
    return;
  }
  const m = t.videoMeta;
  hint.textContent = `原视频共 ${m.totalFrames} 帧（${m.fps}fps，显示 ${m.thumbs.length} 个抽样帧）；当前目标 ${t.targetFrames} 帧`;
  el.innerHTML = m.thumbs
    .map((th) => {
      const pos = APP.selectedFrames.indexOf(th.index);
      const picked = pos >= 0;
      return `
        <div class="frame-tile ${picked ? "picked" : ""}" onclick="toggleFramePick(${th.index})">
          ${picked ? `<span class="frame-order">${pos + 1}</span>` : ""}
          <img src="${fileUrl(t.id, "thumbs/" + th.file, false)}" loading="lazy" alt="F${th.index}" />
          <div class="frame-lbl">F${String(th.index).padStart(3, "0")} · ${th.timeSec}s</div>
        </div>
      `;
    })
    .join("");
}

function renderSelectedStrip() {
  const el = document.getElementById("selectedStrip");
  document.getElementById("selectedCountLbl").textContent = `已选 ${APP.selectedFrames.length} 帧`;
  if (!APP.selectedFrames.length) {
    el.innerHTML = "";
    return;
  }
  el.innerHTML = APP.selectedFrames
    .map(
      (idx, k) =>
        `<span class="sel-pill" title="点击移除此帧" onclick="toggleFramePick(${idx})">#${k + 1} F${String(idx).padStart(3, "0")} ×</span>`
    )
    .join("");
}

function toggleFramePick(frameIdx) {
  const pos = APP.selectedFrames.indexOf(frameIdx);
  if (pos >= 0) {
    APP.selectedFrames.splice(pos, 1);
  } else {
    if (APP.selectedFrames.length >= 16) return toast("单组精灵表最多选 16 帧");
    APP.selectedFrames.push(frameIdx);
  }
  const t = getActiveTask();
  if (t) renderFilmstrip(t);
  renderSelectedStrip();
  if (APP.selectedFrames.length > 0) {
    refreshSpritePreview();
  } else {
    APP.previewSheetImg = null;
    document.getElementById("spriteEmptyHint").classList.remove("hidden");
  }
}

function applyRecommendedFrames() {
  const t = getActiveTask();
  if (!t || !t.videoMeta || !t.videoMeta.recommendedFrames) return toast("请先加载视频");
  APP.selectedFrames = [...t.videoMeta.recommendedFrames];
  renderFilmstrip(t);
  renderSelectedStrip();
  refreshSpritePreview();
  toast(`已智能挑选 ${APP.selectedFrames.length} 帧循环动作`);
}

function clearSelectedFrames() {
  APP.selectedFrames = [];
  const t = getActiveTask();
  if (t) renderFilmstrip(t);
  renderSelectedStrip();
  APP.previewSheetImg = null;
  document.getElementById("spriteEmptyHint").classList.remove("hidden");
}

function collectExtractSettings() {
  return {
    cellSize: parseInt(document.getElementById("exCellSize").value, 10),
    fps: parseInt(document.getElementById("exFps").value, 10) || 10,
    greenTolerance: parseFloat(document.getElementById("exTol").value),
    footBaseline: parseFloat(document.getElementById("exFoot").value) / 100.0,
    usableRatio: parseFloat(document.getElementById("exUsable").value) / 100.0,
    removeWatermark: document.getElementById("exRemoveWm").checked,
    despill: document.getElementById("exDespill").checked,
    flipH: document.getElementById("exFlipH").checked,
  };
}

function syncFpsPreview() {
  if (APP.previewMeta) {
    APP.previewMeta.fps = parseInt(document.getElementById("exFps").value, 10) || 10;
  }
}

async function refreshSpritePreview() {
  const t = getActiveTask();
  if (!t || !t.videoFile || !APP.selectedFrames.length) return;
  try {
    const r = await apiJson(`/api/tasks/${t.id}/preview-sheet`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        frameIndices: APP.selectedFrames,
        settings: collectExtractSettings(),
      }),
    });
    const img = new Image();
    img.onload = () => {
      APP.previewSheetImg = img;
      APP.previewMeta = r.preview;
      APP.previewFrameIdx = 0;
      document.getElementById("spriteEmptyHint").classList.add("hidden");
      document.getElementById("previewSpecBadge").textContent =
        `${r.preview.cols}×1 · ${r.preview.cellSize}px · ${r.preview.fps}fps · 脚底 ${Math.round(r.preview.footBaseline * 100)}%`;
    };
    img.src = fileUrl(t.id, r.preview.previewSheet, true);
  } catch (e) {
    toast("预览生成失败：" + e.message);
  }
}

async function buildOfficialSheet() {
  const t = getActiveTask();
  if (!t || !t.videoFile || !APP.selectedFrames.length) return toast("请至少选择 1 帧视频画面");
  const btn = document.getElementById("btnBuildSheet");
  btn.disabled = true;
  try {
    toast("正在生成正式精灵表、单帧序列、GIF 与验收图...");
    const r = await apiJson(`/api/tasks/${t.id}/build-sheet`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        frameIndices: APP.selectedFrames,
        settings: collectExtractSettings(),
      }),
    });
    APP.state = r.state;
    APP.step = 4;
    renderAll();
    toast(`精灵表「${r.deliverables.sheetName}」已生成并加入总览看板！`, 3500);
  } catch (e) {
    toast("生成失败：" + e.message, 4000);
  } finally {
    btn.disabled = false;
  }
}

function setPreviewBg(mode) {
  APP.previewBg = mode;
  document.querySelectorAll("#previewBgGroup button").forEach((b) => b.classList.toggle("active", b.dataset.bg === mode));
  const st = document.getElementById("spriteStage");
  st.className = "sprite-preview-stage " + (mode === "dark" ? "bg-dark" : mode === "light" ? "bg-light" : mode === "sil" ? "bg-white" : "bg-check");
}

function togglePreviewPlay() {
  APP.previewPlaying = !APP.previewPlaying;
  document.getElementById("btnPlayToggle").textContent = APP.previewPlaying ? "⏸ 暂停" : "▶ 播放";
}

function stepPreviewFrame(delta) {
  if (!APP.previewMeta) return;
  APP.previewPlaying = false;
  document.getElementById("btnPlayToggle").textContent = "▶ 播放";
  const n = APP.previewMeta.cols || 1;
  APP.previewFrameIdx = (APP.previewFrameIdx + delta + n) % n;
}

// ---------------- FrameRonin Integration (Strictly Local-Only) ----------------
function showLocalFrameRoninSetupModal(reasonMsg) {
  const fr = (APP.env && APP.env.frameRonin) || {};
  const missingItems = [];
  if (fr.hasGit === false) missingItems.push("Git（https://git-scm.com/downloads）");
  if (fr.hasNode === false || fr.hasNpm === false) missingItems.push("Node.js 18+ LTS（https://nodejs.org/）");
  const missingHtml = missingItems.length
    ? `<p style="margin-top:8px; color:var(--accent);"><b>检测到本机尚未安装：</b>${missingItems.join("、")}</p>`
    : "";
  document.getElementById("viewerTitle").textContent = "🗡 FrameRonin 需先完成本地安装（仅本地运行）";
  document.getElementById("viewerBody").innerHTML = `
    <div style="text-align:left; font-size:13px; line-height:1.75; padding:6px 4px;">
      <p>${escapeHtml(reasonMsg || "当前电脑尚未部署本地 FrameRonin。本工作台仅允许调用纯本地版 FrameRonin（127.0.0.1:5173），不会跳转到在线网页版。")}</p>
      ${missingHtml}
      <p style="margin-top:8px;"><b>本地部署步骤：</b></p>
      <ol style="margin:4px 0 0 18px; padding:0;">
        <li>确认电脑已安装 <b>Git</b> 与 <b>Node.js 18+ LTS</b>；</li>
        <li>在终端运行一键部署命令：<code>python scripts/setup_env.py --install-frameronin</code></li>
        <li>安装完成后回到本页刷新状态，点击「送进本地 FrameRonin 精细精修」即可自动拉起本地 <code>http://127.0.0.1:5173/</code>。</li>
      </ol>
      <p style="margin-top:10px; color:var(--muted);">💡 提示：即使暂不安装本地 FrameRonin，你也可以直接使用本工作台内置的「智能抽帧 + 抠绿去水印 + 脚底对齐」引擎出表！</p>
    </div>
  `;
  openModal("modalViewer");
}

async function openFrameRonin() {
  await refreshEnv(false);
  const fr = APP.env && APP.env.frameRonin;
  if (fr && fr.localOnline) {
    window.open(fr.localUrl, "_blank");
    return true;
  }
  if (fr && fr.localDirExists && fr.nodeModulesInstalled && fr.hasNpm) {
    toast("正在启动纯本地 FrameRonin (127.0.0.1:5173)...", 3500);
    try {
      const r = await apiJson("/api/frameronin/launch", { method: "POST" });
      await refreshEnv(false);
      if (r.result && r.result.ok && r.result.url) {
        window.open(r.result.url, "_blank");
        return true;
      }
      showLocalFrameRoninSetupModal(r.result && r.result.message);
      return false;
    } catch (e) {
      showLocalFrameRoninSetupModal("本地 FrameRonin 启动失败：" + e.message);
      return false;
    }
  }
  showLocalFrameRoninSetupModal(
    !fr || !fr.hasNpm
      ? "本机未检测到 Node.js / npm，无法启动本地 FrameRonin。"
      : "未检测到已安装依赖的本地 FrameRonin 目录。"
  );
  return false;
}

async function openFrameRoninWithGuide() {
  const t = getActiveTask();
  const opened = await openFrameRonin();
  if (!opened) return;
  if (t && t.videoFile) {
    await openTaskFolder();
  }
  document.getElementById("viewerTitle").textContent = "🗡 已打开本地 FrameRonin（两步无缝衔接）";
  document.getElementById("viewerBody").innerHTML = `
    <div style="text-align:left; font-size:13px; line-height:1.7; padding:6px 4px;">
      <p><b>1.</b> 已自动打开纯本地 FrameRonin 页面（<code>http://127.0.0.1:5173/</code>）${t && t.videoFile ? "及当前任务的本地文件夹" : ""}，把里面的 <code>video_raw.mp4</code> 直接拖进本地 FrameRonin 即可手动抽帧、调绿幕或转像素风。</p>
      <p style="margin-top:6px;"><b>2.</b> 在本地 FrameRonin 导出横排透明 PNG 精灵表后，回到本工作台点击 <b>「⬆ 回传 FrameRonin 导出的精灵表」</b>，就会自动生成四合一验收图并汇总进总览看板！</p>
    </div>
  `;
  openModal("modalViewer");
}

function openImportSheetModal() {
  const t = getActiveTask();
  if (!t) return toast("请先选中一个任务");
  document.getElementById("impCols").value = t.targetFrames || "";
  document.getElementById("impFps").value = t.fps || 10;
  openModal("modalImportSheet");
}

async function uploadExternalSheet(file) {
  const t = getActiveTask();
  if (!t) return;
  try {
    const cols = document.getElementById("impCols").value.trim();
    const fps = document.getElementById("impFps").value || "10";
    const foot = (parseFloat(document.getElementById("impFoot").value || "92") / 100.0).toFixed(2);
    const q = new URLSearchParams({ fps, foot });
    if (cols) q.set("cols", cols);
    const buf = await file.arrayBuffer();
    const r = await apiJson(`/api/tasks/${t.id}/import-sheet?${q.toString()}`, {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name) },
      body: buf,
    });
    APP.state = r.state;
    closeModal("modalImportSheet");
    APP.step = 4;
    renderAll();
    toast(`已收录外部精修精灵表「${r.deliverables.sheetName}」！`);
  } catch (e) {
    toast("回传失败：" + e.message, 4000);
  }
}

// ---------------- STEP 4: Gallery Wall & ZIP Export ----------------
function renderGallery() {
  const grid = document.getElementById("galleryGrid");
  const empty = document.getElementById("galleryEmpty");
  const doneTasks = APP.state.tasks.filter((t) => t.deliverables);
  APP.galleryCanvases = [];

  if (!doneTasks.length) {
    grid.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  const bgCls = APP.galleryBg === "dark" ? "bg-dark" : APP.galleryBg === "light" ? "bg-light" : "bg-check";
  grid.innerHTML = doneTasks
    .map((t) => {
      const d = t.deliverables;
      const sheetUrl = fileUrl(t.id, d.sheetFile, false);
      const dlSheet = `/files/${encodeURIComponent(t.id)}/${d.sheetFile}?download=${encodeURIComponent(d.sheetName)}`;
      const dlGif = `/files/${encodeURIComponent(t.id)}/${d.gifFile}?download=${encodeURIComponent(t.code + "_preview.gif")}`;
      return `
        <div class="gal-card">
          <div class="gal-stage ${bgCls}">
            <div class="gal-badge-row">
              <span class="mini-tag teal">${d.cols}×${d.rows}</span>
              <span class="mini-tag">${d.fps} fps</span>
              <span class="mini-tag">${d.source === "frameronin_import" ? "FrameRonin" : "内置抽帧"}</span>
            </div>
            <canvas id="galCv_${t.id}" width="160" height="160"></canvas>
          </div>
          <div class="gal-strip-wrap ${bgCls}">
            <img src="${sheetUrl}" alt="${d.sheetName}" title="完整精灵表横条预览" />
          </div>
          <div class="gal-body">
            <div class="gal-title">
              <span>${t.name}</span>
              <span style="font-size:11px; color:var(--muted); font-family:Consolas,monospace;">${d.sheetName}</span>
            </div>
            <div class="gal-spec">${d.specLine}</div>
            <div class="gal-actions">
              <a class="btn btn-primary btn-sm" href="${dlSheet}">⬇ 精灵表 PNG</a>
              <button class="btn btn-sm" onclick="viewQaBoard('${t.id}')">🔍 暗亮底验收图</button>
              <a class="btn btn-sm" href="${dlGif}">GIF</a>
              <button class="btn btn-sm" onclick="openTaskFolder('${t.id}', 'output')">📂</button>
              <button class="btn btn-sm" onclick="editTaskInStep3('${t.id}')">✎ 微调</button>
            </div>
          </div>
        </div>
      `;
    })
    .join("");

  // Bind live sprite sheet animations for every card
  doneTasks.forEach((t) => {
    const d = t.deliverables;
    const cv = document.getElementById(`galCv_${t.id}`);
    if (!cv) return;
    const img = new Image();
    img.src = fileUrl(t.id, d.sheetFile, true);
    APP.galleryCanvases.push({
      canvas: cv,
      img,
      cols: d.cols || 1,
      fps: d.fps || 10,
      acc: 0,
      frame: 0,
    });
  });
}

function setGalleryBg(mode) {
  APP.galleryBg = mode;
  document.querySelectorAll("#galBgGroup button").forEach((b) => b.classList.toggle("active", b.dataset.bg === mode));
  renderGallery();
}

function toggleGalleryPlay() {
  APP.galleryPlaying = !APP.galleryPlaying;
  document.getElementById("btnGalPlay").textContent = APP.galleryPlaying ? "⏸ 暂停全部动画" : "▶ 播放全部动画";
}

function editTaskInStep3(taskId) {
  APP.activeTaskId = taskId;
  APP.step = 3;
  renderAll();
}

function viewQaBoard(taskId) {
  const t = APP.state.tasks.find((x) => x.id === taskId);
  if (!t || !t.deliverables) return;
  document.getElementById("viewerTitle").textContent = `🔍 四合一实机验收图 · ${t.name}（暗底 / 亮底 / 64px 实寸 / 64px 纯黑剪影）`;
  document.getElementById("viewerBody").innerHTML = `
    <img src="${fileUrl(t.id, t.deliverables.qaFile, true)}" style="max-width:100%; border:1px solid var(--border); border-radius:6px;" />
    <div style="margin-top:8px; font-size:12px; color:var(--muted);">规格备注：<code>${t.deliverables.specLine}</code></div>
  `;
  openModal("modalViewer");
}

async function openTaskFolder(taskId = null, sub = "") {
  const tid = taskId || APP.activeTaskId;
  if (!tid) return;
  try {
    await apiJson("/api/open-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ taskId: tid, sub }),
    });
  } catch (e) {
    toast(e.message);
  }
}

async function openExportsFolder() {
  try {
    await apiJson("/api/open-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sub: "exports" }),
    });
  } catch (e) {
    toast(e.message);
  }
}

async function exportAllZip() {
  try {
    toast("正在打包全部精灵表、单帧序列、验收图与清单...");
    const r = await apiJson("/api/export-zip", { method: "POST" });
    const a = document.createElement("a");
    a.href = r.downloadUrl;
    a.click();
    toast(`交付包「${r.zipName}」已开始下载！`, 3500);
  } catch (e) {
    toast(e.message, 3500);
  }
}

// ---------------- Unified Animation Loop (Step 3 + Step 4) ----------------
function startAnimationLoops() {
  let lastTs = performance.now();
  let step3Acc = 0;

  function tick(now) {
    const dt = Math.min(0.1, (now - lastTs) / 1000.0);
    lastTs = now;

    // Step 3 live canvas
    if (APP.step === 3 && APP.previewSheetImg && APP.previewMeta) {
      const m = APP.previewMeta;
      const n = Math.max(1, m.cols || 1);
      const fps = Math.max(1, m.fps || 10);
      if (APP.previewPlaying) {
        step3Acc += dt;
        if (step3Acc >= 1.0 / fps) {
          step3Acc = 0;
          APP.previewFrameIdx = (APP.previewFrameIdx + 1) % n;
        }
      }
      drawStep3Canvas();
    }

    // Step 4 gallery cards
    if (APP.step === 4 && APP.galleryCanvases.length) {
      for (const item of APP.galleryCanvases) {
        if (!item.img.complete || item.img.naturalWidth === 0) continue;
        if (APP.galleryPlaying) {
          item.acc += dt;
          if (item.acc >= 1.0 / Math.max(1, item.fps)) {
            item.acc = 0;
            item.frame = (item.frame + 1) % item.cols;
          }
        }
        const cv = item.canvas;
        const ctx = cv.getContext("2d");
        ctx.clearRect(0, 0, cv.width, cv.height);
        const fw = item.img.naturalWidth / item.cols;
        const fh = item.img.naturalHeight;
        const scale = Math.min((cv.width - 14) / fw, (cv.height - 14) / fh);
        const dw = fw * scale;
        const dh = fh * scale;
        ctx.drawImage(item.img, item.frame * fw, 0, fw, fh, (cv.width - dw) / 2, (cv.height - dh) / 2, dw, dh);
      }
    }

    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

function drawStep3Canvas() {
  const cv = document.getElementById("spritePreviewCanvas");
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  const img = APP.previewSheetImg;
  const m = APP.previewMeta;
  if (!img || !m) return;

  const n = Math.max(1, m.cols || 1);
  const idx = APP.previewFrameIdx % n;
  const fw = img.naturalWidth / n;
  const fh = img.naturalHeight;

  const isSil = APP.previewBg === "sil";
  const show64 = document.getElementById("chkReal64").checked;
  const showFoot = document.getElementById("chkFootLine").checked;

  const mainSize = isSil ? 64 : 210;
  const mx = show64 ? Math.round((cv.width - mainSize - 80) / 2) : Math.round((cv.width - mainSize) / 2);
  const my = Math.round((cv.height - mainSize) / 2);

  if (isSil) {
    // Draw pure black 64px silhouette centered
    const off = document.createElement("canvas");
    off.width = 64;
    off.height = 64;
    const octx = off.getContext("2d");
    octx.drawImage(img, idx * fw, 0, fw, fh, 0, 0, 64, 64);
    octx.globalCompositeOperation = "source-in";
    octx.fillStyle = "#000000";
    octx.fillRect(0, 0, 64, 64);
    ctx.drawImage(off, Math.round((cv.width - 64) / 2), Math.round((cv.height - 64) / 2));
  } else {
    ctx.drawImage(img, idx * fw, 0, fw, fh, mx, my, mainSize, mainSize);
    if (showFoot) {
      const fy = my + mainSize * (m.footBaseline || 0.92);
      ctx.strokeStyle = "rgba(220, 65, 45, 0.9)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(mx - 12, fy);
      ctx.lineTo(mx + mainSize + 12, fy);
      ctx.stroke();
    }
    if (show64) {
      const s64x = mx + mainSize + 18;
      const s64y = my + mainSize - 64;
      ctx.strokeStyle = "rgba(180,170,155,0.45)";
      ctx.strokeRect(s64x, s64y, 64, 64);
      ctx.drawImage(img, idx * fw, 0, fw, fh, s64x, s64y, 64, 64);
      ctx.fillStyle = APP.previewBg === "dark" ? "#BDB5A8" : "#6A6256";
      ctx.font = "10px Consolas, monospace";
      ctx.fillText("64px", s64x + 18, s64y - 4);
    }
  }

  // Frame index pill top-right
  ctx.fillStyle = "rgba(24,22,20,0.72)";
  ctx.fillRect(cv.width - 76, 8, 68, 20);
  ctx.fillStyle = "#F5F0E6";
  ctx.font = "bold 11px Consolas, monospace";
  ctx.fillText(`帧 ${idx + 1}/${n}`, cv.width - 66, 22);
}

window.addEventListener("DOMContentLoaded", init);
