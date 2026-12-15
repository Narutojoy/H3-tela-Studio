/* Mobile Studio UX refinement: desktop-aligned controls, existing payload fields preserved. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const make = (tag, cls, text) => { const el=document.createElement(tag); if(cls)el.className=cls; if(text!==undefined)el.textContent=text; return el; };

  function splitLookGroups() {
    document.querySelectorAll(".person-look-meta").forEach(panel => {
      if(panel.dataset.splitReady)return;
      const groups=Array.from(panel.querySelectorAll(":scope > .look-field-group"));
      if(groups.length<2)return;
      panel.dataset.splitReady="1";
      const nav=make("div","look-category-tabs");
      ["人物","环境"].forEach((name,index)=>{
        const button=make("button",index===0?"active":"",name); button.type="button";
        button.setAttribute("aria-pressed",index===0?"true":"false");
        button.addEventListener("click",()=>{
          groups.forEach((node,i)=>node.hidden=i!==index);
          Array.from(nav.children).forEach((node,i)=>{node.classList.toggle("active",i===index);node.setAttribute("aria-pressed",i===index?"true":"false");});
        });
        nav.append(button); groups[index].hidden=index!==0;
      });
      panel.insertBefore(nav,groups[0]);
    });
  }

  function setupLoraPicker() {
    const native=$("job-lora"); if(!native||native.dataset.customPicker)return;
    native.dataset.customPicker="1"; native.classList.add("native-lora-select");
    const root=make("div","lora-picker"), trigger=make("button","lora-picker-trigger");
    trigger.type="button"; trigger.setAttribute("aria-expanded","false");
    const summary=make("span","lora-picker-summary","选择 LoRA"), caret=make("span","lora-picker-caret","⌄");
    trigger.append(summary,caret);
    const pop=make("div","lora-picker-popover"); pop.hidden=true;
    const search=make("input","lora-picker-search"); search.type="search"; search.placeholder="搜索 LoRA 名称"; search.setAttribute("aria-label","搜索 LoRA");
    const count=make("p","lora-picker-count","最多选择 8 个"), options=make("div","lora-picker-options"), chips=make("div","lora-selected");
    pop.append(search,count,options); root.append(chips,trigger,pop); native.insertAdjacentElement("afterend",root);
    const selected=()=>Array.from(native.options).filter(o=>o.selected);
    const refresh=()=>{
      const chosen=selected(); summary.textContent=chosen.length?"已选择 "+chosen.length+" 个 LoRA":"选择 LoRA";
      count.textContent=chosen.length+"/8 个已选 · 最多选择 8 个"; chips.replaceChildren();
      chosen.forEach(option=>{
        const chip=make("span","lora-chip"), name=make("span","",option.textContent), remove=make("button","","×");
        remove.type="button"; remove.setAttribute("aria-label","移除 "+option.textContent);
        remove.addEventListener("click",()=>{option.selected=false;native.dispatchEvent(new Event("change",{bubbles:true}));refresh();});
        chip.append(name,remove);chips.append(chip);
      });
      options.replaceChildren();
      Array.from(native.options).forEach(option=>{
        const label=make("label","lora-option");if(option.selected)label.classList.add("selected");
        const check=document.createElement("input");check.type="checkbox";check.checked=option.selected;check.disabled=!option.selected&&chosen.length>=8;
        label.append(check,make("span","",option.textContent));
        label.hidden=!!search.value&&!option.textContent.toLowerCase().includes(search.value.toLowerCase());
        check.addEventListener("change",()=>{option.selected=check.checked;native.dispatchEvent(new Event("change",{bubbles:true}));refresh();});
        options.append(label);
      });
      $("job-lora-strength").disabled=chosen.length===0;
    };
    trigger.addEventListener("click",()=>{pop.hidden=!pop.hidden;trigger.setAttribute("aria-expanded",pop.hidden?"false":"true");if(!pop.hidden)search.focus();});
    search.addEventListener("input",refresh);
    document.addEventListener("click",event=>{if(!root.contains(event.target)){pop.hidden=true;trigger.setAttribute("aria-expanded","false");}});
    native.addEventListener("change",refresh);new MutationObserver(refresh).observe(native,{childList:true});refresh();
  }

  function setupMoreSettings() {
    const enhance=document.querySelector('[data-tab-panel="enhance"]'), params=document.querySelector('[data-tab-panel="params"]');
    const group=enhance&&enhance.querySelector(".enhancement-group");
    if(!enhance||!params||!group||enhance.dataset.desktopTabs)return;
    enhance.dataset.desktopTabs="1";
    const nav=make("div","more-settings-tabs"),content=make("div","more-settings-content"),panes={};
    const keys=["sampling","upscale","controlnet","longvideo"],labels=["采样","放大","ControlNet","长视频"];
    keys.forEach((key,i)=>{
      const button=make("button",i===0?"active":"",labels[i]);button.type="button";button.setAttribute("aria-pressed",i===0?"true":"false");
      const pane=make("section","more-settings-pane");pane.hidden=i!==0;pane.dataset.settingsPane=key;
      button.addEventListener("click",()=>{keys.forEach(k=>panes[k].hidden=k!==key);Array.from(nav.children).forEach((b,j)=>{b.classList.toggle("active",j===i);b.setAttribute("aria-pressed",j===i?"true":"false");});});
      nav.append(button);content.append(pane);panes[key]=pane;
    });
    const sampler=$("job-sampler"),sample=sampler&&sampler.closest("details.advanced-options");
    if(sample){const title=sample.querySelector("summary");if(title)title.textContent="采样参数";panes.sampling.append(sample);}
    const stepsLabel=params.querySelector('label[for="job-steps"]'),stepsInput=$("job-steps");
    if(stepsLabel&&stepsInput){const wrap=make("div","settings-field");wrap.append(stepsLabel,stepsInput);panes.sampling.append(wrap);}
    const longVideo=$("job-longvideo-settings");
    if(longVideo)panes.longvideo.append(longVideo);
    const control=Array.from(group.querySelectorAll("details")).find(d=>/ControlNet/.test((d.querySelector("summary")||{}).textContent||""));
    if(control)panes.controlnet.append(control);
    Array.from(group.querySelectorAll("details")).filter(d=>/latent 二采放大|像素超分/.test((d.querySelector("summary")||{}).textContent||"")).forEach(d=>panes.upscale.append(d));
    const modelSelect=$("job-model"),refmod=$("job-refmod-settings"),dial=$("job-dial-settings");
    if(modelSelect&&refmod){modelSelect.insertAdjacentElement("afterend",refmod);}
    if(refmod&&dial){refmod.insertAdjacentElement("afterend",dial);}
    const heading=group.querySelector(".group-heading");if(heading)heading.remove();
    group.prepend(nav,content);group.append(make("p","muted-text","参数分组与小肥猴桌面端保持一致，具体可用项由当前 Tela 内核能力决定。"));
  }

  function collapseReferenceGroups() {
    const specs=[
      ["job-reference-video-grid","参考视频素材（必选）",true,1],
      ["job-person-images","人物参考图片",true,1],
      ["job-extra-videos","附加参考视频",false,1],
      ["job-audio-references","音频参考",false,1]
    ];
    specs.forEach(([id,title,open,previousCount])=>{
      const target=$(id);if(!target||target.dataset.collapsibleReady)return;
      target.dataset.collapsibleReady="1";
      const details=make("details","reference-asset-category");details.open=open;
      const summary=make("summary","",title);
      const count=make("span","asset-category-count","");
      if(id==="job-reference-video-grid")count.id="job-reference-video-count";
      summary.append(count);details.append(summary);
      let nodes=[target];
      let cursor=target;
      for(let i=0;i<previousCount;i++){cursor=cursor.previousElementSibling;if(cursor)nodes.unshift(cursor);}
      const first=nodes[0]||target;
      first.parentNode.insertBefore(details,first);
      nodes.forEach(node=>details.append(node));
      const update=()=>{
        const videoSelect=$("job-reference-video");
        const n=id==="job-reference-video-grid"
          ? (videoSelect&&videoSelect.value?1:0)
          : target.querySelectorAll('input[type="checkbox"]:checked').length;
        count.textContent=n?"已选 "+n+" 项":(id==="job-reference-video-grid"?"尚未选择":"");
        count.classList.toggle("has-selection",n>0);
      };
      target.addEventListener("change",update);
      const videoSelect=$("job-reference-video");
      if(id==="job-reference-video-grid"&&videoSelect)videoSelect.addEventListener("change",update);
      new MutationObserver(update).observe(target,{childList:true,subtree:true});
      update();
    });
  }

  let mediaItems = [];
  let mediaFilter = "all";
  let mediaSort = "newest";
  let mediaSearch = "";

  function renderMediaLibrary() {
    const root = $("inputs");
    if (!root) return;
    const filtered = mediaItems.filter(item =>
      (mediaFilter === "all" || item.kind === mediaFilter) &&
      (!mediaSearch || String(item.name || "").toLowerCase().includes(mediaSearch))
    );
    filtered.sort((a,b) => {
      if (mediaSort === "name") return String(a.name || "").localeCompare(String(b.name || ""), "zh-CN");
      const delta = Number(a.created || 0) - Number(b.created || 0);
      return mediaSort === "oldest" ? delta : -delta;
    });
    $("input-count").textContent = filtered.length + " / " + mediaItems.length + " 项";
    root.replaceChildren();
    if (!filtered.length) {
      root.append(make("p","muted-text",mediaItems.length ? "没有符合筛选条件的素材" : "素材库暂无文件"));
      return;
    }
    filtered.forEach(item => {
      const card = make("article","media-library-card");
      const kind = item.kind || "other";
      const preview = make("div","media-library-preview");
      if (kind === "image" || kind === "video") {
        const img = document.createElement("img");
        img.loading = "lazy";
        img.alt = item.name || "素材预览";
        img.src = "/m/api/assets/" + encodeURIComponent(item.asset_id) + "/poster";
        img.addEventListener("click", () => openAssetImage(img.src, item.name));
        preview.append(img);
        if (kind === "video") preview.append(make("span","media-kind-overlay","视频封面"));
      } else {
        preview.append(make("span","media-kind-icon",kind === "audio" ? "♫" : "▧"));
      }
      const info = make("div","media-library-info");
      info.append(make("strong","media-library-name",item.name || item.asset_id || "未命名素材"));
      const meta = [];
      meta.push(kind === "image" ? "图片" : kind === "video" ? "视频" : kind === "audio" ? "音频" : "其他");
      if (Number(item.duration) > 0) meta.push(Number(item.duration).toFixed(1) + " 秒");
      if (Number(item.size) > 0) meta.push((Number(item.size)/1024/1024).toFixed(1) + " MB");
      if (Number(item.created) > 0) meta.push(new Date(Number(item.created)*1000).toLocaleDateString());
      info.append(make("span","media-library-meta",meta.join(" · ")));
      const remove = make("button","secondary media-library-delete","移入回收站");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        if (!window.confirm("将“" + (item.name || item.asset_id) + "”移入小肥猴回收站？可在电脑端恢复。")) return;
        remove.disabled = true;
        try {
          const result = await window.mobileStudioApi("/m/api/assets/delete", {asset_id:item.asset_id});
          if (!result.ok) throw new Error(result.error || "移入回收站失败");
          mediaItems = mediaItems.filter(x => x.asset_id !== item.asset_id);
          renderMediaLibrary();
          window.dispatchEvent(new Event("mobile-overview-refresh"));
        } catch(error) {
          window.alert(error.message || "操作失败");
          remove.disabled = false;
        }
      });
      card.append(preview,info);
      if (kind === "video" || kind === "audio") {
        const player = document.createElement(kind === "video" ? "video" : "audio");
        player.className = "media-library-player";
        player.controls = true;
        player.preload = "metadata";
        if (kind === "video") player.playsInline = true;
        player.src = "/m/api/assets/" + encodeURIComponent(item.asset_id) + "/media";
        player.setAttribute("aria-label", "播放 " + (item.name || "素材"));
        card.append(player);
      }
      card.append(remove);
      root.append(card);
    });
  }

  document.addEventListener("mobile-open-asset-image", event => {
    const detail = event.detail || {};
    if (detail.src) openAssetImage(detail.src, detail.name);
  });

  function openAssetImage(src, name) {
    let modal = $("asset-image-modal");
    if (!modal) {
      modal = make("div","asset-image-modal");
      modal.id = "asset-image-modal";
      modal.setAttribute("role","dialog");
      modal.setAttribute("aria-modal","true");
      const close = make("button","secondary","关闭");
      close.type = "button";
      const image = document.createElement("img");
      image.id = "asset-image-modal-image";
      const caption = make("p","asset-image-modal-caption");
      caption.id = "asset-image-modal-caption";
      close.addEventListener("click",()=>modal.hidden=true);
      modal.addEventListener("click",event=>{if(event.target===modal)modal.hidden=true;});
      modal.append(close,image,caption);
      document.body.append(modal);
    }
    $("asset-image-modal-image").src = src;
    $("asset-image-modal-caption").textContent = name || "图片预览";
    modal.hidden = false;
  }

  function setupMediaLibrary() {
    const search = $("asset-search"), sort = $("asset-sort"), root = $("inputs");
    if (!root || root.dataset.libraryReady) return;
    root.dataset.libraryReady = "1";
    search.addEventListener("input",()=>{mediaSearch=search.value.trim().toLowerCase();renderMediaLibrary();});
    sort.addEventListener("change",()=>{mediaSort=sort.value;renderMediaLibrary();});
    document.querySelectorAll("[data-asset-filter]").forEach(button=>{
      button.addEventListener("click",()=>{
        mediaFilter=button.dataset.assetFilter;
        document.querySelectorAll("[data-asset-filter]").forEach(node=>node.classList.toggle("active",node===button));
        renderMediaLibrary();
      });
    });
    window.addEventListener("mobile-assets-updated",event=>{
      mediaItems=Array.isArray(event.detail)?event.detail:[];
      renderMediaLibrary();
    });
    const trashPanel = document.querySelector(".mobile-trash-panel");
    const trashRefresh = $("trash-refresh");
    const trashEmpty = $("trash-empty");
    if (trashPanel) trashPanel.addEventListener("toggle",()=>{if(trashPanel.open)loadMobileTrash();});
    if (trashRefresh) trashRefresh.addEventListener("click",loadMobileTrash);
    if (trashEmpty) trashEmpty.addEventListener("click",async()=>{
      const count=Number(trashEmpty.dataset.count||0);
      if(!count||!window.confirm("确定永久删除回收站中的全部 "+count+" 项素材？此操作无法恢复。"))return;
      trashEmpty.disabled=true;
      try{
        await window.mobileStudioApi("/m/api/trash/empty",{});
        await loadMobileTrash();
        window.dispatchEvent(new Event("mobile-overview-refresh"));
      }
      catch(error){window.alert(error.message||"清空回收站失败");trashEmpty.disabled=false;}
    });
  }

  async function loadMobileTrash() {
    const root=$("trash-items"), count=$("trash-count");
    if(!root)return;
    root.replaceChildren(make("p","muted-text","正在读取回收站…"));
    try {
      const data=await window.mobileStudioApi("/m/api/trash");
      const items=Array.isArray(data.items)?data.items:[];
      count.textContent=items.length+" 项";
      const emptyButton=$("trash-empty");
      if(emptyButton){emptyButton.disabled=items.length===0;emptyButton.dataset.count=String(items.length);}
      root.replaceChildren();
      if(!items.length){root.append(make("p","muted-text","回收站为空"));return;}
      items.forEach(item=>{
        const row=make("article","trash-item");
        const info=make("div","trash-item-info");
        info.append(make("strong","media-library-name",item.name||item.asset_id));
        info.append(make("span","media-library-meta",(item.kind||"素材")+" · "+(item.trashed?new Date(item.trashed*1000).toLocaleString():"")));
        const actions=make("div","trash-item-actions");
        const restore=make("button","secondary","恢复");
        restore.type="button";
        restore.addEventListener("click",async()=>{
          restore.disabled=true;
          try{await window.mobileStudioApi("/m/api/trash/restore",{asset_id:item.asset_id});await loadMobileTrash();window.dispatchEvent(new Event("mobile-overview-refresh"));}
          catch(error){window.alert(error.message||"恢复失败");restore.disabled=false;}
        });
        const purge=make("button","danger","永久删除");
        purge.type="button";
        purge.addEventListener("click",async()=>{
          if(!window.confirm("永久删除“"+(item.name||item.asset_id)+"”？此操作无法恢复。"))return;
          purge.disabled=true;
          try{await window.mobileStudioApi("/m/api/trash/purge",{asset_id:item.asset_id});await loadMobileTrash();}
          catch(error){window.alert(error.message||"永久删除失败");purge.disabled=false;}
        });
        actions.append(restore,purge);
        row.append(info,actions);
        root.append(row);
      });
    } catch(error) {
      count.textContent="读取失败";
      root.replaceChildren(make("p","muted-text",error.message||"无法读取回收站"));
    }
  }

  function groupLibraryRows() {
    const models=$("models");if(!models||!models.children.length)return;
    if(models.dataset.grouped && Array.from(models.children).every(node=>node.classList.contains("library-category")))return;
    delete models.dataset.grouped;
    const rows=Array.from(models.children);if(!rows.some(row=>/主模型|LoRA/.test(row.textContent)))return;
    models.dataset.grouped="1";const groups=new Map();
    rows.forEach(row=>{
      const kind=/LoRA/.test(row.textContent)?"LoRA":"主模型";
      if(!groups.has(kind)){const details=make("details","library-category");details.open=kind==="主模型";const summary=make("summary","",kind),list=make("div","library-category-list");details.append(summary,list);groups.set(kind,{details,list});models.append(details);}
      groups.get(kind).list.append(row);
    });
  }

  function init(){splitLookGroups();setupLoraPicker();setupMoreSettings();collapseReferenceGroups();setupMediaLibrary();}
  function watchDynamicLookRows(){
    const target=$("job-person-images");
    if(!target||target.dataset.lookObserver)return;
    target.dataset.lookObserver="1";
    new MutationObserver(splitLookGroups).observe(target,{childList:true,subtree:true});
    splitLookGroups();
  }
  function boot(){init();watchDynamicLookRows();}
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",boot,{once:true});else boot();
})();