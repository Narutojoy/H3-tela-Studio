(() => {
  const $ = (id) => document.getElementById(id);
  const tokenKey = "h3tela-mobile-session-token";
  let token = sessionStorage.getItem(tokenKey) || "";
  const pairingToken = new URLSearchParams(location.hash.slice(1)).get("token");
  if (pairingToken) {
    token = pairingToken;
    sessionStorage.setItem(tokenKey, token);
    history.replaceState(null, "", location.pathname + location.search);
  }
  let timer = null;
  let deferredInstallPrompt = null;
  let historyLimit = 8;
  let historyFilter = "all";
  let jobEngineReady = false;
  let jobCapabilities = { inpaint: false, controlnet: false, latent: false, pixel: false, dial: false, audioWindow: false, refmods: false, referenceImageOptions: false, faceTools: false, sigmaShift: false, remake: false };
  const MODEL_CATEGORY_OPEN_KEY = "h3tela-mobile-model-category-open-v1";
  const modelCategoryOpenState = new Map();
  try {
    const savedModelCategoryState = JSON.parse(localStorage.getItem(MODEL_CATEGORY_OPEN_KEY) || "{}");
    if (savedModelCategoryState && typeof savedModelCategoryState === "object" && !Array.isArray(savedModelCategoryState)) {
      Object.entries(savedModelCategoryState).forEach(([category, isOpen]) => {
        if (typeof isOpen === "boolean") modelCategoryOpenState.set(category, isOpen);
      });
    }
  } catch (_) {}
  function saveModelCategoryOpenState() {
    try {
      localStorage.setItem(MODEL_CATEGORY_OPEN_KEY, JSON.stringify(Object.fromEntries(modelCategoryOpenState)));
    } catch (_) {}
  }
  let lastAssetSignature = null;

  const MOBILE_TEMPLATES = {
    t2v: [
      ["对镜口播", "一位［人物描述］坐在［场景］里，面对镜头自然地说：<d>[Chinese] ［台词］</d>。表情随语气自然变化，镜头稳定，保留真实室内环境声。"],
      ["电影空镜", "［场景描述］，［时间与天气］，［光线氛围］。镜头缓慢推进，画面构图简洁，细节丰富，只有自然环境声。"],
      ["人物动作", "［人物］在［场景］中先［动作一］，接着［动作二］，最后［动作三］。镜头［运镜方式］，动作连贯，身体结构稳定。"],
      ["多段台词", "［人物］看向镜头说：<d>[Chinese] ［第一句台词］</d>。短暂停顿后继续说：<d>[Chinese] ［第二句台词］</d>。"]
    ],
    fl: [
      ["平滑过渡", "镜头从首帧平稳过渡到尾帧，［主体动作］，人物动作自然连贯，光线和色调保持一致，真实画质。"],
      ["无缝循环", "画面发生轻微而连续的运动：［循环动作］，最后自然回到起始姿态，首尾帧无缝衔接。"],
      ["图生视频", "［主体］在画面中［动作］，镜头［运镜］，环境中的光线和物体保持稳定，动作自然流畅。"]
    ],
    ref: [
      ["人物替换 · 自动扩写", "把 <Video 1> 里的人换成 <Picture 1> 里的人，保留原视频的动作、表情、镜头运动和光线，真实画质，皮肤有自然纹理。"],
      ["人物替换 · 六段式手动填写", "subject_definitions:\n<Subject 1> 是 <Picture 1> 中的目标人物：脸、五官、［发型］、身材比例、［上衣］、［下装］和［配饰］全部按 <Picture 1>。\n<Subject 2> 是 <Video 1> 中原人物完整的身体动作和面部表演，由 <Subject 1> 完成。\n<Audio 1> 是 <Video 1> 的同步原声。\n\nsummary:\n[video editing + audio reuse] 把 <Video 1> 里的主要人物换成 <Subject 1>，动作和表情跟随原片，场景和镜头保留原片。\n\nretention_analysis:\n<Subject 1>: fully_preserved - 长相、脸型、发型、身材、服装和配饰全部来自 <Picture 1>。\n<Video 1>: weak_reference - 场景、其他人物、道具、光线、色调、机位、景别、运镜和节奏。\n<Subject 2>: attribute_transfer - 原片的动作、姿势、表情、视线和嘴型由 <Subject 1> 完成。\n<Audio 1>: partially_copy - 原片的声音。\n\ndetailed_description:\n[Shot 1] 从第一帧起，<Video 1> 里的主要人物就是 <Subject 1>，从头到脚都按 <Picture 1>。原人物的脸、发型、服装和配饰全部替换。动作、表情、视线和嘴型逐刻跟随原片，转头和换角度时保持 <Subject 1> 的身份一致。\n\noverall_soundscape:\n<Audio 1> 的原声。\n\nnon_diegetic_music:\n<Audio 1> 里的配乐，保持原片时间。"],
      ["动作迁移", "<Picture 1> 里的人在［场景］中，完整做出 <Video 1> 里的动作，镜头跟随人物，表情自然变化，真实画质。"],
      ["多图参考", "<Picture 1> 是人物全身，<Picture 2> 是脸部特写。把 <Video 1> 里的人换成这个人，五官以 <Picture 2> 为准，保留动作和光线。"]
    ]
  };
  const LOOK_GROUPS = [
    { title: "人物外观特征", fields: [
      ["who","人物类型",["女人","男人","女孩","男孩","猫","狗","机器人"]],
      ["hair","发型",["长直发","长卷发","短发","波波头","齐刘海","高马尾","双马尾","丸子头"]],
      ["hairColor","发色",["黑色","深棕色","浅棕色","金色","银白色","红色","粉色","蓝色"]],
      ["top","上衣",["白色T恤","衬衫","针织开衫","毛衣","卫衣","西装外套","夹克"]],
      ["bottom","下装",["牛仔裤","长裤","短裤","短裙","百褶裙","长裙"]],
      ["acc","配饰",["眼镜","墨镜","帽子","耳环","项链","发夹","蝴蝶结","围巾"]],
      ["other","其他特征",["运动鞋","高跟鞋","靴子","过膝袜","白皙皮肤","身材高挑"]]
    ]},
    { title: "场景与环境特征", fields: [
      ["place","地点",["卧室","客厅","办公室","教室","咖啡馆","医院病房","街道","公园","海边","森林","舞台"]],
      ["time","时间",["清晨","白天","黄昏","夜晚"]],
      ["weather","天气",["晴天","阴天","下雨","下雪","起雾"]],
      ["light","光线",["自然光","柔和窗光","暖色灯光","冷色灯光","霓虹灯","逆光"]],
      ["mood","氛围",["温馨","明亮清新","安静","热闹","梦幻","冷峻","复古","赛博朋克"]],
      ["envOther","环境补充",[]]
    ]}
  ];
  function readThemePreference() {
    let mode = "system";
    try { mode = localStorage.getItem("h3tela-mobile-theme") || "system"; } catch (_) {}
    if (!["system","light","dark"].includes(mode)) mode = "system";
    document.documentElement.dataset.theme = mode;
    const label = mode === "system" ? "跟随系统" : mode === "light" ? "浅色" : "深色";
    const button = $("theme-toggle");
    if (button) { button.textContent = "外观：" + label; button.setAttribute("aria-label", "当前外观：" + label + "，点击切换"); }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = mode === "light" ? "#f3f5f9" : mode === "dark" ? "#10141c" : (window.matchMedia("(prefers-color-scheme: dark)").matches ? "#10141c" : "#f3f5f9");
  }
  function cycleTheme() {
    let mode = document.documentElement.dataset.theme || "system";
    mode = mode === "system" ? "light" : mode === "light" ? "dark" : "system";
    try { localStorage.setItem("h3tela-mobile-theme", mode); } catch (_) {}
    readThemePreference();
  }
  function renderPromptTemplates() {
    const mode = $("job-mode").value;
    const select = $("job-template");
    if (!select) return;
    const saved = select.value;
    select.replaceChildren(new Option("选择一个内置模板…", ""));
    (MOBILE_TEMPLATES[mode] || []).forEach((item, index) => {
      select.append(new Option(item[0], "builtin:" + index));
    });
    let custom = {};
    try { custom = JSON.parse(localStorage.getItem("h3tela-mobile-templates") || "{}"); } catch (_) {}
    (custom[mode] || []).forEach((item, index) => {
      select.append(new Option("我的模板 · " + item.name, "custom:" + index));
    });
    if (Array.from(select.options).some(option => option.value === saved)) select.value = saved;
    $("job-template-apply").disabled = !select.value;
  }
  function currentLookForRow(row) {
    const look = {};
    row.querySelectorAll("[data-person-look-field]").forEach(input => {
      const value = input.value.trim();
      if (value) look[input.dataset.personLookField] = value;
    });
    const scene = row.querySelector("[data-person-scene]");
    if (scene && scene.checked) look.scene = true;
    return Object.keys(look).length ? look : null;
  }
  function selectedPersonInputs() {
    return Array.from($("job-person-images").querySelectorAll('input[data-asset-group="person"]:checked'));
  }
  function updateReferenceSelectionCounts() {
    const people = selectedPersonInputs().length;
    const personCount = $("job-person-image-count");
    if (personCount) personCount.textContent = "已选 " + people + " 项";
    const videoCount = $("job-reference-video-count");
    if (videoCount) {
      const selected = $("job-reference-video").value;
      videoCount.textContent = selected ? "已选 1 项" : "未选择";
      videoCount.classList.toggle("has-selection", !!selected);
    }
    if (personCount) personCount.classList.toggle("has-selection", people > 0);
  }
  function selectedLooks() {
    return selectedPersonInputs().map(input => currentLookForRow(input.closest(".person-asset-option")));
  }

  // Persist the user's generation form locally on this browser/device.
  const JOB_PREFERENCES_KEY = "h3tela-mobile-job-preferences-v1";
  function jobPreferenceKey(control) {
    if (control.id) return "id:" + control.id;
    const data = control.dataset || {};
    const row = control.closest(".person-asset-option, .video-asset-option, .dial-row");
    const asset = row && row.querySelector('input[data-asset-group]');
    const owner = asset ? asset.value : "";
    for (const key of ["assetGroup","personPromptOnly","personScene","personLookField","videoSize","videoWindows","dialId","dialStrength","dialHold"]) {
      if (data[key] != null) return key + ":" + (owner ? owner + ":" : "") + data[key];
    }
    return "";
  }
  function collectJobPreferences() {
    const values = {};
    document.querySelectorAll('[id^="job-"], #job-person-images input, #job-extra-videos input, #job-audio input, #job-dials input').forEach(control => {
      if (!("value" in control) || control.type === "file" || control.type === "submit" || control.id === "job-submit") return;
      const key = jobPreferenceKey(control);
      if (!key) return;
      values[key] = control.type === "checkbox" || control.type === "radio"
        ? { checked: !!control.checked, value: control.value }
        : { value: control.value };
    });
    return { version: 1, savedAt: Date.now(), values };
  }
  function saveJobPreferences() {
    try { localStorage.setItem(JOB_PREFERENCES_KEY, JSON.stringify(collectJobPreferences())); } catch (_) {}
  }
  function restoreJobPreferences() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(JOB_PREFERENCES_KEY) || "null"); } catch (_) { return; }
    if (!saved || saved.version !== 1 || !saved.values) return;
    document.querySelectorAll('[id^="job-"], #job-person-images input, #job-extra-videos input, #job-audio input, #job-dials input').forEach(control => {
      if (!("value" in control) || control.type === "file" || control.type === "submit" || control.id === "job-submit") return;
      const key = jobPreferenceKey(control);
      const item = key && saved.values[key];
      if (!item) return;
      if (control.type === "checkbox" || control.type === "radio") control.checked = !!item.checked;
      else if (Array.from(control.options || []).length) {
        if (Array.from(control.options).some(option => option.value === item.value)) control.value = item.value;
      } else control.value = item.value == null ? "" : String(item.value);
      control.dispatchEvent(new Event("change", { bubbles: true }));
    });
    document.querySelectorAll(".person-asset-option").forEach(row => {
      const input = row.querySelector('input[data-asset-group="person"]');
      if (input) row.classList.toggle("selected", input.checked);
    });
    const videoSelect = $("job-reference-video");
    if (videoSelect) {
      document.querySelectorAll("#job-reference-video-grid .media-card").forEach(card => {
        const active = card.dataset.assetId === videoSelect.value;
        card.classList.toggle("selected", active);
        card.setAttribute("aria-pressed", active ? "true" : "false");
      });
    }
    updateReferenceSelectionCounts();
  }
  document.addEventListener("input", event => {
    if (event.target && event.target.closest && event.target.closest('[id^="job-"], #job-person-images, #job-extra-videos, #job-audio, #job-dials')) saveJobPreferences();
  });
  document.addEventListener("change", event => {
    if (event.target && event.target.closest && event.target.closest('[id^="job-"], #job-person-images, #job-extra-videos, #job-audio, #job-dials')) saveJobPreferences();
  });

  function text(el, value) { el.textContent = value == null || value === "" ? "—" : String(value); }
  function metricLine(obj) {
    if (!obj || !Object.keys(obj).length) return "暂时没有指标";
    const preferred = ["name", "gpu", "util", "utilization", "mem_used", "mem_total", "memory_used", "memory_total", "temp", "temperature", "driver", "used", "total"];
    const keys = preferred.filter(k => Object.prototype.hasOwnProperty.call(obj, k));
    const chosen = (keys.length ? keys : Object.keys(obj)).slice(0, 4);
    return chosen.map(k => {
      const value = obj[k];
      const label = ({name:"名称",gpu:"GPU",util:"占用",utilization:"利用率",cpu:"CPU 占用",ram_used:"内存已用",ram_total:"内存总量",mem_used:"显存已用",mem_total:"显存总量",memory_used:"内存已用",memory_total:"内存总量",temp:"温度",temperature:"温度",driver:"驱动",used:"已用",total:"总量"})[k] || k;
      let shown = value;
      if (typeof value === "number") {
        shown = Math.round(value * 10) / 10;
        if (["cpu","util","utilization"].includes(k)) shown += "%";
        else if (["ram_used","ram_total","mem_used","mem_total","memory_used","memory_total"].includes(k)) shown += " MB";
        else if (["temp","temperature"].includes(k)) shown += "°C";
      }
      return label + " " + shown;
    }).join(" · ");
  }
  function addRow(parent, title, detail, tag) {
    const row = document.createElement("div");
    row.className = "list-row";
    const main = document.createElement("div");
    const strong = document.createElement("strong");
    strong.textContent = title || "未命名";
    const small = document.createElement("small");
    small.textContent = detail || "";
    main.append(strong, small);
    row.append(main);
    if (tag) {
      const badge = document.createElement("span");
      badge.className = "tag";
      badge.textContent = tag;
      row.append(badge);
    }
    parent.append(row);
    return row;
  }
  function setConnection(state, label) {
    $("connection").className = "pill " + state;
    text($("connection"), label);
  }
  function dateText(value) {
    if (!value) return "";
    let date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleString();
  }
  function render(data) {
    const tela = data.tela || {};
    const gpu = data.gpu || {};
    const current = data.current || {};
    const system = data.system || {};
    text($("tela-state"), tela.state || "未知");
    text($("tela-detail"), tela.error || (tela.checkpoint ? "模型：" + tela.checkpoint : "引擎状态"));
    text($("gpu-name"), gpu.name || gpu.gpu || gpu.model || "显卡状态");
    text($("gpu-detail"), metricLine(gpu));
    text($("system-name"), system.name || system.hostname || "系统内存");
    text($("system-detail"), metricLine(system));
    text($("job-stage"), current.stage || (current.id ? current.status : "空闲"));
    text($("job-detail"), current.id ? [current.prompt, current.elapsed ? current.elapsed + " 秒" : ""].filter(Boolean).join(" · ") : "没有正在执行的任务");
    $("cancel-current").hidden = !current.id;
    $("cancel-current").dataset.jobId = current.id || "";
    const queued = Array.isArray(data.queue) ? data.queue : [];
    text($("queue-count"), queued.length);
    text($("queue-count-label"), queued.length + " 项等待中");
    const queueList = $("queue");
    queueList.replaceChildren();
    queued.slice(0, 12).forEach((item, index) => {
      const detail = [item.stage, item.size, item.frames ? item.frames + " 帧" : "", item.elapsed ? item.elapsed + " 秒" : ""].filter(Boolean).join(" · ");
      const row = addRow(queueList, item.prompt || ("任务 " + (index + 1)), detail, item.status || "排队");
      if (item.id) {
        const cancel = document.createElement("button");
        cancel.className = "secondary cancel-button";
        cancel.textContent = "取消";
        cancel.addEventListener("click", () => cancelMobileJob(item.id, false));
        row.append(cancel);
      }
    });
    if (!queued.length) addRow(queueList, "当前没有排队任务", "", "");

    const models = $("models");
    models.querySelectorAll("details.model-category").forEach(details => {
      if (details.dataset.category) modelCategoryOpenState.set(details.dataset.category, details.open);
    });
    models.replaceChildren();
    const catalog = data.models || {};
    const cps = catalog.checkpoints || [];
    const loras = catalog.loras || [];
    const lorasMore = catalog.loras_more || [];
    const groups = [
      ["主模型", cps, item => [item.rel, item.source_label, item.gb ? item.gb + " GB" : ""].filter(Boolean).join(" · "), item => item.bad ? "异常" : "主模型"],
      ["常用 LoRA", loras, item => [item.file_label || item.file, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · "), () => "LoRA"],
      ["其他 LoRA", lorasMore, item => [item.file_label || item.file, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · "), () => "LoRA"],
      ["ControlNet", catalog.controlnets || [], item => [item.file_label || item.file, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · "), () => "ControlNet"],
      ["Latent 放大模型", catalog.latent_upscalers || [], item => [item.file_label || item.file, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · "), () => "放大模型"],
      ["Dial", catalog.dials || [], item => [item.file_label || item.file, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · "), () => "Dial"],
      ["RefMod", catalog.refmods || [], item => item.kb ? item.kb + " KB" : "", () => "RefMod"]
    ];
    const totalModels = groups.reduce((sum, group) => sum + group[1].length, 0);
    text($("model-count"), totalModels + " 个模型 / 组件");
    groups.forEach(([label, items, detail, tag]) => {
      if (!items.length) return;
      const details = document.createElement("details");
      details.className = "model-category";
      details.dataset.category = label;
      details.open = modelCategoryOpenState.has(label)
        ? modelCategoryOpenState.get(label)
        : label === "主模型" || label === "常用 LoRA";
      details.addEventListener("toggle", () => { modelCategoryOpenState.set(label, details.open); saveModelCategoryOpenState(); });
      const summary = document.createElement("summary");
      summary.textContent = label + "（" + items.length + "）";
      const list = document.createElement("div");
      list.className = "simple-list model-category-list";
      items.forEach(item => addRow(list, item.name || item.file || "未命名", detail(item), tag(item)));
      details.append(summary, list);
      models.append(details);
    });
    const upscale = catalog.upscalers || {};
    const upscaleItems = [
      ["像素超分 · RelayVSR ×2", upscale["relayvsr-x2"]],
      ["像素超分 · RelayVSR ×4", upscale["relayvsr-x4"]],
      ["像素超分 · SeedVR2 3B", upscale.seedvr2],
      ["像素超分 · SeedVR2 7B", upscale["seedvr2-7b"]],
      ["像素超分 · SeedVR2 7B sharp", upscale["seedvr2-7b-sharp"]]
    ].filter(item => item[1]);
    if (upscaleItems.length) {
      const details = document.createElement("details");
      details.className = "model-category";
      const summary = document.createElement("summary");
      summary.textContent = "像素超分模型（" + upscaleItems.length + "）";
      const list = document.createElement("div");
      list.className = "model-category-list";
      upscaleItems.forEach(item => addRow(list, item[0], "已检测到可用模型", "可用"));
      details.append(summary, list);
      models.append(details);
    }
    if (!totalModels && !upscaleItems.length) addRow(models, "没有扫描到模型", "检查小肥猴模型目录", "");

    const inputItems = data.inputs || [];
    const assetSignature = JSON.stringify(inputItems.map(item => [
      item.asset_id, item.name, item.kind, item.created, item.duration, item.size
    ]));
    if (assetSignature !== lastAssetSignature) {
      lastAssetSignature = assetSignature;
      window.dispatchEvent(new CustomEvent("mobile-assets-updated", { detail: inputItems }));
    }

    const history = $("history");
    history.replaceChildren();
    const allHistoryItems = Array.isArray(data.history) ? data.history : [];
    const historyItems = allHistoryItems.filter(item => {
      if (historyFilter === "star") return !!item.star;
      if (historyFilter === "fail") return item.status === "failed";
      return true;
    });
    text($("history-count"), historyItems.length + " / " + allHistoryItems.length + " 条");
    historyItems.slice(0, historyLimit).forEach(item => {
      const row = document.createElement("div");
      row.className = "history-item";
      addRow(row, item.output_name || item.id,
        [dateText(item.finished_at || item.created_at), item.error].filter(Boolean).join(" · "), item.status);
      if (item.has_video && item.status === "done" && item.id) {
        const video = document.createElement("video");
        video.className = "history-video";
        video.controls = true;
        video.preload = "metadata";
        video.playsInline = true;
        video.src = "/m/api/history/" + encodeURIComponent(item.id) + "/video";
        video.setAttribute("aria-label", "预览 " + (item.output_name || "生成视频"));
        row.append(video);
      }
      if (item.id) {
        const actions = document.createElement("div");
        actions.className = "history-actions";
        const star = document.createElement("button");
        star.type = "button";
        star.className = "secondary history-action";
        star.textContent = item.star ? "★ 已收藏" : "☆ 收藏";
        star.setAttribute("aria-label", item.star ? "取消收藏" : "收藏历史记录");
        star.addEventListener("click", () => mobileHistoryAction(item.id, "star", !item.star));
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "secondary history-action";
        remove.textContent = "移除记录";
        remove.setAttribute("aria-label", "只移除历史记录，不删除视频文件");
        remove.addEventListener("click", () => mobileHistoryAction(item.id, "delete"));
        const reuse = document.createElement("button");
        reuse.type = "button";
        reuse.className = "secondary history-action";
        reuse.textContent = "复用参数";
        reuse.setAttribute("aria-label", "恢复这条历史任务的基础生成参数");
        reuse.addEventListener("click", () => reuseHistoryParameters(item.id));
        actions.append(star, remove, reuse);
        row.append(actions);
      }
      history.append(row);
    });
    if (!historyItems.length) addRow(history, historyFilter === "star" ? "暂无收藏记录" : historyFilter === "fail" ? "没有失败或未完成记录" : "暂无历史记录", "", "");
    $("history-more").hidden = historyItems.length <= historyLimit;
    $("history-more").textContent = "再显示 8 条（剩余 " + Math.max(0, historyItems.length - historyLimit) + " 条）";

    text($("updated"), "最近更新：" + new Date().toLocaleTimeString());
    $("page-error").textContent = "";
    setConnection("online", "已连接");
  }
  async function api(path, payload) {
    const isPost = payload !== undefined;
    const headers = { "Authorization": "Bearer " + token, "Accept": "application/json" };
    const options = {
      method: isPost ? "POST" : "GET",
      headers,
      cache: "no-store"
    };
    if (isPost) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(payload);
    }
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || ("HTTP " + response.status));
    return data;
  }
  window.mobileStudioApi = api;
  function snapOutputDimension(value) {
    const number = Number(value);
    return Math.max(64, Math.min(4096, Math.round((Number.isFinite(number) ? number : 736) / 32) * 32));
  }
  function selectedOutputAspect() {
    const mode = $("job-mode").value, ratio = $("job-ratio").value;
    if (ratio === "custom") return null;
    if (ratio === "auto") {
      const source = mode === "ref" ? $("job-reference-video").selectedOptions[0]
        : mode === "fl" ? $("job-first-frame").selectedOptions[0] : null;
      const width = Number(source && source.dataset.width), height = Number(source && source.dataset.height);
      if (width > 0 && height > 0) return width / height;
      return 16 / 9;
    }
    const parts = ratio.split(":").map(Number);
    return parts.length === 2 && parts[0] > 0 && parts[1] > 0 ? parts[0] / parts[1] : 16 / 9;
  }
  function currentMobileOutputSize() {
    if ($("job-ratio").value === "custom") {
      const width = Math.max(256, Math.min(4096, snapOutputDimension($("job-width").value)));
      const height = Math.max(256, Math.min(4096, snapOutputDimension($("job-height").value)));
      return width + "x" + height;
    }
    const aspect = selectedOutputAspect(), side = Number($("job-side").value) || 736;
    const width = aspect >= 1 ? snapOutputDimension(side * aspect) : side;
    const height = aspect >= 1 ? side : snapOutputDimension(side / aspect);
    return width + "x" + height;
  }
  function mobileFramesForSeconds(seconds) {
    const target = Number(seconds) * 24;
    for (let k = 1; k <= 85; k++) {
      const frames = 17 * k + 5;
      if (frames >= target - 0.5) return frames;
    }
    return 1450;
  }
  function formatVideoTime(seconds) {
    const value = Math.max(0, Number(seconds) || 0);
    const minutes = Math.floor(value / 60);
    const wholeSeconds = Math.floor(value % 60);
    const centiseconds = Math.floor((value - Math.floor(value)) * 100);
    return String(minutes).padStart(2, "0") + ":" + String(wholeSeconds).padStart(2, "0") + "." + String(centiseconds).padStart(2, "0");
  }
  function syncVideoPreviewTime() {
    const video = $("job-video-preview");
    const duration = Number(video.duration) || Number(($("job-reference-video").selectedOptions[0] || {}).dataset.duration) || 0;
    const current = Number(video.currentTime) || 0;
    $("job-video-seek").max = String(Math.max(0.001, duration));
    $("job-video-seek").value = String(Math.min(duration || current, current));
    $("job-video-current-time").textContent = formatVideoTime(current);
    $("job-video-duration-label").textContent = formatVideoTime(duration);
  }
  function loadReferenceVideoPreview() {
    const id = $("job-reference-video").value;
    const video = $("job-video-preview");
    const src = id ? "/m/api/assets/" + encodeURIComponent(id) + "/media" : "";
    if (video.dataset.assetId === id && video.getAttribute("src")) return;
    video.pause();
    video.dataset.assetId = id;
    if (src) { video.src = src; video.load(); }
    else { video.removeAttribute("src"); video.load(); }
    syncVideoPreviewTime();
  }
  function updateVideoTrimDisplay() {
    const panel = $("job-video-trim");
    const selected = $("job-reference-video").selectedOptions[0];
    const duration = Number(selected && selected.dataset.duration);
    const visible = $("job-mode").value === "ref" && !!$("job-reference-video").value && Number.isFinite(duration) && duration > 0;
    panel.hidden = !visible;
    if (!visible) return;
    const start = Math.max(0, Math.min(duration, Number($("job-clip-start").value) || 0));
    const end = Math.max(start, Math.min(duration, Number($("job-clip-end").value) || 0));
    const length = Math.max(0, end - start);
    const frames = mobileFramesForSeconds(Math.max(1, length));
    const track = $("job-video-trim-track");
    track.dataset.duration = String(duration);
    $("job-video-total").textContent = "视频总长 " + duration.toFixed(1) + " 秒";
    loadReferenceVideoPreview();
    $("job-video-trim-selection").style.left = (start / duration * 100) + "%";
    $("job-video-trim-selection").style.width = (length / duration * 100) + "%";
    $("job-video-trim-start-handle").style.left = (start / duration * 100) + "%";
    $("job-video-trim-end-handle").style.left = (end / duration * 100) + "%";
    $("job-video-trim-readout").textContent = "已选 " + length.toFixed(1) + " 秒 · H3 " + frames + " 帧";
    $("job-clip-start").max = String(duration);
    $("job-clip-end").max = String(duration);
    const note = length > 60
      ? "所选片段超过 H3 单次 60 秒上限，请拖动时间轴缩短到 60 秒以内。"
      : duration > 60
        ? "该视频超过 60 秒，H3 单次最多处理 60 秒；请拖动时间轴选择其中一段。"
        : "拖动时间轴两端可精确选择片段，也可以直接修改开始和结束时间。";
    $("job-video-trim-note").textContent = note;
    $("job-video-trim-note").classList.toggle("error", length > 60);
    $("job-video-trim-all").disabled = duration > 60;
    $("job-video-trim-all").textContent = duration > 60 ? "选整段（超过60秒）" : "选整段";
  }
  function updateOutputControls() {
    const mode = $("job-mode").value;
    if (!$("job-ratio").dataset.userSelected) $("job-ratio").value = mode === "t2v" ? "16:9" : "auto";
    const custom = $("job-ratio").value === "custom";
    $("job-side-wrap").hidden = custom;
    $("job-custom-size").hidden = !custom;
    $("job-seconds-wrap").hidden = mode === "ref" && !!$("job-reference-video").value;
    const seconds = Math.max(1, Math.min(60, Number($("job-seconds").value) || 6));
    const frames = mobileFramesForSeconds(seconds);
    $("job-seconds-value").textContent = seconds + " 秒 · H3 " + frames + " 帧，完成后裁回 " + seconds + " 秒";
    const size = currentMobileOutputSize();
    $("job-size").value = size;
    text($("job-size-preview"), "实际输出：" + size.replace("x", " × "));
    updateVideoTrimDisplay();
  }
  function updateJobButton() {
    const buildName = $("job-refmod-new-name").value.trim();
    const buildImages = $("job-refmod-build-images").querySelectorAll('input[data-asset-group="refmod-build"]:checked');
    $("job-refmod-build").disabled = !jobCapabilities.refmods ||
      !/^[A-Za-z0-9_-]{1,48}$/.test(buildName) || buildImages.length < 1 || buildImages.length > 8;
    const mode = $("job-mode").value;
    updateOutputControls();
    document.querySelectorAll(".mode-card").forEach(card => {
      const active = card.dataset.mode === mode;
      card.classList.toggle("active", active);
      card.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const remakeMode = mode === "ref" && $("job-ref-preset").value === "remake";
    if (remakeMode) {
      $("job-inpaint-mode").value = "";
      $("job-latent-enabled").checked = false;
      $("job-sampler").value = "euler";
      $("job-cfg").value = "1";
      $("job-steps").value = "6";
    }
    $("job-sampler").disabled = remakeMode;
    $("job-cfg").disabled = remakeMode;
    $("job-steps").disabled = remakeMode;
    $("job-frame-assets").hidden = mode !== "fl";
    $("job-ref-assets").hidden = mode !== "ref";
    const inpaintMode = mode === "ref" ? $("job-inpaint-mode").value : "";
    if (mode !== "ref" || !jobCapabilities.faceTools || inpaintMode !== "") {
      $("job-autofix").checked = false;
      $("job-face-blur").value = "";
    }
    $("job-shift-video").disabled = !jobCapabilities.sigmaShift;
    $("job-shift-audio").disabled = !jobCapabilities.sigmaShift;
    $("job-sigma-hint").textContent = jobCapabilities.sigmaShift
      ? "新版 Tela 已支持 SigmaShift。留空分别使用默认偏移 12 / 3。"
      : "当前 Tela 引擎未报告 SigmaShift 能力，暂不可设置。";
    $("job-autofix").disabled = mode !== "ref" || !jobCapabilities.faceTools || inpaintMode !== "";
    $("job-face-blur").disabled = mode !== "ref" || !jobCapabilities.faceTools || inpaintMode !== "";
    $("job-inpaint-mode").disabled = mode !== "ref" || !jobCapabilities.inpaint || remakeMode;
    $("job-inpaint-controls").hidden = mode !== "ref" || inpaintMode === "";
    $("job-mask-asset").disabled = inpaintMode !== "mask";
    $("job-mask-invert").disabled = inpaintMode !== "mask";
    const controlEnabled = $("job-controlnet-enabled").checked;
    $("job-controlnet-controls").hidden = !controlEnabled;
    const latentEnabled = $("job-latent-enabled").checked;
    $("job-latent-enabled").disabled = !jobCapabilities.latent || remakeMode;
    $("job-latent-controls").hidden = !latentEnabled;
    const latentMode = $("job-latent-mode").value;
    $("job-latent-split").hidden = latentMode !== "split";
    $("job-latent-refine").hidden = latentMode !== "refine";
    const pixelEnabled = $("job-upscale-enabled").checked;
    $("job-upscale-enabled").disabled = !jobCapabilities.pixel;
    $("job-upscale-controls").hidden = !pixelEnabled;
    const upscaleName = $("job-upscale-model").value;
    const relayUpscale = upscaleName.startsWith("relayvsr");
    $("job-upscale-relay-controls").hidden = !relayUpscale;
    $("job-upscale-seed-controls").hidden = !upscaleName.startsWith("seedvr2");
    $("job-controlnet-source").querySelector('option[value="edges"]').disabled = mode !== "ref";
    if (mode !== "ref" && $("job-controlnet-source").value === "edges") $("job-controlnet-source").value = "asset";
    $("job-controlnet-media-wrap").hidden = !controlEnabled || $("job-controlnet-source").value === "edges";
    const start = Number($("job-clip-start").value);
    const end = Number($("job-clip-end").value);
    const selectedVideo = ($("job-reference-video").selectedOptions[0] || {}).dataset.duration;
    const videoDuration = selectedVideo ? Number(selectedVideo) : null;
    const selectedModel = $("job-model").selectedOptions[0];
    const modelName = selectedModel ? (selectedModel.dataset.name || "") + " " + selectedModel.value : "";
    const modelCompatible = mode === "ref"
      ? (remakeMode ? /ref2va|remake/i.test(modelName) : /ref2va/i.test(modelName))
      : /fl2va/i.test(modelName);
    const clipValid = Number.isFinite(start) && Number.isFinite(end) &&
      start >= 0 && end - start >= 1 && end - start <= 60 &&
      (videoDuration === null || end <= videoDuration);
    const maskValid = mode !== "ref" || inpaintMode !== "mask" || !!$("job-mask-asset").value;
    const denoise = Number($("job-inpaint-denoise").value);
    const grow = Number($("job-mask-grow").value);
    const feather = Number($("job-mask-feather").value);
    const inpaintParamsValid = Number.isFinite(denoise) && denoise >= 0.3 && denoise <= 1 &&
      Number.isInteger(grow) && grow >= 0 && grow <= 256 &&
      Number.isInteger(feather) && feather >= 0 && feather <= 256;
    const inpaintValid = mode !== "ref" || inpaintMode === "" || (jobCapabilities.inpaint && maskValid && inpaintParamsValid);
    const audioMode = $("job-audio-mode").value;
    const audioWindowEnabled = mode === "ref" && audioMode === "forced" &&
      jobCapabilities.audioWindow && $("job-audio-window-enabled").checked;
    $("job-audio-window-wrap").hidden = mode !== "ref" || audioMode !== "forced" || !jobCapabilities.audioWindow;
    $("job-audio-window-enabled").disabled = mode !== "ref" || audioMode !== "forced" || !jobCapabilities.audioWindow;
    $("job-audio-window-controls").hidden = !audioWindowEnabled;
    const audioWindowStart = Number($("job-audio-window-start").value);
    const audioWindowEnd = $("job-audio-window-end").value.trim() === "" ? end - start : Number($("job-audio-window-end").value);
    const selectedAudioCount = $("job-audio-references").querySelectorAll("input:checked").length;
    const selectedExtraVideoCount = $("job-extra-videos").querySelectorAll("input:checked").length;
    const audioWindowValid = !audioWindowEnabled || (
      Number.isFinite(audioWindowStart) && Number.isFinite(audioWindowEnd) &&
      audioWindowStart >= 0 && audioWindowEnd > audioWindowStart && audioWindowEnd <= end - start &&
      inpaintMode === "" && !latentEnabled && selectedAudioCount <= 1 &&
      !(selectedExtraVideoCount > 0 && selectedAudioCount === 0));
    const controlSource = $("job-controlnet-source").value;
    const controlStrength = Number($("job-controlnet-strength").value);
    const controlStart = Number($("job-controlnet-start").value);
    const controlEnd = Number($("job-controlnet-end").value);
    const controlValid = !controlEnabled || (jobCapabilities.controlnet && !!$("job-controlnet-model").value &&
      (controlSource === "edges" || !!$("job-controlnet-media").value) &&
      Number.isFinite(controlStrength) && controlStrength >= 0 && controlStrength <= 2 &&
      Number.isFinite(controlStart) && controlStart >= 0 && controlStart <= 1 &&
      Number.isFinite(controlEnd) && controlEnd >= 0 && controlEnd <= 1 && controlEnd > controlStart);
    const shiftVideoText = $("job-shift-video").value.trim();
    const shiftAudioText = $("job-shift-audio").value.trim();
    const sigmaValid = (shiftVideoText === "" && shiftAudioText === "") ||
      (jobCapabilities.sigmaShift &&
       (shiftVideoText === "" || (Number.isFinite(Number(shiftVideoText)) && Number(shiftVideoText) >= 0.1 && Number(shiftVideoText) <= 100)) &&
       (shiftAudioText === "" || (Number.isFinite(Number(shiftAudioText)) && Number(shiftAudioText) >= 0.1 && Number(shiftAudioText) <= 100)));
    const windowFrames = Number($("job-window-frames").value);
    const targetSeconds = mode === "ref" ? end - start : Number($("job-seconds").value);
    const targetFrames = Number.isFinite(targetSeconds) && targetSeconds > 0
      ? 17 * Math.max(1, Math.ceil((targetSeconds * 24 - 5) / 17)) + 5 : 0;
    const controlWindowConflict = controlEnabled && windowFrames > 0 && targetFrames > windowFrames;
    const selectedVideoWindowInputs = [
      $("job-reference-video-windows"),
      ...Array.from($("job-extra-videos").querySelectorAll(".video-asset-option"))
        .filter(row => row.querySelector('input[data-asset-group="extra-video"]').checked)
        .map(row => row.querySelector("[data-video-windows]"))
    ];
    const videoWindowValid = selectedVideoWindowInputs.every(input => {
      const value = input.value.trim();
      if (!value) return true;
      if (!windowFrames || !/^\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*$/.test(value)) return false;
      const count = Math.ceil(targetFrames / windowFrames);
      return value.split(",").every(part => {
        const [a, b = a] = part.split("-").map(Number);
        return Number.isInteger(a) && Number.isInteger(b) && a <= b && b < count;
      });
    });
    const featureConflict = mode === "ref" && controlEnabled && inpaintMode !== "";
    const latentScale = Number($("job-latent-scale").value);
    const latentS1 = Number($("job-latent-s1").value);
    const latentS2 = Number($("job-latent-s2").value);
    const latentDenoise = Number($("job-latent-denoise").value);
    const latentChecks = {
      capability: !!jobCapabilities.latent,
      model: !!$("job-latent-model").value,
      scale: Number.isFinite(latentScale) && latentScale >= 1 && latentScale <= 4,
      splitSteps: latentMode !== "split" || (
        Number.isInteger(latentS1) && latentS1 >= 1 && latentS1 <= 25 &&
        Number.isInteger(latentS2) && latentS2 >= 1 && latentS2 <= 25
      ),
      refineStrength: latentMode !== "refine" ||
        (Number.isFinite(latentDenoise) && latentDenoise >= 0.2 && latentDenoise <= 0.9)
    };
    const latentValid = !latentEnabled || Object.values(latentChecks).every(Boolean);
    const latentInvalidReason = [
      !latentChecks.capability && "当前内核未报告 latent 二采能力",
      !latentChecks.model && "没有读取到已选模型的内部 ID",
      !latentChecks.scale && "放大倍数必须在 1–4 之间",
      !latentChecks.splitSteps && "一采和二采步数必须分别为 1–25 的整数",
      !latentChecks.refineStrength && "重采强度必须在 0.2–0.9 之间"
    ].filter(Boolean).join("；");
    const upscaleDetail = Number($("job-upscale-detail").value);
    const upscaleInterval = $("job-upscale-interval").value.trim();
    const upscaleTile = Number($("job-upscale-tile").value);
    const pixelValid = !pixelEnabled || (jobCapabilities.pixel && !!upscaleName &&
      (relayUpscale
        ? Number.isFinite(upscaleDetail) && upscaleDetail >= 0 && upscaleDetail <= 1 &&
          (upscaleInterval === "" || (Number.isInteger(Number(upscaleInterval)) && Number(upscaleInterval) >= 1 && Number(upscaleInterval) <= 120))
        : ["lab", "wavelet", "adain", "off"].includes($("job-upscale-cfix").value) &&
          [0, 512, 768, 1024].includes(upscaleTile)));
    const selectedDials = Array.from($("job-dials-list").querySelectorAll("input[data-dial-id]:checked"));
    const dialStrengthsValid = selectedDials.length <= 8 && selectedDials.every(input => {
      const strength = Number(input.closest(".dial-row").querySelector("[data-dial-strength]").value);
      return jobCapabilities.dial && Number.isFinite(strength) && strength >= -2 && strength <= 2;
    });
    const selectedRefmods = Array.from($("job-refmods-list").querySelectorAll("input[data-refmod-name]:checked"));
    const selectedPeople = $("job-person-images").querySelectorAll('input[data-asset-group="person"]:checked').length;
    const remakeAssetsValid = !remakeMode || selectedPeople > 0 || selectedRefmods.length > 0;
    const remakeHasModelOrLora = /remake/i.test(modelName) ||
      Array.from($("job-lora").selectedOptions).some(option => /remake/i.test(option.value + " " + option.textContent));
    const refmodSettingsValid = mode !== "ref" || selectedRefmods.length <= 8 && selectedRefmods.every(input => {
      const row = input.closest(".refmod-row");
      const strength = Number(row.querySelector("[data-refmod-strength]").value);
      const copies = Number(row.querySelector("[data-refmod-copies]").value);
      return jobCapabilities.refmods && Number.isFinite(strength) && strength >= 0 && strength <= 1 &&
        Number.isInteger(copies) && copies >= 1 && copies <= 4;
    });
    // Keep the disabled state and the visible explanation derived from one
    // authoritative list. This prevents stale status text from masking the
    // actual reason the Run button is disabled.
    const jobBlockers = [];
    if (!$("job-model").value) jobBlockers.push("尚未选择主模型");
    if (!modelCompatible) jobBlockers.push(mode === "ref"
      ? (remakeMode ? "Viggle Remake 需要 ref2va 或 Remake 主模型" : "参考视频模式需要 ref2va 主模型")
      : "当前主模型与图生视频模式不兼容");
    if (mode === "fl" && !$("job-first-frame").value) jobBlockers.push("请选择首帧图片");
    if (mode === "ref" && !$("job-reference-video").value) jobBlockers.push("请选择参考视频");
    if (mode === "ref" && !clipValid) jobBlockers.push("参考视频截取区间无效");
    if (!inpaintValid) jobBlockers.push("局部重绘参数或所需素材无效");
    if (!controlValid) jobBlockers.push("ControlNet 模型、素材或强度参数无效");
    if (!sigmaValid) jobBlockers.push("SigmaShift 参数无效或当前内核不支持");
    if (featureConflict) jobBlockers.push("局部重绘与 ControlNet 不能同时启用");
    if (controlWindowConflict) jobBlockers.push("ControlNet 与当前长视频窗口长度冲突");
    if (!latentValid) jobBlockers.push("Latent 二采：" + latentInvalidReason);
    if (!pixelValid) jobBlockers.push("像素超分模型或参数无效");
    if (!dialStrengthsValid) jobBlockers.push("Dial 数量、强度或内核支持条件不满足");
    if (!audioWindowValid) jobBlockers.push("原片声音锁定区间与当前功能组合冲突");
    if (!refmodSettingsValid) jobBlockers.push("RefMod 数量或参数无效");
    if (!videoWindowValid) jobBlockers.push("长视频分窗口编号无效");
    if (!remakeAssetsValid) jobBlockers.push("Viggle Remake 至少需要一张人物参考图或一个 RefMod");
    $("job-submit").disabled = jobBlockers.length > 0;
    if (jobBlockers.length) {
      text($("job-status"), "暂不能运行：" + jobBlockers.join("；") + "。");
    } else if (mode === "ref" && !modelCompatible) {
      text($("job-status"), remakeMode
        ? "Viggle Remake 需要 ref2va 或 Viggle Remake 系列主模型。"
        : "参考视频模式需要 ref2va 系列主模型，请先在主模型列表中选择对应模型。");
    } else if (remakeMode && !remakeAssetsValid) {
      text($("job-status"), "Viggle Remake 至少需要一张人物参考图或一个 RefMod。");
    } else if (remakeMode && !remakeHasModelOrLora) {
      text($("job-status"), "提醒：当前主模型和已选 LoRA 都没有 Remake 标识，任务仍可提交，但可能不会产生 Remake 效果。");
    } else if (mode === "ref" && inpaintMode !== "" && !jobCapabilities.inpaint) {
      text($("job-status"), "当前 Tela 引擎版本不支持局部重绘。");
    } else if (mode === "ref" && !maskValid) {
      text($("job-status"), "使用遮罩模式时，请先选择遮罩图片或视频。");
    } else if (controlEnabled && !jobCapabilities.controlnet) {
      text($("job-status"), "当前 Tela 引擎版本不支持 ControlNet，或未找到 ControlNet 模型。");
    } else if (featureConflict) {
      text($("job-status"), "局部重绘与 ControlNet 不能同时启用。");
    } else if (controlEnabled && !controlValid) {
      text($("job-status"), "请选择 ControlNet 模型和控制素材，并检查采样起止进度。");
    } else if (controlWindowConflict) {
      text($("job-status"), "ControlNet 不能与超出单窗口长度的长视频分段同时使用。");
    } else if (latentEnabled && !latentValid) {
      text($("job-status"), "Latent 参数未通过检查：" + latentInvalidReason + "。请调整后重试。");
    } else if (pixelEnabled && !pixelValid) {
      text($("job-status"), "请选择已安装的像素超分模型，并检查细节强度、关键帧间隔或分块尺寸。");
    } else if (selectedDials.length && !dialStrengthsValid) {
      text($("job-status"), "Dial 最多选择 8 个，且每个强度必须在 -2 到 2 之间；当前引擎也必须支持 Dial。");
    } else if (audioWindowEnabled && !audioWindowValid) {
      text($("job-status"), "原片声音锁定区间必须在当前截取片段内，且不能与局部重绘、latent 二采或不兼容的多参考素材组合。");
    } else if (mode === "ref" && !refmodSettingsValid) {
      text($("job-status"), "RefMod 最多选择 8 个；每个强度需在 0 到 1 之间，重复次数需在 1 到 4 之间。");
    } else if (mode === "ref" && !videoWindowValid) {
      text($("job-status"), "参考视频的窗口范围格式无效或超出本次任务范围；请启用分窗口并检查从 0 开始的窗口编号。");
    } else if (!jobEngineReady) {
      text($("job-status"), "Tela 尚未启动。提交任务后，小肥猴桌面端会自动启动 Tela 并加载所选模型。");
    } else {
      text($("job-status"), "");
    }
  }
  async function loadJobOptions() {
    const select = $("job-model");
    const button = $("job-submit");
    try {
      const data = await api("/m/api/options");
      jobEngineReady = data.tela_state === "ready";
      jobCapabilities = {
        inpaint: !!data.supports_inpaint,
        controlnet: !!data.supports_controlnet && (data.controlnets || []).length > 0,
        latent: !!data.supports_latent_upscale && (data.latent_upscalers || []).length > 0,
        pixel: !!data.supports_pixel_upscale && (data.upscalers || []).length > 0,
        dial: !!data.supports_dial,
        audioWindow: !!data.supports_audio_window,
        refmods: !!data.supports_refmods,
        referenceImageOptions: !!data.supports_reference_image_options,
        faceTools: !!data.supports_reference_face_tools,
        sigmaShift: !!data.supports_sigma_shift,
        remake: !!data.supports_remake
      };
      if (!jobCapabilities.remake && $("job-ref-preset").value === "remake") {
        $("job-ref-preset").value = "default";
      }
      $("job-ref-preset").disabled = !jobCapabilities.remake;
      select.replaceChildren();
      const usable = (data.checkpoints || []).filter(item => !item.bad);
      usable.forEach(item => {
        const option = document.createElement("option");
        option.value = item.id;
        option.dataset.name = item.name || "";
        option.textContent = [item.name, item.rel && item.rel !== item.name ? item.rel : "", item.source_label].filter(Boolean).join(" · ");
        select.append(option);
      });
      if (!usable.length) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = "没有可用的 H3 主模型";
        select.append(option);
      }
      const loraSelect = $("job-lora");
      loraSelect.replaceChildren();
      (data.loras || []).forEach(item => {
        const option = document.createElement("option");
        option.value = item.id;
        option.textContent = [item.name, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · ");
        loraSelect.append(option);
      });
      $("job-lora-strength").disabled = loraSelect.selectedOptions.length === 0;
      const first = $("job-first-frame");
      const last = $("job-last-frame");
      const personList = $("job-person-images");
      $("job-reference-image-size").disabled = !jobCapabilities.referenceImageOptions;
      $("job-reference-image-size").hidden = !jobCapabilities.referenceImageOptions;
      $("job-reference-image-size").previousElementSibling.hidden = !jobCapabilities.referenceImageOptions;
      $("job-reference-image-size").nextElementSibling.hidden = !jobCapabilities.referenceImageOptions;
      const extraVideoList = $("job-extra-videos");
      const audioList = $("job-audio-references");
      const maskSelect = $("job-mask-asset");
      const controlMediaSelect = $("job-controlnet-media");
      const controlModelSelect = $("job-controlnet-model");
      const latentModelSelect = $("job-latent-model");
      const upscaleModelSelect = $("job-upscale-model");
      const dialList = $("job-dials-list");
      const refmodList = $("job-refmods-list");
      const refmodBuildImages = $("job-refmod-build-images");
      first.replaceChildren();
      last.replaceChildren();
      personList.replaceChildren();
      extraVideoList.replaceChildren();
      audioList.replaceChildren();
      maskSelect.replaceChildren();
      controlMediaSelect.replaceChildren();
      controlModelSelect.replaceChildren();
      latentModelSelect.replaceChildren();
      upscaleModelSelect.replaceChildren();
      dialList.replaceChildren();
      refmodList.replaceChildren();
      refmodBuildImages.replaceChildren();
      function fillAssetChecks(container, items, group, limit, disabled, emptyLabel) {
        if (!items.length) {
          const empty = document.createElement("p");
          empty.className = "muted-text";
          empty.textContent = emptyLabel;
          container.append(empty);
          return;
        }
        items.forEach(item => {
          const hasMeta = group === "extra-video" || group === "person";
          const wrapper = document.createElement(hasMeta ? "div" : "label");
          wrapper.className = group === "extra-video" ? "asset-option video-asset-option" :
            group === "person" ? "asset-option person-asset-option" : "asset-check";
          const label = hasMeta ? document.createElement("label") : wrapper;
          if (hasMeta) label.className = group === "person" ? "asset-check person-asset-label" : "asset-check";
          const input = document.createElement("input");
          input.type = "checkbox";
          input.value = item.id;
          input.disabled = !!disabled;
          input.dataset.assetGroup = group;
          input.dataset.assetLimit = String(limit);
          if (["person", "extra-video", "refmod-build"].includes(group)) {
            const preview = document.createElement("img");
            preview.className = "asset-thumb";
            preview.loading = "lazy";
            preview.alt = "";
            preview.src = "/m/api/assets/" + encodeURIComponent(item.id) + "/poster";
            if (group === "person") {
              preview.title = "单击选择或取消；双击打开大图";
              let previewClickTimer = null;
              let lastTouchAt = 0;
              let suppressClickUntil = 0;
              const toggleSelection = () => {
                input.checked = !input.checked;
                input.dispatchEvent(new Event("change", { bubbles: true }));
              };
              const openPreview = () => {
                document.dispatchEvent(new CustomEvent("mobile-open-asset-image", {
                  detail: {
                    src: "/m/api/assets/" + encodeURIComponent(item.id) + "/media",
                    name: item.name
                  }
                }));
              };
              const cancelPendingSelection = () => {
                if (previewClickTimer) clearTimeout(previewClickTimer);
                previewClickTimer = null;
              };
              preview.addEventListener("click", event => {
                event.preventDefault();
                if (Date.now() < suppressClickUntil) return;
                cancelPendingSelection();
                previewClickTimer = setTimeout(() => {
                  previewClickTimer = null;
                  toggleSelection();
                }, 280);
              });
              preview.addEventListener("dblclick", event => {
                event.preventDefault();
                cancelPendingSelection();
                openPreview();
              });
              preview.addEventListener("touchend", event => {
                const now = Date.now();
                if (lastTouchAt && now - lastTouchAt < 350) {
                  event.preventDefault();
                  cancelPendingSelection();
                  suppressClickUntil = now + 500;
                  lastTouchAt = 0;
                  openPreview();
                } else {
                  lastTouchAt = now;
                }
              }, { passive: false });
              input.addEventListener("change", () => wrapper.classList.toggle("selected", input.checked));
              wrapper.classList.toggle("selected", input.checked);
            }
            wrapper.append(preview);
          }
          const name = document.createElement("span");
          name.textContent = item.name + (item.duration ? " · " + Number(item.duration).toFixed(1) + " 秒" : "");
          label.append(input, name);
          if (hasMeta) wrapper.append(label);
          if (group === "person") {
            const meta = document.createElement("label");
            meta.className = "asset-prompt-only";
            const promptOnly = document.createElement("input");
            promptOnly.type = "checkbox";
            promptOnly.dataset.personPromptOnly = item.id;
            promptOnly.disabled = !jobCapabilities.referenceImageOptions || !input.checked;
            const caption = document.createElement("span");
            caption.textContent = "仅提示，不作为画面参考";
            meta.append(promptOnly, caption);
            wrapper.append(meta);
            const lookDetails = document.createElement("details");
            lookDetails.className = "person-look-meta";
            const summary = document.createElement("summary");
            summary.textContent = "设置人物特征 / 场景特征";
            lookDetails.append(summary);
            LOOK_GROUPS.forEach(groupDef => {
              const groupBox = document.createElement("section");
              groupBox.className = "look-field-group";
              const heading = document.createElement("h4");
              heading.textContent = groupDef.title;
              groupBox.append(heading);
              groupDef.fields.forEach(([key, title, choices]) => {
                const field = document.createElement("div");
                field.className = "look-field";
                const label = document.createElement("label");
                label.textContent = title;
                const inputField = document.createElement("input");
                inputField.type = "text";
                inputField.maxLength = 80;
                inputField.placeholder = key === "other" ? "例如：鞋子、体型、肤色" : key === "envOther" ? "例如：木地板、白墙、落地窗" : "可填写或点击下方快捷选项";
                inputField.dataset.personLookField = key;
                label.append(inputField);
                field.append(label);
                if (choices.length) {
                  const chips = document.createElement("div");
                  chips.className = "look-chips";
                  choices.forEach(choice => {
                    const chip = document.createElement("button");
                    chip.type = "button";
                    chip.className = "look-chip";
                    chip.textContent = choice;
                    chip.dataset.lookChoice = choice;
                    chip.addEventListener("click", () => {
                      const values = inputField.value.split(/[、，,]\\s*/).filter(Boolean);
                      if (["hair","top","acc","other","light","mood","envOther"].includes(key)) {
                        const at = values.indexOf(choice);
                        if (at >= 0) values.splice(at, 1); else values.push(choice);
                        inputField.value = values.join("、");
                      } else inputField.value = inputField.value === choice ? "" : choice;
                      inputField.dispatchEvent(new Event("input", { bubbles: true }));
                    });
                    chips.append(chip);
                  });
                  field.append(chips);
                }
                groupBox.append(field);
              });
              lookDetails.append(groupBox);
            });
            const sceneLabel = document.createElement("label");
            sceneLabel.className = "asset-prompt-only scene-reference-toggle";
            const sceneInput = document.createElement("input");
            sceneInput.type = "checkbox";
            sceneInput.dataset.personScene = item.id;
            const sceneCaption = document.createElement("span");
            sceneCaption.textContent = "将这张图片作为场景参考（第一张人物图固定不可选）";
            sceneLabel.append(sceneInput, sceneCaption);
            lookDetails.append(sceneLabel);
            wrapper.append(lookDetails);
          }
          if (group === "extra-video") {
            const meta = document.createElement("div");
            meta.className = "video-asset-meta";
            const size = document.createElement("select");
            size.dataset.videoSize = "1";
            size.setAttribute("aria-label", item.name + " 读取大小");
            [["", "原大小"], ["0.5mp", "0.5 MP"], ["0.23mp", "0.23 MP"]].forEach(([value, title]) => {
              const option = document.createElement("option");
              option.value = value;
              option.textContent = title;
              size.append(option);
            });
            const windows = document.createElement("input");
            windows.type = "text";
            windows.maxLength = 80;
            windows.placeholder = "窗口：全部";
            windows.dataset.videoWindows = "1";
            windows.setAttribute("aria-label", item.name + " 适用窗口");
            size.disabled = windows.disabled = true;
            meta.append(size, windows);
            wrapper.append(meta);
          }
          container.append(wrapper);
        });
        if (typeof disabled === "string") {
          const note = document.createElement("p");
          note.className = "muted-text";
          note.textContent = disabled;
          container.append(note);
        }
      }
      fillAssetChecks(personList, data.images || [], "person", 12, false, "素材库中没有图片");
      syncPersonLookControls();
      fillAssetChecks(refmodBuildImages, data.images || [], "refmod-build", 8,
        !jobCapabilities.refmods, "素材库中没有可用于制作 RefMod 的图片");
      fillAssetChecks(extraVideoList, data.videos || [], "extra-video", 3,
        data.supports_additional_videos ? false : "当前 Tela 引擎版本不支持附加参考视频", "素材库中没有视频");
      fillAssetChecks(audioList, data.audios || [], "audio", data.supports_multi_audio ? 3 : 1,
        false, "素材库中没有音频");
      function fillSelect(selectElement, items, placeholderText, labelOf) {
        const placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = placeholderText;
        selectElement.append(placeholder);
        items.forEach(item => {
          const option = document.createElement("option");
          option.value = item.id;
          option.textContent = labelOf(item);
          selectElement.append(option);
        });
      }
      const maskAssets = [...(data.images || []), ...(data.videos || [])];
      fillSelect(maskSelect, maskAssets, "请选择图片或遮罩视频", item => item.name + (item.duration ? " · 视频 " + Number(item.duration).toFixed(1) + " 秒" : " · 图片"));
      fillSelect(controlMediaSelect, data.control_assets || [], "请选择控制图片或视频", item => item.name + (item.kind === "video" ? " · 视频" : " · 图片"));
      fillSelect(controlModelSelect, data.controlnets || [], (data.controlnets || []).length ? "请选择 ControlNet 模型" : "没有可用的 ControlNet 模型", item => [item.name, item.source_label, item.mb ? item.mb + " MB" : ""].filter(Boolean).join(" · "));
      fillSelect(latentModelSelect, data.latent_upscalers || [], (data.latent_upscalers || []).length ? "请选择 latent 放大模型" : "没有可用的 latent 放大模型", item => item.name + (item.mb ? " · " + item.mb + " MB" : ""));
      fillSelect(upscaleModelSelect, data.upscalers || [], (data.upscalers || []).length ? "请选择像素超分模型" : "没有可用的像素超分模型", item => item.name);
      $("job-controlnet-enabled").disabled = !jobCapabilities.controlnet;
      $("job-latent-enabled").disabled = !jobCapabilities.latent;
      $("job-upscale-enabled").disabled = !jobCapabilities.pixel;
      $("job-inpaint-mode").disabled = !jobCapabilities.inpaint;
      if (!(data.refmods || []).length) {
        const note = document.createElement("p");
        note.className = "muted-text";
        note.textContent = "电脑端尚未制作 RefMod。";
        refmodList.append(note);
      } else {
        (data.refmods || []).forEach(item => {
          const row = document.createElement("div");
          row.className = "refmod-row";
          const pick = document.createElement("input");
          pick.type = "checkbox";
          pick.dataset.refmodName = item.name;
          pick.disabled = !jobCapabilities.refmods;
          const name = document.createElement("span");
          name.className = "refmod-name";
          name.textContent = item.name + (item.kb ? " · " + item.kb + " KB" : "");
          const strength = document.createElement("input");
          strength.type = "number";
          strength.min = "0";
          strength.max = "1";
          strength.step = "0.05";
          strength.value = "1";
          strength.dataset.refmodStrength = "1";
          strength.setAttribute("aria-label", item.name + " 强度");
          const copies = document.createElement("input");
          copies.type = "number";
          copies.min = "1";
          copies.max = "4";
          copies.step = "1";
          copies.value = "1";
          copies.dataset.refmodCopies = "1";
          copies.setAttribute("aria-label", item.name + " 重复次数");
          row.append(pick, name, strength, copies);
          refmodList.append(row);
        });
        if (!jobCapabilities.refmods) {
          const note = document.createElement("p");
          note.className = "muted-text";
          note.textContent = "当前 Tela 引擎版本不支持 RefMod。";
          refmodList.append(note);
        }
      }
      if (!(data.dials || []).length) {
        const note = document.createElement("p");
        note.className = "muted-text";
        note.textContent = "模型目录里没有扫描到 Dial 文件。";
        dialList.append(note);
      } else {
        (data.dials || []).forEach(item => {
          const row = document.createElement("div");
          row.className = "dial-row";
          const pick = document.createElement("input");
          pick.type = "checkbox";
          pick.dataset.dialId = item.id;
          pick.disabled = !jobCapabilities.dial;
          const name = document.createElement("span");
          name.className = "dial-name";
          name.textContent = [item.name, item.source_label].filter(Boolean).join(" · ");
          const strength = document.createElement("input");
          strength.type = "number";
          strength.min = "-2";
          strength.max = "2";
          strength.step = "0.05";
          strength.value = "1";
          strength.dataset.dialStrength = "1";
          strength.setAttribute("aria-label", item.name + " 强度");
          const holdLabel = document.createElement("label");
          holdLabel.className = "dial-hold";
          const hold = document.createElement("input");
          hold.type = "checkbox";
          hold.dataset.dialHold = "1";
          hold.disabled = !jobCapabilities.dial;
          holdLabel.append(hold, document.createTextNode("锁定"));
          row.append(pick, name, strength, holdLabel);
          dialList.append(row);
        });
        if (!jobCapabilities.dial) {
          const note = document.createElement("p");
          note.className = "muted-text";
          note.textContent = "当前 Tela 引擎版本不支持 Dial。";
          dialList.append(note);
        }
      }
      const firstPlaceholder = document.createElement("option");
      firstPlaceholder.value = "";
      firstPlaceholder.textContent = (data.images || []).length ? "请选择首帧图片" : "素材库中没有图片";
      first.append(firstPlaceholder);
      const lastPlaceholder = document.createElement("option");
      lastPlaceholder.value = "";
      lastPlaceholder.textContent = "不指定尾帧";
      last.append(lastPlaceholder);
      (data.images || []).forEach(item => {
        for (const target of [first, last]) {
          const option = document.createElement("option");
          option.value = item.id;
          option.dataset.width = item.width == null ? "" : String(item.width);
          option.dataset.height = item.height == null ? "" : String(item.height);
          option.textContent = item.name;
          target.append(option);
        }
      });
      const videoSelect = $("job-reference-video");
      videoSelect.replaceChildren();
      const videoPlaceholder = document.createElement("option");
      videoPlaceholder.value = "";
      videoPlaceholder.textContent = (data.videos || []).length ? "请选择参考视频" : "素材库中没有视频";
      videoSelect.append(videoPlaceholder);
      (data.videos || []).forEach(item => {
        const option = document.createElement("option");
        option.value = item.id;
        option.dataset.duration = item.duration == null ? "" : String(item.duration);
        option.dataset.width = item.width == null ? "" : String(item.width);
        option.dataset.height = item.height == null ? "" : String(item.height);
        option.textContent = item.name + (item.duration ? " · " + Number(item.duration).toFixed(1) + " 秒" : "");
        videoSelect.append(option);
      });
      const videoGrid = $("job-reference-video-grid");
      videoGrid.replaceChildren();
      (data.videos || []).forEach(item => {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "media-card";
        card.dataset.assetId = item.id;
        const thumb = document.createElement("img");
        thumb.loading = "lazy";
        thumb.alt = "";
        thumb.src = "/m/api/assets/" + encodeURIComponent(item.id) + "/poster";
        const name = document.createElement("span");
        name.textContent = item.name;
        const duration = document.createElement("small");
        duration.textContent = item.duration ? Number(item.duration).toFixed(1) + " 秒" : "视频素材";
        card.append(thumb, name, duration);
        card.addEventListener("click", () => {
          videoSelect.value = item.id;
          videoSelect.dispatchEvent(new Event("change", { bubbles: true }));
          paintVideoCards();
        });
        videoGrid.append(card);
      });
      if (!(data.videos || []).length) {
        const empty = document.createElement("p");
        empty.className = "muted-text";
        empty.textContent = "素材库中没有可预览的视频。";
        videoGrid.append(empty);
      }
      function paintVideoCards() {
        videoGrid.querySelectorAll(".media-card").forEach(card => {
          const active = card.dataset.assetId === videoSelect.value;
          card.classList.toggle("selected", active);
          card.setAttribute("aria-pressed", active ? "true" : "false");
        });
      }
      paintVideoCards();
      updateReferenceSelectionCounts();
      function fillFrameCards(container, selectElement, optional) {
        container.replaceChildren();
        if (optional) {
          const none = document.createElement("button");
          none.type = "button";
          none.className = "media-card frame-none";
          none.textContent = "不指定尾帧";
          none.dataset.frameValue = "";
          none.addEventListener("click", () => {
            selectElement.value = "";
            paintFrameCards(container, selectElement);
            updateJobButton();
          });
          container.append(none);
        }
        (data.images || []).forEach(item => {
          const card = document.createElement("button");
          card.type = "button";
          card.className = "media-card";
          card.dataset.frameValue = item.id;
          const thumb = document.createElement("img");
          thumb.loading = "lazy";
          thumb.alt = "";
          thumb.src = "/m/api/assets/" + encodeURIComponent(item.id) + "/poster";
          const name = document.createElement("span");
          name.textContent = item.name;
          card.append(thumb, name);
          card.addEventListener("click", () => {
            selectElement.value = item.id;
            paintFrameCards(container, selectElement);
            updateJobButton();
          });
          container.append(card);
        });
        paintFrameCards(container, selectElement);
      }
      function paintFrameCards(container, selectElement) {
        container.querySelectorAll(".media-card").forEach(card => {
          const active = card.dataset.frameValue === selectElement.value;
          card.classList.toggle("selected", active);
          card.setAttribute("aria-pressed", active ? "true" : "false");
        });
      }
      fillFrameCards($("job-first-frame-grid"), first, false);
      fillFrameCards($("job-last-frame-grid"), last, true);
      const assetCounts = data.asset_counts || {};
      const videoStatus = $("job-video-status");
      if ((data.videos || []).length) {
        text(videoStatus, "已找到 " + data.videos.length + " 段可用视频。素材库共 " +
          (assetCounts.total || 0) + " 项。");
        videoStatus.className = "field-status success";
      } else {
        const rawVideos = assetCounts.video || 0;
        const missing = assetCounts.video_missing || 0;
        text(videoStatus, rawVideos
          ? "检测到 " + rawVideos + " 个视频条目，但 " + missing + " 个文件无法读取。请在电脑端确认素材仍存在，然后刷新素材。"
          : "素材库接口已连接，但没有识别到视频文件。请确认视频已导入小肥猴素材库（MP4、MOV、WEBM、MKV、AVI、M4V），然后刷新。");
        videoStatus.className = "field-status warning";
      }
      const latentStatus = $("job-latent-status");
      const latentCount = (data.latent_upscalers || []).length;
      if (!data.supports_latent_upscale) {
        text(latentStatus, latentCount
          ? "已扫描到 " + latentCount + " 个模型，但当前 Tela 内核没有报告 latent-upscaler 能力。模型选择暂不可用，需要支持该能力的内核。"
          : "当前 Tela 内核没有报告 latent-upscaler 能力；同时尚未扫描到可用模型。");
        latentStatus.className = "field-status warning";
      } else if (!latentCount) {
        text(latentStatus, "Tela 内核支持 latent 二采，但没有扫描到模型。请将 H3 latent 放大模型放入 models/latent_upscale_models 后刷新。");
        latentStatus.className = "field-status warning";
      } else {
        text(latentStatus, "内核支持，已找到 " + latentCount + " 个可用 H3 latent 模型。");
        latentStatus.className = "field-status success";
      }
      text($("job-status"), data.tela_state === "ready"
        ? (usable.length ? "引擎已就绪。可选择 T2V 或使用素材库图片做首尾帧图生视频。" : "模型库中没有可用的主模型。")
        : "Tela 当前状态：" + (data.tela_state || "未知") + "。提交任务后，小肥猴桌面端会自动启动 Tela 并加载模型。");
      restoreJobPreferences();
      renderPromptTemplates();
      updateJobButton();
      saveJobPreferences();
    } catch (error) {
      jobEngineReady = false;
      button.disabled = true;
      const videoSelect = $("job-reference-video");
      videoSelect.replaceChildren(new Option("读取素材库失败", ""));
      text($("job-video-status"), "素材库读取失败：" + (error.message || String(error)) + "。可点击“刷新素材”重试。");
      $("job-video-status").className = "field-status warning";
      const latentSelect = $("job-latent-model");
      latentSelect.replaceChildren(new Option("模型列表读取失败", ""));
      text($("job-latent-status"), "模型列表读取失败：" + (error.message || String(error)));
      $("job-latent-status").className = "field-status warning";
      text($("job-status"), "读取模型列表失败：" + (error.message || String(error)));
    }
  }
  async function reuseHistoryParameters(id) {
    try {
      const result = await api("/m/api/history/" + encodeURIComponent(id) + "/reuse");
      const saved = result.reuse || {};
      if (!saved.model_id || !saved.prompt) throw new Error("历史记录缺少可恢复的基础参数");
      $("job-mode").value = saved.mode || "t2v";
      $("job-mode").dispatchEvent(new Event("change"));
      $("job-prompt").value = saved.prompt;
      $("job-model").value = saved.model_id;
      const oldSize = /^(\d{3,4})x(\d{3,4})$/i.exec(saved.size || "");
      if (oldSize) {
        const oldWidth = Number(oldSize[1]), oldHeight = Number(oldSize[2]), oldRatio = oldWidth / oldHeight;
        const knownRatios = ["9:16", "3:4", "1:1", "4:3", "16:9", "21:9"];
        const closest = knownRatios.map(value => ({ value, delta: Math.abs(oldRatio - value.split(":").map(Number).reduce((x, y) => x / y)) }))
          .sort((x, y) => x.delta - y.delta)[0];
        if (closest && closest.delta < 0.015) {
          $("job-ratio").value = closest.value;
          if (Array.from($("job-side").options).some(option => option.value === String(Math.min(oldWidth, oldHeight)))) $("job-side").value = String(Math.min(oldWidth, oldHeight));
        } else {
          $("job-ratio").value = "custom";
          $("job-width").value = String(oldWidth);
          $("job-height").value = String(oldHeight);
        }
        $("job-ratio").dataset.userSelected = "1";
      }
      $("job-seconds").value = saved.seconds || 6;
      updateOutputControls();
      $("job-steps").value = saved.steps || 6;
      $("job-seed").value = saved.seed == null ? -1 : saved.seed;
      const wanted = new Map((saved.loras || []).map(item => [item.id, item.strength]));
      Array.from($("job-lora").options).forEach(option => { option.selected = wanted.has(option.value); });
      if (wanted.size) {
        const strengths = Array.from(wanted.values());
        $("job-lora-strength").value = strengths[0];
        if (strengths.some(value => Math.abs(value - strengths[0]) > 0.001)) {
          (saved.warnings || (saved.warnings = [])).push("原 LoRA 强度不一致，手机端统一按第一个 LoRA 的强度恢复。");
        }
      }
      $("job-lora").dispatchEvent(new Event("change"));
      const warnings = Array.isArray(saved.warnings) ? saved.warnings : [];
      text($("job-status"), "已恢复基础参数。" + (warnings.length ? " 注意：" + warnings.join("；") : ""));
      $("job-prompt").scrollIntoView({ behavior: "smooth", block: "center" });
    } catch (error) {
      text($("job-status"), "复用失败：" + (error.message || String(error)));
    }
  }
  async function mobileHistoryAction(id, action, starValue) {
    if (action === "delete" && !window.confirm("只从历史列表移除此记录？生成的视频文件不会删除。")) return;
    try {
      const payload = action === "star" ? { id, star: !!starValue } : { id };
      const result = await api("/m/api/history/" + action, payload);
      if (!result.ok) throw new Error(result.error || "历史记录操作失败");
      text($("job-status"), action === "star"
        ? (starValue ? "已收藏历史记录。" : "已取消收藏。")
        : "已从历史列表移除记录，视频文件保留。");
      await refresh();
    } catch (error) {
      text($("job-status"), "历史记录操作失败：" + (error.message || String(error)));
    }
  }
  let refreshInFlight = false;
  let refreshPending = false;
  async function refresh() {
    // Coalesce timer/manual refreshes: never let an older overview response
    // race a newer one and repaint the dashboard with stale task state.
    if (refreshInFlight) {
      refreshPending = true;
      return;
    }
    refreshInFlight = true;
    try {
      const data = await api("/m/api/overview");
      render(data);
      jobEngineReady = !!(data.tela && data.tela.state === "ready");
      updateJobButton();
    } catch (error) {
      $("page-error").textContent = error.message || String(error);
      setConnection("offline", "连接中断");
    } finally {
      refreshInFlight = false;
      if (refreshPending) {
        refreshPending = false;
        void refresh();
      }
    }
  }
  window.addEventListener("mobile-overview-refresh", async () => {
    await refresh();
    await loadJobOptions();
  });
  function startPolling() {
    if (timer) clearInterval(timer);
    timer = setInterval(refresh, 6000);
  }
  async function connect(value) {
    token = value.trim();
    if (!token) throw new Error("请先输入访问令牌。");
    const response = await fetch("/m/api/health", {
      headers: { "Authorization": "Bearer " + token },
      cache: "no-store"
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || !result.ok) throw new Error(result.error || "访问令牌不正确。");
    sessionStorage.setItem(tokenKey, token);
    $("login-panel").hidden = true;
    $("dashboard").hidden = false;
    setConnection("online", "已连接");
    await refresh();
    await loadJobOptions();
    startPolling();
  }
  async function cancelMobileJob(id, current) {
    const message = current
      ? "确定取消正在运行的任务吗？这会停止当前 Tela 进程，下次生成时需要重新启动/加载模型。"
      : "确定从队列中撤掉这个任务吗？";
    if (!window.confirm(message)) return;
    try {
      const response = await fetch("/m/api/jobs/cancel", {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + token,
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify({ id }),
        cache: "no-store"
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) throw new Error(result.error || ("HTTP " + response.status));
      text($("job-status"), current ? "已发出取消请求。Tela 将停止当前任务。" : "已从队列中撤销任务。");
      await refresh();
    } catch (error) {
      text($("job-status"), "取消失败：" + (error.message || String(error)));
    }
  }
  $("cancel-current").addEventListener("click", () => {
    cancelMobileJob($("cancel-current").dataset.jobId, true);
  });
  async function submitMobileJob() {
    const button = $("job-submit");
    const mode = $("job-mode").value;
    const clipStart = Number($("job-clip-start").value);
    const clipEnd = Number($("job-clip-end").value);
    const payload = {
      mode,
      prompt: $("job-prompt").value,
      model_id: $("job-model").value,
      seconds: mode === "ref" ? clipEnd - clipStart : Number($("job-seconds").value),
      size: $("job-size").value,
      steps: Number($("job-steps").value),
      seed: $("job-seed").value.trim() === "" ? -1 : Number($("job-seed").value)
    };
    if (mode === "ref" && $("job-ref-preset").value === "remake") payload.preset = "remake";
    const selectedLoras = Array.from($("job-lora").selectedOptions).map(option => option.value);
    if (selectedLoras.length) {
      payload.loras = selectedLoras.map(id => ({
        id,
        strength: Number($("job-lora-strength").value)
      }));
    }
    if ($("job-sampler").value) payload.sampler = $("job-sampler").value;
    const shiftVideoText = $("job-shift-video").value.trim();
    const shiftAudioText = $("job-shift-audio").value.trim();
    if (shiftVideoText !== "" || shiftAudioText !== "") {
      payload.shift_video = shiftVideoText === "" ? null : Number(shiftVideoText);
      payload.shift_audio = shiftAudioText === "" ? null : Number(shiftAudioText);
    }
    if ($("job-cfg").value.trim() !== "") payload.cfg = Number($("job-cfg").value);
    if ($("job-negative").value.trim()) payload.prompt_neg = $("job-negative").value.trim();
    if ($("job-window-frames").value) payload.window_frames = Number($("job-window-frames").value);
    if (payload.mode === "fl") {
      payload.first_frame_id = $("job-first-frame").value;
      if ($("job-last-frame").value) payload.last_frame_id = $("job-last-frame").value;
    } else if (payload.mode === "ref") {
      payload.reference_video_id = $("job-reference-video").value;
      payload.clip_start = clipStart;
      payload.clip_end = clipEnd;
      const selectedPersonInputs = Array.from($("job-person-images").querySelectorAll('input[data-asset-group="person"]:checked'));
      payload.person_image_ids = selectedPersonInputs.map(input => input.value);
      if (jobCapabilities.referenceImageOptions) {
        payload.reference_image_size = $("job-reference-image-size").value;
        payload.person_prompt_only_ids = Array.from($("job-person-images").querySelectorAll("input[data-person-prompt-only]:checked"))
          .map(input => input.dataset.personPromptOnly);
      }
      payload.looks = selectedPersonInputs.map(input => currentLookForRow(input.closest(".person-asset-option")));
      const selectedExtraVideoInputs = Array.from($("job-extra-videos").querySelectorAll('input[data-asset-group="extra-video"]:checked'));
      payload.additional_video_ids = selectedExtraVideoInputs.map(input => input.value);
      const videoOptions = [];
      const mainVideoSize = $("job-reference-video-size").value;
      const mainVideoWindows = $("job-reference-video-windows").value.trim();
      if (mainVideoSize || mainVideoWindows) videoOptions.push({
        asset_id: payload.reference_video_id, size: mainVideoSize, windows: mainVideoWindows
      });
      selectedExtraVideoInputs.forEach(input => {
        const wrapper = input.closest(".video-asset-option");
        const size = wrapper.querySelector("[data-video-size]").value;
        const windows = wrapper.querySelector("[data-video-windows]").value.trim();
        if (size || windows) videoOptions.push({ asset_id: input.value, size, windows });
      });
      if (videoOptions.length) payload.video_options = videoOptions;
      payload.audio_reference_ids = Array.from($("job-audio-references").querySelectorAll("input:checked")).map(input => input.value);
      if (payload.person_image_ids.length > 12 || payload.additional_video_ids.length > 3 || payload.audio_reference_ids.length > 3) {
        text($("job-status"), "参考素材数量超过限制。");
        return;
      }
      payload.audio_mode = $("job-audio-mode").value;
      if ($("job-audio-window-enabled").checked) {
        payload.audio_window = {
          start: Number($("job-audio-window-start").value),
          end: $("job-audio-window-end").value.trim() === "" ? clipEnd - clipStart : Number($("job-audio-window-end").value)
        };
      }
      payload.expand_prompt = $("job-expand-prompt").checked;
      if ($("job-autofix").checked) payload.autofix = true;
      if ($("job-face-blur").value) payload.blur = $("job-face-blur").value;
      const selectedRefmodsForJob = Array.from($("job-refmods-list").querySelectorAll("input[data-refmod-name]:checked"));
      if (mode === "ref" && selectedRefmodsForJob.length) {
        payload.refmods = selectedRefmodsForJob.map(input => ({
          name: input.dataset.refmodName,
          strength: Number(input.closest(".refmod-row").querySelector("[data-refmod-strength]").value),
          copies: Number(input.closest(".refmod-row").querySelector("[data-refmod-copies]").value)
        }));
      }
      const inpaintMode = $("job-inpaint-mode").value;
      if (inpaintMode) {
        payload.inpaint = {
          mode: inpaintMode,
          denoise: Number($("job-inpaint-denoise").value),
          grow: Number($("job-mask-grow").value),
          feather: Number($("job-mask-feather").value),
          invert: $("job-mask-invert").checked,
          facefix: $("job-facefix").checked
        };
        if (inpaintMode === "mask") payload.inpaint.mask_id = $("job-mask-asset").value;
      }
    }
    if ($("job-latent-enabled").checked) {
      payload.latent = {
        model_id: $("job-latent-model").value,
        scale: Number($("job-latent-scale").value),
        mode: $("job-latent-mode").value
      };
      if (payload.latent.mode === "split") {
        payload.latent.s1 = Number($("job-latent-s1").value);
        payload.latent.s2 = Number($("job-latent-s2").value);
      } else if (payload.latent.mode === "refine") {
        payload.latent.denoise = Number($("job-latent-denoise").value);
      }
    }
    const selectedDialsForJob = Array.from($("job-dials-list").querySelectorAll("input[data-dial-id]:checked"));
    if (selectedDialsForJob.length) {
      payload.dials = selectedDialsForJob.map(input => ({
        id: input.dataset.dialId,
        strength: Number(input.closest(".dial-row").querySelector("[data-dial-strength]").value),
        hold: input.closest(".dial-row").querySelector("[data-dial-hold]").checked
      }));
    }
    if ($("job-upscale-enabled").checked) {
      payload.ups = { name: $("job-upscale-model").value };
      if (payload.ups.name.startsWith("relayvsr")) {
        payload.ups.detail = Number($("job-upscale-detail").value);
        if ($("job-upscale-interval").value.trim() !== "") payload.ups.interval = Number($("job-upscale-interval").value);
      } else {
        payload.ups.cfix = $("job-upscale-cfix").value;
        payload.ups.tile = Number($("job-upscale-tile").value);
      }
    }
    if ($("job-controlnet-enabled").checked) {
      payload.controlnet = {
        model_id: $("job-controlnet-model").value,
        media_mode: $("job-controlnet-source").value,
        strength: Number($("job-controlnet-strength").value),
        start: Number($("job-controlnet-start").value),
        end: Number($("job-controlnet-end").value)
      };
      if (payload.controlnet.media_mode === "asset") payload.controlnet.media_id = $("job-controlnet-media").value;
    }
    button.disabled = true;
    text($("job-status"), "正在提交任务，正在检查模型和引擎状态…");
    try {
      const response = await fetch("/m/api/jobs", {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + token,
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify(payload),
        cache: "no-store"
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) throw new Error(result.error || ("HTTP " + response.status));
      const modeLabel = result.mode === "fl" ? "首尾帧图生视频" : result.mode === "ref" ? "参考视频生成" : "文本转视频";
      text($("job-status"), "已加入生成队列。任务编号：" + result.id + " · " + modeLabel + " · " + result.model + (result.lora ? " · LoRA " + result.lora : "") + " · " + result.frames + " 帧，目标 " + result.seconds + " 秒。");
      await refresh();
    } catch (error) {
      text($("job-status"), "提交失败：" + (error.message || String(error)));
    } finally {
      updateJobButton();
    }
  }
  $("job-refmod-build").addEventListener("click", async () => {
    const button = $("job-refmod-build");
    const name = $("job-refmod-new-name").value.trim();
    const concept = $("job-refmod-concept").value;
    const description = $("job-refmod-description").value.trim();
    const imageIds = Array.from($("job-refmod-build-images").querySelectorAll('input[data-asset-group="refmod-build"]:checked')).map(input => input.value);
    if (!/^[A-Za-z0-9_-]{1,48}$/.test(name)) {
      text($("job-status"), "RefMod 名称只能使用英文字母、数字、下划线和短横线，最长 48 位。");
      return;
    }
    if (imageIds.length < 1 || imageIds.length > 8) {
      text($("job-status"), "制作 RefMod 需要选择 1 到 8 张图片。");
      return;
    }
    button.disabled = true;
    text($("job-status"), "正在制作 RefMod。此过程会占用显卡，请勿关闭小肥猴。");
    try {
      const response = await fetch("/m/api/refmods/build", {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + token,
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify({ name, concept, description, image_ids: imageIds }),
        cache: "no-store"
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) throw new Error(result.error || ("HTTP " + response.status));
      $("job-refmod-new-name").value = "";
      $("job-refmod-description").value = "";
      $("job-refmod-build-images").querySelectorAll('input[data-asset-group="refmod-build"]').forEach(input => { input.checked = false; });
      await loadJobOptions();
      const created = Array.from($("job-refmods-list").querySelectorAll("input[data-refmod-name]"))
        .find(input => input.dataset.refmodName === result.refmod.name);
      if (created) created.checked = true;
      updateJobButton();
      text($("job-status"), "RefMod 已制作并加入列表：" + result.refmod.name + " · " + result.refmod.kb + " KB。");
    } catch (error) {
      text($("job-status"), error.message || String(error));
    } finally {
      button.disabled = false;
    }
  });
  $("job-refmod-build-images").addEventListener("change", updateJobButton);
  $("job-extra-videos").addEventListener("change", event => {
    const input = event.target;
    if (input instanceof HTMLInputElement && input.dataset.assetGroup === "extra-video") {
      const wrapper = input.closest(".video-asset-option");
      if (wrapper) wrapper.querySelectorAll("[data-video-size], [data-video-windows]").forEach(control => { control.disabled = !input.checked; });
    }
    updateJobButton();
  });
  $("job-extra-videos").addEventListener("input", updateJobButton);
  function syncPersonLookControls() {
    const selected = Array.from($("job-person-images").querySelectorAll('input[data-asset-group="person"]:checked'));
    const firstId = selected[0]?.value || "";
    $("job-person-images").querySelectorAll(".person-asset-option").forEach(row => {
      const selectedInput = row.querySelector('input[data-asset-group="person"]');
      const promptOnly = row.querySelector("[data-person-prompt-only]");
      const scene = row.querySelector("[data-person-scene]");
      if (promptOnly) promptOnly.disabled = !jobCapabilities.referenceImageOptions || !selectedInput.checked;
      if (scene) {
        scene.disabled = !selectedInput.checked || selectedInput.value === firstId;
        if (scene.disabled) scene.checked = false;
      }
    });
  }
  $("job-person-images").addEventListener("change", event => {
    const input = event.target;
    if (input instanceof HTMLInputElement && input.dataset.assetGroup === "person") syncPersonLookControls();
    updateJobButton();
  });
  $("job-person-images").addEventListener("input", updateJobButton);
  $("job-reference-image-size").addEventListener("change", updateJobButton);
  $("job-reference-video-size").addEventListener("change", updateJobButton);
  $("job-reference-video-windows").addEventListener("input", updateJobButton);
  $("job-refmod-build-images").addEventListener("input", updateJobButton);
  $("job-refmod-new-name").addEventListener("input", updateJobButton);
  $("job-template").addEventListener("change", () => { $("job-template-apply").disabled = !$("job-template").value; });
  $("job-template-apply").addEventListener("click", () => {
    const mode = $("job-mode").value, value = $("job-template").value;
    let template = null;
    if (value.startsWith("builtin:")) template = (MOBILE_TEMPLATES[mode] || [])[Number(value.slice(8))];
    if (value.startsWith("custom:")) {
      try { template = (JSON.parse(localStorage.getItem("h3tela-mobile-templates") || "{}")[mode] || [])[Number(value.slice(7))]; } catch (_) {}
      if (template && !Array.isArray(template)) template = [template.name, template.text];
    }
    if (!template) return;
    if ($("job-prompt").value.trim() && !window.confirm("套用模板会替换当前提示词，是否继续？")) return;
    $("job-prompt").value = template[1];
    $("job-prompt").dispatchEvent(new Event("input", { bubbles: true }));
    text($("job-prompt-hint"), "已套用模板：" + template[0]);
  });
  $("job-template-save").addEventListener("click", () => {
    const prompt = $("job-prompt").value.trim();
    if (!prompt) { text($("job-prompt-hint"), "先填写提示词，再保存为模板。"); return; }
    const name = window.prompt("给这个提示词模板起个名字：", prompt.slice(0, 16));
    if (!name || !name.trim()) return;
    let all = {};
    try { all = JSON.parse(localStorage.getItem("h3tela-mobile-templates") || "{}"); } catch (_) {}
    const mode = $("job-mode").value;
    all[mode] = Array.isArray(all[mode]) ? all[mode] : [];
    all[mode].push({ name: name.trim().slice(0, 40), text: prompt });
    localStorage.setItem("h3tela-mobile-templates", JSON.stringify(all));
    renderPromptTemplates();
    text($("job-prompt-hint"), "已保存到本机：" + name.trim());
  });
  $("job-prompt-preview").addEventListener("click", async () => {
    const prompt = $("job-prompt").value.trim();
    if (!prompt) { text($("job-prompt-hint"), "先填写提示词，再预览。"); return; }
    const modal = $("prompt-preview-modal");
    const preview = $("prompt-preview-text");
    const note = $("prompt-preview-note");
    modal.hidden = false;
    preview.textContent = "正在生成预览…";
    text(note, "正在调用小肥猴现有的提示词扩写逻辑。");
    try {
      const mode = $("job-mode").value;
      const people = selectedPersonInputs();
      const result = await api("/m/api/prompt-preview", {
        mode, prompt,
        reference_video_id: $("job-reference-video").value,
        person_image_ids: people.map(input => input.value),
        additional_video_ids: Array.from($("job-extra-videos").querySelectorAll('input[data-asset-group="extra-video"]:checked')).map(input => input.value),
        audio_reference_ids: Array.from($("job-audio-references").querySelectorAll('input[data-asset-group="audio"]:checked')).map(input => input.value),
        audio_mode: $("job-audio-mode").value,
        looks: selectedLooks()
      });
      preview.textContent = result.prompt || prompt;
      text(note, result.expanded ? "以下为小肥猴自动扩写后准备发送给 Tela 的提示词。" : "当前模式不会自动扩写，以下为实际提交的原始提示词。");
    } catch (error) {
      preview.textContent = "预览失败：" + (error.message || String(error));
      text(note, "检查所选素材是否仍在素材库中，然后重试。");
    }
  });
  $("prompt-preview-close").addEventListener("click", () => { $("prompt-preview-modal").hidden = true; });
  $("prompt-preview-modal").addEventListener("click", event => { if (event.target === $("prompt-preview-modal")) $("prompt-preview-modal").hidden = true; });
  $("prompt-preview-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("prompt-preview-text").textContent);
      text($("prompt-preview-note"), "已复制最终提示词。");
    } catch (_) { text($("prompt-preview-note"), "浏览器不允许自动复制，请长按预览内容手动复制。"); }
  });
  $("job-submit").addEventListener("click", submitMobileJob);
  $("job-dials-list").addEventListener("change", event => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.dataset.dialId || !input.checked) {
      updateJobButton();
      return;
    }
    const checked = $("job-dials-list").querySelectorAll("input[data-dial-id]:checked");
    if (checked.length > 8) {
      input.checked = false;
      text($("job-status"), "Dial 最多选择 8 个。");
    }
    updateJobButton();
  });
  $("job-dials-list").addEventListener("input", updateJobButton);
  $("job-refmods-list").addEventListener("change", event => {
    const input = event.target;
    if (input instanceof HTMLInputElement && input.dataset.refmodName && input.checked) {
      const checked = $("job-refmods-list").querySelectorAll("input[data-refmod-name]:checked");
      if (checked.length > 8) {
        input.checked = false;
        text($("job-status"), "RefMod 最多选择 8 个。");
      }
    }
    updateJobButton();
  });
  $("job-refmods-list").addEventListener("input", updateJobButton);
  $("job-mode").addEventListener("change", () => { renderPromptTemplates(); updateJobButton(); });
  $("job-ratio").addEventListener("change", () => { $("job-ratio").dataset.userSelected = "1"; updateJobButton(); });
  ["job-side", "job-width", "job-height"].forEach(id => {
    $(id).addEventListener("input", updateJobButton);
    $(id).addEventListener("change", updateJobButton);
  });
  document.querySelectorAll(".mode-card").forEach(card => {
    card.addEventListener("click", () => {
      $("job-mode").value = card.dataset.mode;
      renderPromptTemplates();
      updateJobButton();
    });
  });
  function activateMobileTab(tab) {
    document.querySelectorAll("[data-tab-panel]").forEach(panel => {
      panel.hidden = panel.dataset.tabPanel !== tab;
    });
    document.querySelectorAll("[data-tab]").forEach(button => {
      const active = button.dataset.tab === tab;
      button.classList.toggle("active", active);
      button.setAttribute("aria-current", active ? "page" : "false");
    });
    try { sessionStorage.setItem("h3tela-mobile-tab", tab); } catch (_) {}
    // Revalidate after switching between Enhance and Parameters. On mobile
    // browsers, native controls can update their value before the tab switch
    // without consistently dispatching the same input/change sequence.
    if (typeof updateJobButton === "function") updateJobButton();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  document.querySelectorAll("[data-tab]").forEach(button => {
    button.addEventListener("click", () => activateMobileTab(button.dataset.tab));
  });
  activateMobileTab("create");
  $("job-assets-refresh").addEventListener("click", async () => {
    const button = $("job-assets-refresh");
    button.disabled = true;
    text($("job-video-status"), "正在重新读取素材库…");
    $("job-video-status").className = "field-status";
    try {
      await loadJobOptions();
    } finally {
      button.disabled = false;
    }
  });
  $("job-ref-preset").addEventListener("change", updateJobButton);
  ["job-inpaint-mode", "job-mask-asset", "job-inpaint-denoise", "job-mask-grow",
   "job-mask-feather", "job-mask-invert", "job-facefix", "job-controlnet-enabled",
   "job-controlnet-model", "job-controlnet-source", "job-controlnet-media",
   "job-controlnet-strength", "job-controlnet-start", "job-controlnet-end",
   "job-latent-enabled", "job-latent-model", "job-latent-scale", "job-latent-mode",
   "job-latent-s1", "job-latent-s2", "job-latent-denoise",
   "job-upscale-enabled", "job-upscale-model", "job-upscale-detail",
   "job-upscale-interval", "job-upscale-cfix", "job-upscale-tile",
   "job-audio-mode", "job-audio-window-enabled", "job-audio-window-start",
   "job-audio-window-end", "job-seconds", "job-window-frames", "job-ref-preset",
   "job-autofix", "job-face-blur", "job-shift-video", "job-shift-audio"].forEach(id => {
    $(id).addEventListener("change", updateJobButton);
    $(id).addEventListener("input", updateJobButton);
  });
  $("job-model").addEventListener("change", updateJobButton);
  $("job-first-frame").addEventListener("change", updateJobButton);
  $("job-reference-video").addEventListener("change", () => {
    updateReferenceSelectionCounts();
    $("job-reference-video-grid").querySelectorAll(".media-card").forEach(card => {
      const active = card.dataset.assetId === $("job-reference-video").value;
      card.classList.toggle("selected", active);
      card.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const duration = Number(($("job-reference-video").selectedOptions[0] || {}).dataset.duration);
    loadReferenceVideoPreview();
    if (Number.isFinite(duration) && duration > 0) {
      $("job-clip-start").value = "0";
      $("job-clip-end").value = String(Math.min(6, duration, 60));
    }
    updateJobButton();
  });
  $("job-clip-start").addEventListener("input", updateJobButton);
  $("job-clip-end").addEventListener("input", updateJobButton);
  $("job-video-trim-all").addEventListener("click", () => {
    const duration = Number(($("job-reference-video").selectedOptions[0] || {}).dataset.duration);
    if (!(duration > 0)) return;
    $("job-clip-start").value = "0";
    $("job-clip-end").value = String(duration);
    updateJobButton();
  });
  const previewVideo = $("job-video-preview");
  const previewSeek = $("job-video-seek");
  previewVideo.addEventListener("loadedmetadata", () => {
    const actualDuration = Number(previewVideo.duration);
    if (Number.isFinite(actualDuration) && actualDuration > 0) {
      const option = $("job-reference-video").selectedOptions[0];
      if (option) option.dataset.duration = String(actualDuration);
      $("job-video-duration-label").textContent = formatVideoTime(actualDuration);
      $("job-clip-start").max = String(actualDuration);
      $("job-clip-end").max = String(actualDuration);
      previewVideo.currentTime = Math.min(Number($("job-clip-start").value) || 0, actualDuration);
      updateJobButton();
    }
    syncVideoPreviewTime();
  });
  previewVideo.addEventListener("timeupdate", () => {
    const end = Number($("job-clip-end").value);
    if (previewVideo.currentTime >= end && !previewVideo.paused) {
      previewVideo.pause();
      previewVideo.currentTime = Math.max(0, Number($("job-clip-start").value) || 0);
    }
    syncVideoPreviewTime();
  });
  previewVideo.addEventListener("play", () => { $("job-video-play-toggle").textContent = "暂停"; });
  previewVideo.addEventListener("pause", () => { $("job-video-play-toggle").textContent = "播放"; });
  previewSeek.addEventListener("input", () => {
    const target = Math.max(0, Math.min(Number(previewVideo.duration) || Number(previewSeek.max), Number(previewSeek.value)));
    if (Number.isFinite(target)) previewVideo.currentTime = target;
    syncVideoPreviewTime();
  });
  $("job-video-play-toggle").addEventListener("click", () => {
    if (!previewVideo.src) return;
    if (previewVideo.paused) {
      const start = Number($("job-clip-start").value) || 0;
      const end = Number($("job-clip-end").value) || Number(previewVideo.duration);
      if (previewVideo.currentTime < start || previewVideo.currentTime >= end) previewVideo.currentTime = start;
      previewVideo.play().catch(() => {});
    } else previewVideo.pause();
  });
  const nudgePreviewFrame = direction => {
    if (!previewVideo.src) return;
    previewVideo.pause();
    const duration = Number(previewVideo.duration) || Number(previewSeek.max) || 0;
    previewVideo.currentTime = Math.max(0, Math.min(duration, previewVideo.currentTime + direction / 24));
    syncVideoPreviewTime();
  };
  $("job-video-frame-back").addEventListener("click", () => nudgePreviewFrame(-1));
  $("job-video-frame-forward").addEventListener("click", () => nudgePreviewFrame(1));
  $("job-video-mark-start").addEventListener("click", () => {
    const current = Number(previewVideo.currentTime) || 0;
    const end = Number($("job-clip-end").value) || 0;
    if (current >= end - 1) {
      text($("job-video-trim-note"), "开始点必须至少比结束点早 1 秒。");
      return;
    }
    $("job-clip-start").value = current.toFixed(3);
    updateJobButton();
  });
  $("job-video-mark-end").addEventListener("click", () => {
    const current = Number(previewVideo.currentTime) || 0;
    const start = Number($("job-clip-start").value) || 0;
    if (current <= start + 1) {
      text($("job-video-trim-note"), "结束点必须至少比开始点晚 1 秒。");
      return;
    }
    $("job-clip-end").value = current.toFixed(3);
    updateJobButton();
  });
  const previewStage = $("job-video-preview-stage");
  $("job-video-preview-expand").addEventListener("click", () => {
    previewStage.classList.add("expanded");
    $("job-video-preview-close").hidden = false;
  });
  const closePreview = () => {
    previewStage.classList.remove("expanded");
    $("job-video-preview-close").hidden = true;
  };
  $("job-video-preview-close").addEventListener("click", closePreview);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && previewStage.classList.contains("expanded")) closePreview();
  });
  const videoTrimTrack = $("job-video-trim-track");
  videoTrimTrack.addEventListener("pointerdown", event => {
    const duration = Number(videoTrimTrack.dataset.duration);
    if (!(duration > 0)) return;
    const handle = event.target.closest("[data-trim-handle]");
    const start = Number($("job-clip-start").value), end = Number($("job-clip-end").value);
    const rect = videoTrimTrack.getBoundingClientRect();
    const timeAt = clientX => Math.max(0, Math.min(duration, (clientX - rect.left) / rect.width * duration));
    let mode = handle ? handle.dataset.trimHandle : "end";
    if (!handle) {
      const time = timeAt(event.clientX);
      mode = time >= start && time <= end
        ? "move"
        : Math.abs(time - start) <= Math.abs(time - end) ? "start" : "end";
    }
    const initialTime = timeAt(event.clientX);
    const initialStart = start, initialEnd = end;
    videoTrimTrack.setPointerCapture(event.pointerId);
    const move = moveEvent => {
      const time = timeAt(moveEvent.clientX);
      if (mode === "start") $("job-clip-start").value = String(Math.min(time, Number($("job-clip-end").value) - 1));
      else if (mode === "end") $("job-clip-end").value = String(Math.max(time, Number($("job-clip-start").value) + 1));
      else {
        const delta = time - initialTime, length = initialEnd - initialStart;
        const nextStart = Math.max(0, Math.min(duration - length, initialStart + delta));
        $("job-clip-start").value = String(nextStart);
        $("job-clip-end").value = String(nextStart + length);
      }
      updateJobButton();
    };
    const finish = () => {
      videoTrimTrack.removeEventListener("pointermove", move);
      videoTrimTrack.removeEventListener("pointerup", finish);
      videoTrimTrack.removeEventListener("pointercancel", finish);
    };
    videoTrimTrack.addEventListener("pointermove", move);
    videoTrimTrack.addEventListener("pointerup", finish);
    videoTrimTrack.addEventListener("pointercancel", finish);
    event.preventDefault();
  });
  document.addEventListener("change", event => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || input.type !== "checkbox" || !input.dataset.assetGroup || !input.checked) return;
    const group = input.dataset.assetGroup;
    const limit = Number(input.dataset.assetLimit || 1);
    const checked = document.querySelectorAll('input[data-asset-group="' + group + '"]:checked');
    if (checked.length > limit) {
      input.checked = false;
      text($("job-status"), "该类参考素材最多选择 " + limit + " 个。");
    }
    if (group === "person") updateReferenceSelectionCounts();
  });
  document.addEventListener("change", event => {
    if (event.target instanceof HTMLInputElement && event.target.dataset.assetGroup === "person") updateReferenceSelectionCounts();
  });
  $("job-lora").addEventListener("change", () => {
    $("job-lora-strength").disabled = $("job-lora").selectedOptions.length === 0;
  });
  function uploadFile(file) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/m/api/upload");
      xhr.setRequestHeader("Authorization", "Bearer " + token);
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
      xhr.upload.addEventListener("progress", event => {
        if (event.lengthComputable) {
          text($("upload-status"), file.name + " · " + Math.round(event.loaded / event.total * 100) + "%");
        }
      });
      xhr.addEventListener("load", () => {
        let result = {};
        try { result = JSON.parse(xhr.responseText || "{}"); } catch (_) {}
        if (xhr.status >= 200 && xhr.status < 300 && result.ok) resolve(result);
        else reject(new Error(result.error || ("上传失败，HTTP " + xhr.status)));
      });
      xhr.addEventListener("error", () => reject(new Error("网络中断，上传未完成。")));
      xhr.addEventListener("abort", () => reject(new Error("上传已取消。")));
      xhr.send(file);
    });
  }
  $("upload-start").addEventListener("click", async () => {
    const files = Array.from($("upload-files").files || []);
    if (!files.length) {
      text($("upload-status"), "请先选择要上传的文件。");
      return;
    }
    $("upload-start").disabled = true;
    let completed = 0;
    try {
      for (const file of files) {
        if (file.size > 256 * 1024 * 1024) throw new Error(file.name + " 超过 256 MB 限制。");
        text($("upload-status"), "准备上传：" + file.name);
        const result = await uploadFile(file);
        completed += 1;
        text($("upload-status"), "已上传 " + completed + "/" + files.length + "：" + result.name + (result.dup ? "（素材库已有相同文件）" : ""));
      }
      $("upload-files").value = "";
      await refresh();
      await loadJobOptions();
      text($("upload-status"), "上传完成，共 " + completed + " 个文件。");
    } catch (error) {
      text($("upload-status"), error.message || String(error));
    } finally {
      $("upload-start").disabled = false;
    }
  });
  $("theme-toggle").addEventListener("click", cycleTheme);
  readThemePreference();
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => {
    if ((document.documentElement.dataset.theme || "system") === "system") readThemePreference();
  });
  $("connect").addEventListener("click", async () => {
    $("login-error").textContent = "";
    $("connect").disabled = true;
    try { await connect($("token").value); }
    catch (error) { $("login-error").textContent = error.message || String(error); }
    finally { $("connect").disabled = false; }
  });
  $("token").addEventListener("keydown", event => {
    if (event.key === "Enter") $("connect").click();
  });
  $("history-filter").addEventListener("change", () => {
    historyFilter = $("history-filter").value;
    historyLimit = 8;
    refresh();
  });
  $("history-more").addEventListener("click", () => {
    historyLimit += 8;
    refresh();
  });
  $("refresh").addEventListener("click", async () => {
    await refresh();
    await loadJobOptions();
  });
  $("disconnect").addEventListener("click", () => {
    if (token) fetch("/m/api/logout", {
      headers: { "Authorization": "Bearer " + token },
      cache: "no-store"
    }).catch(() => {});
    if (timer) clearInterval(timer);
    timer = null;
    token = "";
    sessionStorage.removeItem(tokenKey);
    $("dashboard").hidden = true;
    $("login-panel").hidden = false;
    $("token").value = "";
    $("page-error").textContent = "";
    setConnection("muted", "未连接");
  });
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/mobile/sw.js", { scope: "/mobile/" }).catch(() => {});
  }
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    deferredInstallPrompt = event;
    $("install-app").hidden = false;
  });
  $("install-app").addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice.catch(() => null);
    deferredInstallPrompt = null;
    $("install-app").hidden = true;
  });
  window.addEventListener("appinstalled", () => {
    deferredInstallPrompt = null;
    $("install-app").hidden = true;
  });
  if (token) {
    connect(token).catch(() => {
      sessionStorage.removeItem(tokenKey);
      token = "";
      $("login-panel").hidden = false;
      $("dashboard").hidden = true;
      $("login-error").textContent = "上次会话已失效，请重新输入访问令牌。";
    });
  }
})();
