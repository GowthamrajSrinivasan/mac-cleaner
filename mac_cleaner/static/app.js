const state = {
  categories: [],
  selected: new Map(), // path -> size_bytes
  sessionFreedBytes: 0,
  explorerLoaded: false,
  currentScan: null,
};

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let val = bytes;
  for (const unit of units) {
    val /= 1024;
    if (val < 1024 || unit === "TB") {
      return `${val.toFixed(2)} ${unit}`;
    }
  }
  return `${bytes} B`;
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3500);
}

function updateSelectionBar() {
  let total = 0;
  for (const size of state.selected.values()) {
    total += size;
  }
  document.getElementById("selectedCount").textContent = state.selected.size;
  document.getElementById("selectedSize").textContent = formatBytes(total);
  const disabled = state.selected.size === 0;
  document.getElementById("moveTrashBtn").disabled = disabled;
  document.getElementById("deletePermBtn").disabled = disabled;
}

function toggleSelect(path, sizeBytes, checked) {
  if (checked) {
    state.selected.set(path, sizeBytes);
  } else {
    state.selected.delete(path);
  }
  updateSelectionBar();
}

async function fetchOverview() {
  const res = await fetch("/api/overview");
  const data = await res.json();
  document.getElementById("diskHeadline").textContent = `${data.used_percent}% Used (${data.free_formatted} free)`;
  document.getElementById("diskUsed").textContent = data.used_formatted;
  document.getElementById("diskFree").textContent = data.free_formatted;
  document.getElementById("diskTotal").textContent = data.total_formatted;
  document.getElementById("diskBarFill").style.width = `${data.used_percent}%`;
}

async function fetchCategories() {
  const container = document.getElementById("categoriesContainer");
  container.innerHTML = `<div class="loading-state">Scanning macOS services, Xcode, package managers, logs &amp; caches...</div>`;
  const res = await fetch("/api/categories");
  const data = await res.json();
  state.categories = data.categories || [];
  document.getElementById("reclaimableSummary").textContent =
    `Found ${data.total_formatted} across ${state.categories.length} macOS service & cache categories.`;
  renderCategories();
}

function renderCategories() {
  const container = document.getElementById("categoriesContainer");
  container.innerHTML = "";

  for (const cat of state.categories) {
    const card = document.createElement("div");
    card.className = "category-card";
    if (cat.total_bytes > 0 && cat.safety === "safe") {
      card.classList.add("expanded");
    }

    const header = document.createElement("div");
    header.className = "category-header";
    header.innerHTML = `
      <div class="category-title-wrap">
        <div>
          <div class="category-title">${escapeHtml(cat.name)}</div>
          <div class="category-desc">${escapeHtml(cat.description)}</div>
        </div>
      </div>
      <div class="category-meta">
        <span class="badge badge-${cat.safety}">${cat.safety}</span>
        <span class="size-badge">${formatBytes(cat.total_bytes)}</span>
      </div>
    `;
    header.addEventListener("click", () => card.classList.toggle("expanded"));
    card.appendChild(header);

    const itemsWrap = document.createElement("div");
    itemsWrap.className = "category-items";

    if (!cat.items || cat.items.length === 0) {
      itemsWrap.innerHTML = `<div class="muted" style="padding: 8px 0;">Nothing significant found here.</div>`;
    } else {
      for (const item of cat.items) {
        const row = createItemRow(item);
        itemsWrap.appendChild(row);
      }
    }

    card.appendChild(itemsWrap);
    container.appendChild(card);
  }
}

function createItemRow(item) {
  const row = document.createElement("div");
  row.className = "item-row";

  const left = document.createElement("div");
  left.className = "item-left";

  const cb = document.createElement("input");
  cb.type = "checkbox";
  cb.checked = state.selected.has(item.path);
  cb.addEventListener("change", () => toggleSelect(item.path, item.size_bytes, cb.checked));

  const info = document.createElement("div");
  info.className = "item-info";
  info.innerHTML = `
    <div class="item-name">${item.is_dir ? "📁" : "📄"} ${escapeHtml(item.name)}</div>
    <div class="item-path" title="${escapeHtml(item.path)}">${escapeHtml(item.path)}</div>
  `;

  left.appendChild(cb);
  left.appendChild(info);

  const right = document.createElement("div");
  right.className = "item-right";

  const sizeEl = document.createElement("span");
  sizeEl.className = "size-badge";
  sizeEl.textContent = formatBytes(item.size_bytes);

  const revealBtn = document.createElement("button");
  revealBtn.className = "btn btn-ghost btn-sm";
  revealBtn.textContent = "Finder";
  revealBtn.title = "Reveal in Finder";
  revealBtn.addEventListener("click", async (e) => {
    e.stopPropagation();
    await fetch("/api/reveal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: item.path }),
    });
  });

  right.appendChild(sizeEl);
  right.appendChild(revealBtn);

  row.appendChild(left);
  row.appendChild(right);
  return row;
}

async function scanDirectory(targetPath) {
  const pathInput = document.getElementById("pathInput");
  if (targetPath) pathInput.value = targetPath;
  const path = pathInput.value.trim() || "~";
  const minMb = document.getElementById("minSizeSelect").value;

  document.getElementById("folderList").innerHTML = `<div class="loading-state">Scanning ${escapeHtml(path)}...</div>`;
  document.getElementById("largeFilesList").innerHTML = `<div class="loading-state">Finding huge files...</div>`;

  const res = await fetch(`/api/scan?path=${encodeURIComponent(path)}&min_mb=${encodeURIComponent(minMb)}`);
  const data = await res.json();
  if (data.error) {
    showToast(data.error);
    return;
  }

  state.explorerLoaded = true;
  state.currentScan = data;
  pathInput.value = data.path;
  document.getElementById("folderSummary").textContent = `${data.total_formatted} (${data.elapsed_seconds}s)`;

  renderFolders(data);
  renderLargeFiles();
}

function renderFolders(data) {
  const list = document.getElementById("folderList");
  list.innerHTML = "";
  const total = data.total_bytes || 1;

  if (!data.children || data.children.length === 0) {
    list.innerHTML = `<div class="muted">Directory is empty.</div>`;
    return;
  }

  for (const child of data.children) {
    const pct = Math.max(1, Math.round((child.size_bytes / total) * 100));
    const row = document.createElement("div");
    row.className = "folder-row";

    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = state.selected.has(child.path);
    cb.title = `Select ${child.name} for deletion`;
    cb.addEventListener("change", () => toggleSelect(child.path, child.size_bytes, cb.checked));

    const main = document.createElement("div");
    main.className = "folder-row-main";
    main.innerHTML = `
      <div class="folder-row-top">
        <span class="folder-name" title="${escapeHtml(child.name)}">${child.is_dir ? "📁" : "📄"} ${escapeHtml(child.name)}</span>
        <strong class="folder-size">${formatBytes(child.size_bytes)}</strong>
      </div>
      <div class="folder-bar">
        <div class="folder-bar-fill" style="width: ${pct}%"></div>
      </div>
    `;
    if (child.is_dir) {
      main.addEventListener("click", () => scanDirectory(child.path));
    }

    const revealBtn = document.createElement("button");
    revealBtn.className = "btn btn-ghost btn-sm";
    revealBtn.textContent = "Finder";
    revealBtn.title = "Reveal in Finder";
    revealBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch("/api/reveal", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: child.path }),
      });
    });

    row.appendChild(cb);
    row.appendChild(main);
    row.appendChild(revealBtn);
    list.appendChild(row);
  }
}

function getFilteredLargeFiles() {
  const files = state.currentScan?.large_files || [];
  const query = document.getElementById("fileSearchInput").value.trim().toLowerCase();
  const typeFilter = document.getElementById("fileTypeFilter").value;

  return files.filter((f) => {
    if (typeFilter !== "all" && f.file_type !== typeFilter) return false;
    if (query && !f.name.toLowerCase().includes(query) && !f.path.toLowerCase().includes(query)) return false;
    return true;
  });
}

function updateSelectAllHugeBtn(filteredFiles) {
  const btn = document.getElementById("selectAllHugeBtn");
  if (!filteredFiles.length) {
    btn.disabled = true;
    btn.textContent = "Select All";
    return;
  }
  btn.disabled = false;
  const allSelected = filteredFiles.every((f) => state.selected.has(f.path));
  btn.textContent = allSelected ? "Deselect All" : "Select All";
}

function renderLargeFiles() {
  const list = document.getElementById("largeFilesList");
  list.innerHTML = "";
  const filtered = getFilteredLargeFiles();
  updateSelectAllHugeBtn(filtered);

  if (filtered.length === 0) {
    list.innerHTML = `<div class="muted">No files match the current filter.</div>`;
    return;
  }

  for (const file of filtered) {
    list.appendChild(createItemRow(file));
  }
}

function toggleSelectAllHugeFiles() {
  const filtered = getFilteredLargeFiles();
  if (!filtered.length) return;
  const allSelected = filtered.every((f) => state.selected.has(f.path));
  for (const f of filtered) {
    if (allSelected) {
      state.selected.delete(f.path);
    } else {
      state.selected.set(f.path, f.size_bytes);
    }
  }
  updateSelectionBar();
  renderLargeFiles();
  if (state.currentScan) renderFolders(state.currentScan);
}

function selectAllSafe() {
  for (const cat of state.categories) {
    if (cat.safety !== "safe") continue;
    for (const item of cat.items || []) {
      state.selected.set(item.path, item.size_bytes);
    }
  }
  updateSelectionBar();
  renderCategories();
}

function clearSelection() {
  state.selected.clear();
  updateSelectionBar();
  renderCategories();
  if (state.currentScan) {
    renderFolders(state.currentScan);
    renderLargeFiles();
  }
}

function openConfirmModal(permanent) {
  const count = state.selected.size;
  let total = 0;
  for (const s of state.selected.values()) total += s;

  document.getElementById("modalTitle").textContent = permanent
    ? "Permanently Delete Selected Items?"
    : "Move Selected Items to Trash?";
  document.getElementById("modalBody").textContent = permanent
    ? `This will permanently delete ${count} item(s) (${formatBytes(total)}). This cannot be undone.`
    : `This will move ${count} item(s) (${formatBytes(total)}) to your Mac Trash.`;

  const modal = document.getElementById("confirmModal");
  modal.classList.remove("hidden");

  const confirmBtn = document.getElementById("modalConfirmBtn");
  confirmBtn.onclick = async () => {
    modal.classList.add("hidden");
    await executeClean(permanent);
  };
}

async function executeClean(permanent) {
  const paths = Array.from(state.selected.keys());
  const res = await fetch("/api/clean", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paths, permanent }),
  });
  const data = await res.json();
  if (data.error) {
    showToast(`Error: ${data.error}`);
    return;
  }

  state.sessionFreedBytes += data.total_freed_bytes || 0;
  document.getElementById("sessionFreed").textContent = formatBytes(state.sessionFreedBytes);
  state.selected.clear();
  updateSelectionBar();
  showToast(`Freed ${data.total_freed_formatted}!`);

  await Promise.all([fetchOverview(), fetchCategories()]);
  if (state.explorerLoaded) {
    await scanDirectory();
  }
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// Event bindings
document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    tab.classList.add("active");
    document.getElementById(`tab-${tab.dataset.tab}`).classList.add("active");
    if (tab.dataset.tab === "explorer" && !state.explorerLoaded) {
      scanDirectory("~");
    }
  });
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => scanDirectory(chip.dataset.path));
});

document.getElementById("scanPathBtn").addEventListener("click", () => scanDirectory());
document.getElementById("upDirBtn").addEventListener("click", () => {
  if (state.currentScan?.parent_path) scanDirectory(state.currentScan.parent_path);
});
document.getElementById("fileSearchInput").addEventListener("input", renderLargeFiles);
document.getElementById("fileTypeFilter").addEventListener("change", renderLargeFiles);
document.getElementById("selectAllHugeBtn").addEventListener("click", toggleSelectAllHugeFiles);
document.getElementById("selectSafeBtn").addEventListener("click", selectAllSafe);
document.getElementById("clearSelectionBtn").addEventListener("click", clearSelection);
document.getElementById("moveTrashBtn").addEventListener("click", () => openConfirmModal(false));
document.getElementById("deletePermBtn").addEventListener("click", () => openConfirmModal(true));
document.getElementById("modalCancelBtn").addEventListener("click", () => {
  document.getElementById("confirmModal").classList.add("hidden");
});
document.getElementById("rescanBtn").addEventListener("click", async () => {
  await Promise.all([fetchOverview(), fetchCategories()]);
  if (state.explorerLoaded) await scanDirectory();
  showToast("Storage scan refreshed");
});

// Initial load
fetchOverview();
fetchCategories();
