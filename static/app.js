/* ComfyUI LAN Studio Frontend */
(() => {
  "use strict";

  const clientId = "web_" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
  const state = {
    catalog: null,
    folders: [],
    currentFolderFilter: "",
    activeTab: "txt2img",
    t2iLoras: [],
    inpLoras: [],
    activeRecipeId: null,
    activeInpaintPreset: "clothing",
    pendingTasks: {}, // prompt_id -> { mode, folder }
    ws: null,
    // Inpaint source state
    inpSource: null, // { type: 'history'|'data', folder?, filename?, dataUrl?, url? }
    inpLastResult: null, // { folder, filename, url, download_url }
    inpTool: "draw",
    inpDrawing: false,
    inpLastPt: null,
    inpUndoStack: [],
    inpHasImage: false,
    // Lightbox state
    lbItem: null,
  };

  const $ = (id) => document.getElementById(id);

  // ---- Toast ----
  function toast(msg, kind = "info", duration = 3200) {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    $("toastContainer").appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 220);
    }, duration);
  }

  // ---- API Helper ----
  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: opts.body ? { "Content-Type": "application/json" } : undefined,
      ...opts,
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error(txt || `HTTP ${res.status}`);
    }
    return res.json();
  }

  // ---- Tabs ----
  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    $(`panel-${tab}`).classList.add("active");
    document.querySelectorAll(".nav-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    if (tab === "history") loadHistory();
  }

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // ---- Status & WebSocket ----
  async function refreshStatus() {
    try {
      const s = await api("/api/status");
      const dot = $("statusDot");
      const txt = $("statusText");
      const vram = $("vramBadge");
      if (s.comfy_ok) {
        dot.className = "status-dot ok";
        const q = s.queue_running + s.queue_pending;
        txt.textContent = q > 0 ? `运行中 (队列 ${q})` : "就绪";
        $("cancelBtn").classList.toggle("hidden", q === 0);
        if (s.vram_total_mb) {
          vram.classList.remove("hidden");
          vram.textContent = `VRAM ${s.vram_free_mb}/${s.vram_total_mb} MB`;
        }
      } else {
        dot.className = "status-dot err";
        txt.textContent = "ComfyUI 未连接";
        $("cancelBtn").classList.add("hidden");
      }
    } catch {
      $("statusDot").className = "status-dot err";
      $("statusText").textContent = "后端离线";
    }
  }

  function connectWS() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws?clientId=${encodeURIComponent(clientId)}`);
    state.ws = ws;

    ws.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      const { type, data } = msg;

      if (type === "progress") {
        const val = data.value || 0;
        const max = data.max || 1;
        const pct = Math.min(100, Math.round((val / max) * 100));
        updateProgress(`采样中 ${val}/${max}`, pct);
      } else if (type === "execution_start") {
        updateProgress("正在加载模型与准备潜空间…", 5);
        $("cancelBtn").classList.remove("hidden");
      } else if (type === "executing") {
        if (data.node === null) {
          hideProgress();
          $("cancelBtn").classList.add("hidden");
        }
      } else if (type === "result") {
        const pid = data.prompt_id;
        const task = state.pendingTasks[pid] || {};
        delete state.pendingTasks[pid];
        hideProgress();
        $("cancelBtn").classList.add("hidden");
        handleGenerationResult(data.images || [], task.mode || (data.images?.[0]?.meta?.mode));
        loadFolders();
        if (state.activeTab === "history") loadHistory();
      } else if (type === "execution_error") {
        hideProgress();
        $("cancelBtn").classList.add("hidden");
        const errMsg = data.exception_message || "执行出错";
        toast(`生成失败：${errMsg}`, "err", 6000);
        setBusy(false);
      }
    };

    ws.onclose = () => {
      setTimeout(connectWS, 2500);
    };
  }

  function updateProgress(text, pct) {
    const showT2i = state.activeTab === "txt2img" || Object.values(state.pendingTasks).some((t) => t.mode === "txt2img");
    const showInp = state.activeTab === "inpaint" || Object.values(state.pendingTasks).some((t) => t.mode === "inpaint");
    if (showT2i) {
      $("t2iProgressWrap").classList.remove("hidden");
      $("t2iProgressText").textContent = text;
      $("t2iProgressPct").textContent = `${pct}%`;
      $("t2iProgressFill").style.width = `${pct}%`;
    }
    if (showInp) {
      $("inpProgressWrap").classList.remove("hidden");
      $("inpProgressText").textContent = text;
      $("inpProgressPct").textContent = `${pct}%`;
      $("inpProgressFill").style.width = `${pct}%`;
    }
  }

  function hideProgress() {
    $("t2iProgressWrap").classList.add("hidden");
    $("inpProgressWrap").classList.add("hidden");
    setBusy(false);
  }

  function setBusy(busy) {
    $("t2iGenerateBtn").disabled = busy;
    $("inpRunBtn").disabled = busy;
    $("t2iGenerateBtn").textContent = busy ? "⏳ 生成中…" : "✨ 开始生成";
    $("inpRunBtn").textContent = busy ? "⏳ 重绘中…" : "🖌️ 开始局部重绘";
  }

  function handleGenerationResult(images, mode) {
    if (!images.length) return;
    if (mode === "inpaint") {
      const im = images[0];
      state.inpLastResult = im;
      const beforeSrc = state.inpSource?.dataUrl || state.inpSource?.url || $("inpBaseCanvas").toDataURL("image/png");
      $("inpBeforeImg").src = beforeSrc;
      $("inpAfterImg").src = im.url + "?t=" + Date.now();
      $("inpDownloadResultBtn").href = im.download_url;
      $("inpCompareSlider").value = 50;
      $("inpAfterWrap").style.clipPath = "inset(0 0 0 50%)";
      $("inpResultSection").classList.remove("hidden");
      toast(`局部重绘完成 → output/${im.folder}/${im.filename}`, "ok");
    } else if (mode === "upscale") {
      const im = images[0];
      toast(`高清放大完成 (${im.meta?.width || "?"}×${im.meta?.height || "?"}) → output/${im.folder}/${im.filename}`, "ok", 4500);
      if (state.activeTab === "txt2img") renderT2iResults(images, true);
    } else {
      renderT2iResults(images, false);
      toast(`已生成 ${images.length} 张图片 → output/${images[0].folder}/`, "ok");
    }
  }

  // ---- Folders ----
  async function loadFolders() {
    const res = await api("/api/folders");
    state.folders = res.folders || [];
    for (const selId of ["t2iFolder", "inpFolder"]) {
      const sel = $(selId);
      const prev = sel.value || "default";
      sel.innerHTML = "";
      state.folders.forEach((f) => {
        const opt = document.createElement("option");
        opt.value = f.name;
        opt.textContent = `${f.name} (${f.count})`;
        sel.appendChild(opt);
      });
      if (state.folders.some((f) => f.name === prev)) sel.value = prev;
    }
    renderHistoryFolderTabs();
  }

  async function promptCreateFolder(targetSelectId) {
    const name = prompt("请输入新建文件夹名称（将创建在 output/ 下）：", "");
    if (!name || !name.trim()) return;
    try {
      const res = await api("/api/folders", {
        method: "POST",
        body: JSON.stringify({ name: name.trim() }),
      });
      await loadFolders();
      if (targetSelectId) $(targetSelectId).value = res.name;
      else {
        state.currentFolderFilter = res.name;
        loadHistory();
      }
      toast(`已创建文件夹 output/${res.name}`, "ok");
    } catch (e) {
      toast(`创建失败：${e.message}`, "err");
    }
  }

  $("t2iNewFolderBtn").addEventListener("click", () => promptCreateFolder("t2iFolder"));
  $("inpNewFolderBtn").addEventListener("click", () => promptCreateFolder("inpFolder"));
  $("histNewFolderBtn").addEventListener("click", () => promptCreateFolder(null));

  // ---- Models, Recipes & LoRAs ----
  function getModelObj(name) {
    return (state.catalog?.models || []).find((m) => m.name === name) || null;
  }

  async function loadModels() {
    const cat = await api("/api/models");
    state.catalog = cat;

    // Populate model selects grouped by family
    const groupLabels = {
      anima: "Anima 系列（推荐）",
      krea2: "Krea-2 系列（GPT-Image-2 混搭）",
      moss: "MOSS-Image 系列",
      sdxl: "SDXL / Illustrious 系列",
    };

    for (const selId of ["t2iModel", "inpModel"]) {
      const sel = $(selId);
      sel.innerHTML = "";
      const groups = {};
      cat.models.forEach((m) => {
        (groups[m.family] = groups[m.family] || []).push(m);
      });
      Object.entries(groups).forEach(([fam, list]) => {
        const og = document.createElement("optgroup");
        og.label = groupLabels[fam] || fam;
        list.forEach((m) => {
          const opt = document.createElement("option");
          opt.value = m.name;
          opt.textContent = m.display_name || m.name;
          og.appendChild(opt);
        });
        sel.appendChild(og);
      });
      if (cat.models.some((m) => m.name === cat.default_model)) {
        sel.value = cat.default_model;
      }
    }

    // Upscalers
    const upSel = $("histUpscaleModel");
    upSel.innerHTML = "";
    (cat.upscale_models || []).forEach((u) => {
      const opt = document.createElement("option");
      opt.value = u;
      opt.textContent = `放大: ${u.replace(/\.(pth|safetensors)$/i, "")}`;
      upSel.appendChild(opt);
    });
    if (cat.default_upscale_model) upSel.value = cat.default_upscale_model;

    renderRecipes();
    renderInpaintPresets();
    onT2iModelChange();
    onInpModelChange();
    // Apply default Anima Turbo recipe so aesthetic boost LoRA is ready
    if (cat.style_recipes?.length) applyRecipe(cat.style_recipes[0], false);
  }

  function renderRecipes() {
    const grid = $("recipeGrid");
    grid.innerHTML = "";
    (state.catalog?.style_recipes || []).forEach((r) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "recipe-btn" + (state.activeRecipeId === r.id ? " active" : "");
      btn.innerHTML = `<strong>${escapeHtml(r.name)}</strong><span>${escapeHtml(r.desc)}</span>`;
      btn.addEventListener("click", () => applyRecipe(r, true));
      grid.appendChild(btn);
    });
  }

  function applyRecipe(recipe, notify = true) {
    state.activeRecipeId = recipe.id;
    renderRecipes();
    if (getModelObj(recipe.model)) {
      $("t2iModel").value = recipe.model;
      onT2iModelChange(true);
    }
    if (recipe.steps) $("t2iSteps").value = recipe.steps;
    if (recipe.cfg) $("t2iCfg").value = recipe.cfg;
    if (recipe.sampler) $("t2iSampler").value = recipe.sampler;
    if (recipe.scheduler) $("t2iScheduler").value = recipe.scheduler;
    if (recipe.width) $("t2iWidth").value = recipe.width;
    if (recipe.height) $("t2iHeight").value = recipe.height;

    // Match recipe LoRAs to available list
    state.t2iLoras = [];
    const avail = state.catalog?.loras || [];
    (recipe.loras || []).forEach((rl) => {
      const base = rl.name.replace(/\//g, "\\").split("\\").pop().toLowerCase();
      const found = avail.find((a) => a.name.replace(/\//g, "\\").split("\\").pop().toLowerCase() === base);
      if (found) state.t2iLoras.push({ name: found.name, weight: rl.weight });
    });
    renderLoraList("t2i");
    renderTriggerChips();
    if (notify) toast(`已切换画风配方：${recipe.name}`, "ok", 2200);
  }

  function onT2iModelChange(keepLoras = false) {
    const m = getModelObj($("t2iModel").value);
    if (!m) return;
    $("t2iModelNote").textContent = m.note || "";
    $("t2iSteps").value = m.steps;
    $("t2iCfg").value = m.cfg;
    if (m.sampler) $("t2iSampler").value = m.sampler;
    if (m.scheduler) $("t2iScheduler").value = m.scheduler;
    if (!keepLoras) {
      state.t2iLoras = state.t2iLoras.filter((l) => {
        const meta = (state.catalog?.loras || []).find((x) => x.name === l.name);
        return !meta || meta.family === m.family || $("t2iShowAllLoras").checked;
      });
    }
    renderLoraList("t2i");
    renderTriggerChips();
  }

  function onInpModelChange() {
    const m = getModelObj($("inpModel").value);
    if (!m) return;
    $("inpSteps").value = Math.max(8, m.steps);
    $("inpCfg").value = m.cfg;
    const hint = $("inpEngineHint");
    if (m.family === "anima" && state.catalog?.lllite_available) {
      hint.textContent = `✅ 将启用 Anima-LLLite 专用局部重绘 (${state.catalog.lllite_inpaint})`;
    } else if (m.family === "anima") {
      hint.textContent = "使用内置 Differential Diffusion 局部重绘";
    } else {
      hint.textContent = `使用内置 Differential Diffusion 局部重绘（${m.family.toUpperCase()}）`;
    }
    renderLoraList("inp");
  }

  $("t2iModel").addEventListener("change", () => {
    state.activeRecipeId = null;
    renderRecipes();
    onT2iModelChange(false);
  });
  $("inpModel").addEventListener("change", onInpModelChange);
  $("t2iShowAllLoras").addEventListener("change", () => renderLoraList("t2i"));

  function getFilteredLoras(target) {
    const m = getModelObj($(target === "t2i" ? "t2iModel" : "inpModel").value);
    const all = state.catalog?.loras || [];
    if (!m || (target === "t2i" && $("t2iShowAllLoras").checked)) return all;
    const compat = all.filter((l) => l.family === m.family);
    return compat.length ? compat : all;
  }

  function renderLoraList(target) {
    const listEl = $(target === "t2i" ? "t2iLoraList" : "inpLoraList");
    const arr = target === "t2i" ? state.t2iLoras : state.inpLoras;
    const options = getFilteredLoras(target);
    listEl.innerHTML = "";
    arr.forEach((item, idx) => {
      const row = document.createElement("div");
      row.className = "lora-row";

      const sel = document.createElement("select");
      options.forEach((optItem) => {
        const o = document.createElement("option");
        o.value = optItem.name;
        o.textContent = `[${optItem.family}] ${optItem.display_name}`;
        sel.appendChild(o);
      });
      if (!options.some((o) => o.name === item.name)) {
        const o = document.createElement("option");
        o.value = item.name;
        o.textContent = item.name;
        sel.appendChild(o);
      }
      sel.value = item.name;
      sel.addEventListener("change", () => {
        item.name = sel.value;
        const found = (state.catalog?.loras || []).find((x) => x.name === item.name);
        if (found) {
          item.weight = found.default_weight;
          slider.value = item.weight;
          valEl.textContent = Number(item.weight).toFixed(2);
        }
        if (target === "t2i") renderTriggerChips();
      });

      const slider = document.createElement("input");
      slider.type = "range";
      slider.min = "0";
      slider.max = "1.5";
      slider.step = "0.05";
      slider.value = item.weight;

      const valEl = document.createElement("span");
      valEl.className = "lora-weight-val";
      valEl.textContent = Number(item.weight).toFixed(2);

      slider.addEventListener("input", () => {
        item.weight = parseFloat(slider.value);
        valEl.textContent = item.weight.toFixed(2);
      });

      const del = document.createElement("button");
      del.type = "button";
      del.className = "icon-remove";
      del.textContent = "×";
      del.addEventListener("click", () => {
        arr.splice(idx, 1);
        renderLoraList(target);
        if (target === "t2i") renderTriggerChips();
      });

      row.append(sel, slider, valEl, del);
      listEl.appendChild(row);
    });
  }

  function addLora(target) {
    const arr = target === "t2i" ? state.t2iLoras : state.inpLoras;
    const opts = getFilteredLoras(target);
    if (!opts.length) {
      toast("当前没有可用的 LoRA 文件", "err");
      return;
    }
    const pick = opts.find((o) => !arr.some((a) => a.name === o.name)) || opts[0];
    arr.push({ name: pick.name, weight: pick.default_weight ?? 0.75 });
    renderLoraList(target);
    if (target === "t2i") renderTriggerChips();
  }

  $("t2iAddLoraBtn").addEventListener("click", () => addLora("t2i"));
  $("inpAddLoraBtn").addEventListener("click", () => addLora("inp"));

  function renderTriggerChips() {
    const row = $("t2iTriggerRow");
    row.innerHTML = "";
    const triggers = new Set();
    state.t2iLoras.forEach((l) => {
      const meta = (state.catalog?.loras || []).find((x) => x.name === l.name);
      (meta?.triggers || []).forEach((t) => triggers.add(t));
    });
    triggers.forEach((trig) => {
      const c = document.createElement("button");
      c.type = "button";
      c.className = "chip trigger";
      c.textContent = `+ 触发词: ${trig}`;
      c.addEventListener("click", () => {
        const cur = $("t2iPrompt").value.trim();
        if (!cur.toLowerCase().includes(trig.toLowerCase())) {
          $("t2iPrompt").value = cur ? `${trig}, ${cur}` : trig;
          toast(`已加入触发词：${trig}`, "ok", 1800);
        }
      });
      row.appendChild(c);
    });
  }

  // Resolution chips
  document.querySelectorAll("#resPresetChips .chip").forEach((c) => {
    c.addEventListener("click", () => {
      $("t2iWidth").value = c.dataset.w;
      $("t2iHeight").value = c.dataset.h;
    });
  });

  // ---- Generate txt2img ----
  $("t2iGenerateBtn").addEventListener("click", async () => {
    const promptText = $("t2iPrompt").value.trim();
    if (!promptText) {
      toast("请先输入正向提示词", "err");
      return;
    }
    setBusy(true);
    updateProgress("正在提交任务…", 2);
    try {
      const payload = {
        model: $("t2iModel").value,
        prompt: promptText,
        negative: $("t2iNegative").value.trim(),
        use_quality_tags: $("t2iQuality").checked,
        loras: state.t2iLoras,
        width: parseInt($("t2iWidth").value, 10) || 832,
        height: parseInt($("t2iHeight").value, 10) || 1216,
        steps: parseInt($("t2iSteps").value, 10) || 10,
        cfg: parseFloat($("t2iCfg").value) || 1.2,
        sampler: $("t2iSampler").value,
        scheduler: $("t2iScheduler").value,
        seed: parseInt($("t2iSeed").value, 10),
        batch_size: parseInt($("t2iBatch").value, 10) || 1,
        folder: $("t2iFolder").value || "default",
        client_id: clientId,
      };
      const res = await api("/api/generate", { method: "POST", body: JSON.stringify(payload) });
      if (res.prompt_id) state.pendingTasks[res.prompt_id] = { mode: "txt2img", folder: payload.folder };
    } catch (e) {
      hideProgress();
      toast(`提交失败：${e.message}`, "err", 5000);
    }
  });

  function renderT2iResults(images, append = false) {
    $("t2iStageEmpty").classList.add("hidden");
    const gallery = $("t2iResultGallery");
    if (!append) gallery.innerHTML = "";
    images.forEach((im) => {
      const card = document.createElement("div");
      card.className = "result-item";
      const img = document.createElement("img");
      img.src = im.url + "?t=" + Date.now();
      img.alt = im.filename;
      img.addEventListener("click", () => openLightbox(im));

      const act = document.createElement("div");
      act.className = "result-actions";

      const info = document.createElement("span");
      info.className = "result-info";
      info.textContent = `${im.folder}/${im.filename} · ${im.meta?.width || "?"}×${im.meta?.height || "?"}`;

      const btns = document.createElement("div");
      btns.className = "inline-actions";

      const bInp = document.createElement("button");
      bInp.type = "button";
      bInp.className = "btn btn-primary btn-xs";
      bInp.textContent = "🖌️ 局部重绘";
      bInp.addEventListener("click", () => sendToInpaint(im));

      const bUp2 = document.createElement("button");
      bUp2.type = "button";
      bUp2.className = "btn btn-secondary btn-xs";
      bUp2.textContent = "🔍 2x";
      bUp2.addEventListener("click", () => triggerUpscale(im, 2));

      const bUp4 = document.createElement("button");
      bUp4.type = "button";
      bUp4.className = "btn btn-secondary btn-xs";
      bUp4.textContent = "🔍 4x";
      bUp4.addEventListener("click", () => triggerUpscale(im, 4));

      const bDl = document.createElement("a");
      bDl.className = "btn btn-ghost btn-xs";
      bDl.href = im.download_url;
      bDl.download = im.filename;
      bDl.textContent = "⬇ 下载";

      btns.append(bInp, bUp2, bUp4, bDl);
      act.append(info, btns);
      card.append(img, act);
      gallery.prepend(card);
    });
  }

  // Cancel button
  $("cancelBtn").addEventListener("click", async () => {
    try {
      await api("/api/interrupt", { method: "POST" });
      toast("已发送停止指令", "info");
    } catch {}
  });

  // ---- Inpaint Presets ----
  function renderInpaintPresets() {
    const grid = $("inpPresetGrid");
    grid.innerHTML = "";
    (state.catalog?.inpaint_presets || []).forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "preset-btn" + (state.activeInpaintPreset === p.id ? " active" : "");
      btn.textContent = `${p.icon} ${p.label}`;
      btn.addEventListener("click", () => applyInpaintPreset(p.id));
      grid.appendChild(btn);
    });
    applyInpaintPreset(state.activeInpaintPreset, true);
  }

  function applyInpaintPreset(presetId, silent = false) {
    state.activeInpaintPreset = presetId;
    const preset = (state.catalog?.inpaint_presets || []).find((p) => p.id === presetId);
    if (!preset) return;
    document.querySelectorAll(".preset-btn").forEach((b) => {
      b.classList.toggle("active", b.textContent.includes(preset.label));
    });
    $("inpDenoise").value = preset.denoise;
    $("inpGrow").value = preset.grow_mask_by;
    $("inpFeather").value = preset.feather;
    $("inpLlliteStr").value = preset.lllite_strength;
    $("inpLlliteEnd").value = preset.lllite_end;
    $("inpPresetDesc").textContent =
      `${preset.desc}｜推荐参数：Denoise ${preset.denoise} · 外扩 ${preset.grow_mask_by}px · 羽化 ${preset.feather}px · LLLite ${preset.lllite_strength}`;
    const exBtn = $("inpUseExampleBtn");
    if (preset.example) {
      exBtn.classList.remove("hidden");
      exBtn.textContent = `插入示例提示词：${preset.example}`;
      exBtn.onclick = () => {
        $("inpPrompt").value = preset.example;
      };
    } else {
      exBtn.classList.add("hidden");
    }
    if (!silent) toast(`已切换重绘预设：${preset.label}`, "ok", 1800);
  }

  // ---- Inpaint Canvas ----
  const baseCanvas = $("inpBaseCanvas");
  const maskCanvas = $("inpMaskCanvas");
  const baseCtx = baseCanvas.getContext("2d");
  const maskCtx = maskCanvas.getContext("2d");

  function loadImageIntoCanvas(src, sourceObj) {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      baseCanvas.width = img.naturalWidth;
      baseCanvas.height = img.naturalHeight;
      maskCanvas.width = img.naturalWidth;
      maskCanvas.height = img.naturalHeight;
      baseCtx.clearRect(0, 0, baseCanvas.width, baseCanvas.height);
      baseCtx.drawImage(img, 0, 0);
      maskCtx.clearRect(0, 0, maskCanvas.width, maskCanvas.height);
      state.inpUndoStack = [];
      state.inpSource = sourceObj;
      state.inpHasImage = true;
      $("inpEmptyHint").classList.add("hidden");
      $("inpCanvasStack").classList.remove("hidden");
    };
    img.onerror = () => toast("图片加载失败", "err");
    img.src = src;
  }

  $("inpFileInput").addEventListener("change", (ev) => {
    const f = ev.target.files?.[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = () => {
      loadImageIntoCanvas(reader.result, { type: "data", dataUrl: reader.result });
      $("inpResultSection").classList.add("hidden");
    };
    reader.readAsDataURL(f);
    ev.target.value = "";
  });

  function sendToInpaint(item) {
    switchTab("inpaint");
    loadImageIntoCanvas(item.url + "?t=" + Date.now(), {
      type: "history",
      folder: item.folder,
      filename: item.filename,
      url: item.url,
    });
    $("inpResultSection").classList.add("hidden");
    toast(`已发送到局部重绘：${item.folder}/${item.filename}`, "ok", 2200);
  }

  $("inpBrushSize").addEventListener("input", () => {
    $("inpBrushVal").textContent = $("inpBrushSize").value;
  });

  $("inpDrawBtn").addEventListener("click", () => {
    state.inpTool = "draw";
    $("inpDrawBtn").classList.add("active");
    $("inpEraseBtn").classList.remove("active");
  });
  $("inpEraseBtn").addEventListener("click", () => {
    state.inpTool = "erase";
    $("inpEraseBtn").classList.add("active");
    $("inpDrawBtn").classList.remove("active");
  });

  function pushUndo() {
    if (!state.inpHasImage) return;
    if (state.inpUndoStack.length >= 15) state.inpUndoStack.shift();
    state.inpUndoStack.push(maskCtx.getImageData(0, 0, maskCanvas.width, maskCanvas.height));
  }

  $("inpUndoBtn").addEventListener("click", () => {
    const snap = state.inpUndoStack.pop();
    if (snap) maskCtx.putImageData(snap, 0, 0);
  });

  $("inpClearBtn").addEventListener("click", () => {
    if (!state.inpHasImage) return;
    pushUndo();
    maskCtx.clearRect(0, 0, maskCanvas.width, maskCanvas.height);
  });

  $("inpInvertBtn").addEventListener("click", () => {
    if (!state.inpHasImage) return;
    pushUndo();
    const imgData = maskCtx.getImageData(0, 0, maskCanvas.width, maskCanvas.height);
    const d = imgData.data;
    for (let i = 0; i < d.length; i += 4) {
      const painted = d[i + 3] > 30;
      if (painted) {
        d[i + 3] = 0;
      } else {
        d[i] = 255; d[i + 1] = 45; d[i + 2] = 85; d[i + 3] = 255;
      }
    }
    maskCtx.putImageData(imgData, 0, 0);
  });

  function canvasPt(ev) {
    const rect = maskCanvas.getBoundingClientRect();
    const scaleX = maskCanvas.width / rect.width;
    const scaleY = maskCanvas.height / rect.height;
    return { x: (ev.clientX - rect.left) * scaleX, y: (ev.clientY - rect.top) * scaleY };
  }

  function strokeTo(pt) {
    const rect = maskCanvas.getBoundingClientRect();
    const brushScale = maskCanvas.width / Math.max(1, rect.width);
    const r = parseFloat($("inpBrushSize").value) * brushScale;
    maskCtx.save();
    maskCtx.lineCap = "round";
    maskCtx.lineJoin = "round";
    maskCtx.lineWidth = r;
    if (state.inpTool === "erase") {
      maskCtx.globalCompositeOperation = "destination-out";
      maskCtx.strokeStyle = "rgba(0,0,0,1)";
    } else {
      maskCtx.globalCompositeOperation = "source-over";
      maskCtx.strokeStyle = "#ff2d55";
    }
    maskCtx.beginPath();
    const prev = state.inpLastPt || pt;
    maskCtx.moveTo(prev.x, prev.y);
    maskCtx.lineTo(pt.x, pt.y);
    maskCtx.stroke();
    maskCtx.restore();
    state.inpLastPt = pt;
  }

  maskCanvas.addEventListener("pointerdown", (ev) => {
    if (!state.inpHasImage) return;
    ev.preventDefault();
    maskCanvas.setPointerCapture(ev.pointerId);
    pushUndo();
    state.inpDrawing = true;
    state.inpLastPt = canvasPt(ev);
    strokeTo(state.inpLastPt);
  });
  maskCanvas.addEventListener("pointermove", (ev) => {
    if (!state.inpDrawing) return;
    ev.preventDefault();
    strokeTo(canvasPt(ev));
  });
  const endDraw = () => {
    state.inpDrawing = false;
    state.inpLastPt = null;
  };
  maskCanvas.addEventListener("pointerup", endDraw);
  maskCanvas.addEventListener("pointercancel", endDraw);

  function exportBinaryMaskDataUrl() {
    const w = maskCanvas.width;
    const h = maskCanvas.height;
    const src = maskCtx.getImageData(0, 0, w, h).data;
    const off = document.createElement("canvas");
    off.width = w;
    off.height = h;
    const ctx = off.getContext("2d");
    const out = ctx.createImageData(w, h);
    let paintedCount = 0;
    for (let i = 0; i < src.length; i += 4) {
      const isMask = src[i + 3] > 30;
      const v = isMask ? 255 : 0;
      if (isMask) paintedCount++;
      out.data[i] = v;
      out.data[i + 1] = v;
      out.data[i + 2] = v;
      out.data[i + 3] = 255;
    }
    ctx.putImageData(out, 0, 0);
    return { dataUrl: off.toDataURL("image/png"), paintedCount };
  }

  $("inpRunBtn").addEventListener("click", async () => {
    if (!state.inpHasImage || !state.inpSource) {
      toast("请先上传或从历史发送一张底图", "err");
      return;
    }
    const { dataUrl: maskData, paintedCount } = exportBinaryMaskDataUrl();
    if (paintedCount < 10) {
      toast("请先在底图上涂抹需要重绘的区域（红色遮罩）", "err");
      return;
    }
    setBusy(true);
    updateProgress("正在上传底图与遮罩…", 3);
    try {
      const payload = {
        model: $("inpModel").value,
        preset: state.activeInpaintPreset,
        prompt: $("inpPrompt").value.trim(),
        negative: $("inpNegative").value.trim(),
        use_quality_tags: $("inpQuality").checked,
        loras: state.inpLoras,
        denoise: parseFloat($("inpDenoise").value),
        grow_mask_by: parseInt($("inpGrow").value, 10),
        feather: parseInt($("inpFeather").value, 10),
        lllite_strength: parseFloat($("inpLlliteStr").value),
        lllite_end: parseFloat($("inpLlliteEnd").value),
        steps: parseInt($("inpSteps").value, 10),
        cfg: parseFloat($("inpCfg").value),
        seed: parseInt($("inpSeed").value, 10),
        folder: $("inpFolder").value || "default",
        mask_data: maskData,
        client_id: clientId,
      };
      if (state.inpSource.type === "history") {
        payload.source_folder = state.inpSource.folder;
        payload.source_filename = state.inpSource.filename;
      } else {
        payload.image_data = state.inpSource.dataUrl;
      }
      const res = await api("/api/inpaint", { method: "POST", body: JSON.stringify(payload) });
      if (res.prompt_id) state.pendingTasks[res.prompt_id] = { mode: "inpaint", folder: payload.folder };
    } catch (e) {
      hideProgress();
      toast(`提交失败：${e.message}`, "err", 5000);
    }
  });

  // Before/After compare slider
  $("inpCompareSlider").addEventListener("input", () => {
    const val = $("inpCompareSlider").value;
    $("inpAfterWrap").style.clipPath = `inset(0 0 0 ${val}%)`;
  });
  $("inpUseResultBtn").addEventListener("click", () => {
    if (state.inpLastResult) sendToInpaint(state.inpLastResult);
  });
  $("inpUpscaleResultBtn").addEventListener("click", () => {
    if (state.inpLastResult) triggerUpscale(state.inpLastResult, 2);
  });

  // ---- Upscale ----
  async function triggerUpscale(item, scale = 2) {
    const upModel = $("histUpscaleModel").value || state.catalog?.default_upscale_model;
    const folder = item.folder || $("t2iFolder").value || "default";
    toast(`正在提交 ${scale}x 高清放大…`, "info");
    try {
      const res = await api("/api/upscale", {
        method: "POST",
        body: JSON.stringify({
          source_folder: item.folder,
          source_filename: item.filename,
          scale,
          upscale_model: upModel,
          folder,
          client_id: clientId,
        }),
      });
      if (res.prompt_id) state.pendingTasks[res.prompt_id] = { mode: "upscale", folder };
    } catch (e) {
      toast(`放大失败：${e.message}`, "err", 5000);
    }
  }

  // ---- History ----
  function renderHistoryFolderTabs() {
    const wrap = $("histFolderTabs");
    wrap.innerHTML = "";
    const allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.className = "chip" + (state.currentFolderFilter === "" ? " active" : "");
    const total = state.folders.reduce((s, f) => s + f.count, 0);
    allBtn.textContent = `全部 (${total})`;
    allBtn.addEventListener("click", () => {
      state.currentFolderFilter = "";
      loadHistory();
    });
    wrap.appendChild(allBtn);

    state.folders.forEach((f) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip" + (state.currentFolderFilter === f.name ? " active" : "");
      b.textContent = `${f.name} (${f.count})`;
      b.addEventListener("click", () => {
        state.currentFolderFilter = f.name;
        loadHistory();
      });
      wrap.appendChild(b);
    });
  }

  async function loadHistory() {
    const q = state.currentFolderFilter ? `?folder=${encodeURIComponent(state.currentFolderFilter)}` : "";
    try {
      const res = await api(`/api/history${q}`);
      state.folders = res.folders || state.folders;
      renderHistoryFolderTabs();
      const grid = $("historyGrid");
      grid.innerHTML = "";
      const items = res.items || [];
      $("histEmpty").classList.toggle("hidden", items.length > 0);
      items.forEach((it) => {
        const card = document.createElement("div");
        card.className = "hist-card";
        card.addEventListener("click", () => openLightbox(it));
        const d = new Date(it.mtime * 1000);
        const timeStr = `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
        card.innerHTML = `
          <div class="hist-thumb">
            <img loading="lazy" src="${it.url}" alt="${escapeHtml(it.filename)}" />
            <span class="hist-badge">${escapeHtml(it.folder)}</span>
          </div>
          <div class="hist-meta">
            <span>${it.width || "?"}×${it.height || "?"}</span>
            <span>${timeStr}</span>
          </div>
        `;
        grid.appendChild(card);
      });
    } catch (e) {
      toast(`加载历史失败：${e.message}`, "err");
    }
  }

  $("histRefreshBtn").addEventListener("click", loadHistory);

  // ---- Lightbox ----
  function openLightbox(item) {
    state.lbItem = item;
    $("lbImg").src = item.url;
    $("lbTitle").textContent = `${item.folder} / ${item.filename}`;
    $("lbDownloadBtn").href = item.download_url;
    $("lbDownloadBtn").download = item.filename;
    const m = item.meta || {};
    const rows = [];
    if (m.mode) rows.push(`<div><strong>模式：</strong>${escapeHtml(m.preset_label || m.mode)}</div>`);
    if (m.model) rows.push(`<div><strong>模型：</strong>${escapeHtml(m.model)}</div>`);
    if (item.width || m.width) rows.push(`<div><strong>尺寸：</strong>${item.width || m.width}×${item.height || m.height}</div>`);
    if (m.steps) rows.push(`<div><strong>参数：</strong>${m.steps} 步 / CFG ${m.cfg} / Seed ${m.seed}</div>`);
    if (m.loras?.length) {
      rows.push(`<div><strong>LoRA：</strong>${escapeHtml(m.loras.map((l) => `${l.name.split("\\").pop()}(${l.weight})`).join(", "))}</div>`);
    }
    if (m.prompt) rows.push(`<div><strong>提示词：</strong>${escapeHtml(m.prompt)}</div>`);
    $("lbMeta").innerHTML = rows.join("") || "<div>暂无生成元数据</div>";
    $("lightboxModal").classList.remove("hidden");
  }

  function closeLightbox() {
    $("lightboxModal").classList.add("hidden");
    state.lbItem = null;
  }

  $("lightboxCloseBtn").addEventListener("click", closeLightbox);
  $("lightboxCloseBg").addEventListener("click", closeLightbox);

  $("lbToInpaintBtn").addEventListener("click", () => {
    const it = state.lbItem;
    closeLightbox();
    if (it) sendToInpaint(it);
  });
  $("lbUpscale2Btn").addEventListener("click", () => {
    const it = state.lbItem;
    closeLightbox();
    if (it) triggerUpscale(it, 2);
  });
  $("lbUpscale4Btn").addEventListener("click", () => {
    const it = state.lbItem;
    closeLightbox();
    if (it) triggerUpscale(it, 4);
  });
  $("lbReuseBtn").addEventListener("click", () => {
    const it = state.lbItem;
    closeLightbox();
    if (!it?.meta) return;
    const m = it.meta;
    switchTab("txt2img");
    if (m.model && getModelObj(m.model)) {
      $("t2iModel").value = m.model;
      onT2iModelChange(true);
    }
    if (m.prompt) $("t2iPrompt").value = m.prompt;
    if (m.steps) $("t2iSteps").value = m.steps;
    if (m.cfg) $("t2iCfg").value = m.cfg;
    if (m.seed != null) $("t2iSeed").value = m.seed;
    if (m.width) $("t2iWidth").value = m.width;
    if (m.height) $("t2iHeight").value = m.height;
    if (Array.isArray(m.loras)) {
      state.t2iLoras = m.loras.map((l) => ({ ...l }));
      renderLoraList("t2i");
      renderTriggerChips();
    }
    toast("已复用该图片的提示词与参数", "ok", 2000);
  });
  $("lbDeleteBtn").addEventListener("click", async () => {
    const it = state.lbItem;
    if (!it) return;
    if (!confirm(`确定删除 ${it.folder}/${it.filename} ？`)) return;
    try {
      await api(`/api/image/${encodeURIComponent(it.folder)}/${encodeURIComponent(it.filename)}`, {
        method: "DELETE",
      });
      closeLightbox();
      loadHistory();
      toast("图片已删除", "ok");
    } catch (e) {
      toast(`删除失败：${e.message}`, "err");
    }
  });

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ---- Init ----
  (async function init() {
    await Promise.all([loadFolders(), loadModels(), refreshStatus()]);
    connectWS();
    setInterval(refreshStatus, 5000);
  })();
})();
