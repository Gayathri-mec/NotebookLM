const pathParts = window.location.pathname.split("/");
const notebookId = pathParts[pathParts.length - 1];

let notebookName = "";

document.addEventListener("DOMContentLoaded", async () => {
  await loadNotebookName();
  loadSources();
  loadOverview();
  await loadHistory();

  document.getElementById("chatInput").addEventListener("keydown", handleChatKey);

  document.getElementById("sourceModal").addEventListener("click", function(e) {
    if (e.target === this) closeSourceModal();
  });

  const uploadLabel = document.getElementById("uploadLabel");
  uploadLabel.addEventListener("dragover", e => { e.preventDefault(); uploadLabel.style.borderColor = "var(--accent)"; });
  uploadLabel.addEventListener("dragleave", () => { uploadLabel.style.borderColor = ""; });
  uploadLabel.addEventListener("drop", e => {
    e.preventDefault();
    uploadLabel.style.borderColor = "";
    const file = e.dataTransfer.files[0];
    if (file && file.type === "application/pdf") setSelectedFile(file);
  });
});

async function loadNotebookName() {
  const res = await fetch("/api/notebooks");
  const data = await res.json();
  const nb = data[notebookId];
  if (nb) {
    notebookName = nb.name;
    document.getElementById("notebookTitle").textContent = nb.name;
    document.title = nb.name;
  }
}


async function loadOverview() {
  try {
    const res = await fetch(`/api/notebooks/${notebookId}/overview`);
    const data = await res.json();
    if (!data.overview) return;

    const chatMessages = document.getElementById("chatMessages");
    const welcome = chatMessages.querySelector(".welcome-msg");
    if (welcome) welcome.remove();

    const prevOverview = chatMessages.querySelector(".overview-msg");
    if (prevOverview) prevOverview.remove();

    const overviewEl = document.createElement("div");
    overviewEl.className = "msg assistant overview-msg";
    overviewEl.innerHTML = `
    <div class="overview-container">
      <h3>Overview</h3>
      <div class="overview-box">
        <div class="msg-overview">${formatText(data.overview)}</div>
      </div>
    </div>
    `;
    chatMessages.prepend(overviewEl);
    
  
  } catch (err) {
    console.error("Overview failed:", err);
  }
}
async function loadHistory() {
  try {
    const res  = await fetch(`/api/notebooks/${notebookId}/history`);
    const data = await res.json();
    if (!data.history || data.history.length === 0) return;

    const welcome = chatMessages.querySelector(".welcome-msg");
    if (welcome) welcome.remove();

     for (const msg of data.history) {
      await appendMessage(msg.role, msg.content, msg.id);
    }

    chatMessages.scrollTop = chatMessages.scrollHeight;
  } catch (err) {
    console.error("History load failed:", err);
  }
}

async function loadSources() {
  try {
    const res = await fetch("/api/notebooks");
    const notebooks = await res.json();
    const nb = notebooks[notebookId];
    const sources = nb ? nb.sources : [];

    const list = document.getElementById("sourcesList");
    list.innerHTML = "";

    if (sources.length === 0) {
      list.innerHTML = `<p style="padding:16px;font-size:0.82rem;color:var(--text-muted)">No sources yet. Click + Add sources.</p>`;
    } else {
      sources.forEach(src => {
      const isYT = src.source_type === "youtube";
      const item = document.createElement("div");
      item.className = `source-item ${src.include ? 'active' : 'inactive'}`;
      item.innerHTML = `
          <i class="bi ${isYT ? 'bi-youtube' : 'bi-file-earmark-pdf'}"></i>
          <div class="src-name">${src.collection_name}</div>
          <i class="bi ${src.include ? 'bi-check2' : 'bi-dash'} src-check"></i>
      `;
      // Click to toggle
      item.onclick = async () => {
          const res = await fetch(`/api/sources/${src.id}/toggle`, { method: "POST" });
          const data = await res.json();
          item.className = `source-item ${data.include ? 'active' : 'inactive'}`;
          item.querySelector('.src-check').className = 
              `bi ${data.include ? 'bi-check2' : 'bi-dash'} src-check`;
      };
      list.appendChild(item);
    });
    }

    document.getElementById("sourceCount").textContent =
      `${sources.length} source${sources.length !== 1 ? 's' : ''}`;

  } catch (err) {
    console.error("Failed to load sources:", err);
  }
}


let currentSourceTab = "youtube";
let selectedPdfFile = null;

function openSourceModal() {
  document.getElementById("sourceModal").classList.add("open");
  setTimeout(() => document.getElementById("youtubeUrl").focus(), 100);
}

function closeSourceModal() {
  document.getElementById("sourceModal").classList.remove("open");
  document.getElementById("youtubeUrl").value = "";
  document.getElementById("sourceError").textContent = "";
  clearFile();
  setSourceTab("youtube", document.querySelectorAll(".src-tab")[0]);
}

function setSourceTab(tab, btn) {
  currentSourceTab = tab;
  document.querySelectorAll(".src-tab").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  document.getElementById("youtubeInput").style.display = tab === "youtube" ? "block" : "none";
  document.getElementById("pdfInput").style.display    = tab === "pdf"     ? "block" : "none";
  document.getElementById("sourceError").textContent = "";
}

function handleFileSelect(input) {
  const file = input.files[0];
  if (file) setSelectedFile(file);
}

function setSelectedFile(file) {
  selectedPdfFile = file;
  document.getElementById("uploadLabel").style.display = "none";
  document.getElementById("selectedFile").style.display = "flex";
  document.getElementById("selectedFileName").textContent = file.name;
}

function clearFile() {
  selectedPdfFile = null;
  document.getElementById("pdfFile").value = "";
  document.getElementById("uploadLabel").style.display = "flex";
  document.getElementById("selectedFile").style.display = "none";
  document.getElementById("selectedFileName").textContent = "";
}

async function addSource() {
  const errorEl = document.getElementById("sourceError");
  const btn     = document.getElementById("addBtn");
  errorEl.textContent = "";

  if (currentSourceTab === "youtube") {
    const url = document.getElementById("youtubeUrl").value.trim();
    if (!url) { errorEl.textContent = "Please paste a YouTube URL."; return; }

    btn.textContent = "Adding...";
    btn.disabled = true;

    try {
      const res = await fetch("/add_source", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          notebook_id: notebookId,   
          type: "youtube",
          value: url
        })
      });
      const data = await res.json();
      if (!res.ok) { errorEl.textContent = data.error || "Failed."; return; }
      closeSourceModal();
      loadSources();
      loadOverview();
      await autoRenameIfUndefined();
    } catch (err) {
      errorEl.textContent = "Network error.";
    } finally {
      btn.textContent = "Add";
      btn.disabled = false;
    }

  } else {
    if (!selectedPdfFile) { errorEl.textContent = "Please select a PDF file."; return; }

    btn.textContent = "Uploading...";
    btn.disabled = true;

    const formData = new FormData();
    formData.append("file", selectedPdfFile);
    formData.append("notebook_id", notebookId);  

    try {
      const res = await fetch("/upload_pdf", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) { errorEl.textContent = data.error || "Upload failed."; return; }
      closeSourceModal();
      loadSources();
      loadOverview();
      await autoRenameIfUndefined();
    } catch (err) {
      errorEl.textContent = "Upload failed.";
    } finally {
      btn.textContent = "Add";
      btn.disabled = false;
    }
  }
}

async function autoRenameIfUndefined() {
  if (notebookName !== "Undefined") return;

  try {
    const res = await fetch(`/api/notebooks/${notebookId}/autoname`, {
      method: "POST"
    });
    const data = await res.json();
    if (data.success) {
      notebookName = data.name;
      document.getElementById("notebookTitle").textContent = data.name;
      document.title = data.name;
    }
  } catch (err) {
    console.error("Auto-rename failed:", err);
  }
}
const chatMessages = document.getElementById("chatMessages");
let isWaiting = false;

function handleChatKey(e) {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
}

function autoResize(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = Math.min(textarea.scrollHeight, 120) + "px";
}

// ── Audio queue: plays mp3 chunks back-to-back ────────────
let audioQueue     = [];
let isPlayingAudio = false;
let currentAudio   = null;

function stopAllAudio() {
  audioQueue = [];
  isPlayingAudio = false;
  if (currentAudio) { currentAudio.pause(); currentAudio = null; }
}

function enqueueAudio(b64) {
  audioQueue.push(b64);
  if (!isPlayingAudio) playNextAudio();
}

async function playNextAudio() {
  if (!audioQueue.length) { isPlayingAudio = false; return; }
  isPlayingAudio = true;
  const b64 = audioQueue.shift();
  try {
    const raw = atob(b64);
    const arr = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) arr[i] = raw.charCodeAt(i);
    const url = URL.createObjectURL(new Blob([arr], { type: "audio/mpeg" }));
    currentAudio = new Audio(url);
    currentAudio.onended = () => { currentAudio = null; playNextAudio(); };
    currentAudio.onerror = () => { currentAudio = null; playNextAudio(); };
    await currentAudio.play();
  } catch (e) { console.warn("Audio error:", e); playNextAudio(); }
}

// ── Send message: streams text + audio together ────────────
async function sendMessage() {
  const input    = document.getElementById("chatInput");
  const question = input.value.trim();
  if (!question || isWaiting) return;

  const welcome = chatMessages.querySelector(".welcome-msg");
  if (welcome) welcome.remove();

  appendMessage("user", question);
  input.value = "";
  input.style.height = "auto";
  isWaiting = true;
  document.getElementById("sendBtn").disabled = true;
  stopAllAudio();

  // Create assistant bubble for streaming text
  const msgEl  = document.createElement("div");
  msgEl.className = "msg assistant";
  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  msgEl.appendChild(bubble);
  chatMessages.appendChild(msgEl);

  const typingId = showTyping();
  let fullText   = "";
  let firstToken = true;

  try {
    const res = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notebook_id: notebookId, question: question })
    });

    const reader  = res.body.getReader();
    const decoder = new TextDecoder();
    let   buffer  = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        let evt;
        try { evt = JSON.parse(line.slice(6)); } catch { continue; }

        if (evt.type === "text") {
          if (firstToken) { removeTyping(typingId); firstToken = false; }
          fullText += evt.token;
          bubble.innerHTML = marked.parse(fullText);
          bubble.querySelectorAll("pre code").forEach(b => hljs.highlightElement(b));
          chatMessages.scrollTop = chatMessages.scrollHeight;

        } else if (evt.type === "audio") {
          enqueueAudio(evt.audio); // queues and plays immediately

        } else if (evt.type === "done") {
          if (evt.message_id) {

            const btnRow = document.createElement("div");
            btnRow.style.cssText = "display:flex; gap:8px; align-items:center; margin-top:6px;";

            // ── Robot stop button ──────────────────────────
            const stopBtn = document.createElement("button");
            stopBtn.className = "robot-stop-btn";
            stopBtn.title = "Stop speaking";
            stopBtn.innerHTML = `<img src="/static/robot.png" alt="Stop speaking"/>`;
            stopBtn.onclick = () => {
              stopAllAudio();
              stopBtn.classList.remove("speaking");
            };
            // show as "speaking" while audio plays
            stopBtn.classList.add("speaking");
            // auto-remove speaking state when audio finishes
            const checkDone = setInterval(() => {
              if (!isPlayingAudio) {
                stopBtn.classList.remove("speaking");
                clearInterval(checkDone);
              }
            }, 300);

            // ── Save button ────────────────────────────────
            const saveBtn       = document.createElement("button");
            saveBtn.className   = "save-btn";
            const curr          = await check_btn(evt.message_id);
            saveBtn.textContent = curr ? "⭐ Saved" : "☆ Save";
            saveBtn.dataset.id  = evt.message_id;
            saveBtn.onclick     = () => savenotes(evt.message_id);

            btnRow.appendChild(stopBtn);
            btnRow.appendChild(saveBtn);
            msgEl.appendChild(btnRow);
            } 
          }else if (evt.type === "error") {
          if (firstToken) removeTyping(typingId);
          bubble.innerHTML = "Error: " + evt.message;
        }
      }
    }

  } catch (err) {
    removeTyping(typingId);
    bubble.innerHTML = "Something went wrong. Please try again.";
    console.error("Stream error:", err);
  } finally {
    isWaiting = false;
    document.getElementById("sendBtn").disabled = false;
  }
}

async function savenotes(id) {
    try {
        const res = await fetch(`/api/messages/${id}/save`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" }
        });
        const data = await res.json();
        const btn = document.querySelector(`.save-btn[data-id="${id}"]`);
        if (btn) {
            btn.textContent = data.save_notes ? "⭐ Saved" : "☆ Save";
        }
        const savedTab = document.getElementById("savedTab");
        if (savedTab && savedTab.style.display !== "none") {
          loadSavedNotes();
        }
        
    } catch (err) {
        console.error("Error saving:", err);
    }

}



async function appendMessage(role, text,messageId = null) {
  const msg = document.createElement("div");
  msg.className = `msg ${role}`;
  if (messageId) msg.dataset.id = messageId;
  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.innerHTML = marked.parse(text);          


  bubble.querySelectorAll("pre code").forEach(block => {
    hljs.highlightElement(block);                 
  });

  msg.appendChild(bubble);
  if (role === "assistant" && messageId) {
    const saveBtn = document.createElement("button");
    saveBtn.className = "save-btn";
    let curr = await check_btn(messageId);  
    saveBtn.textContent = (curr)?"⭐ Saved":"☆ Save";
    saveBtn.dataset.id = messageId;        
    saveBtn.onclick = () => savenotes(messageId);  
    msg.appendChild(saveBtn);
  }
  chatMessages.appendChild(msg);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

async function check_btn(messageId){
  try {
    const res = await fetch(`/api/messages/${messageId}/check`);
    const data = await res.json();
    return data.status;
  }catch (err) {
    console.error("Error saving:", err);
    return false; 
  }
  
}
function appendTimestamp() {
  const now  = new Date();
  const time = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const ts   = document.createElement("div");
  ts.className   = "msg-time";
  ts.textContent = `Today · ${time}`;
  chatMessages.appendChild(ts);
}

function showTyping() {
  const id = "typing-" + Date.now();
  const el = document.createElement("div");
  el.className = "msg assistant typing-indicator";
  el.id = id;
  el.innerHTML = `<div class="msg-bubble"><span class="dot"></span><span class="dot"></span><span class="dot"></span></div>`;
  chatMessages.appendChild(el);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return id;
}

function removeTyping(id) {
  const el = document.getElementById(id);
  if (el) el.remove();
}

function formatText(text) {
  return marked.parse(text);
}

// ── Tab Switching ──────────────────────────────────────────
function switchTab(tab, btn) {
  document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");

  document.getElementById("sourceTab").style.display = tab === "source" ? "block" : "none";

  const savedTab = document.getElementById("savedTab");
  savedTab.style.display = tab === "saved" ? "flex" : "none";

  if (tab === "saved") {
    loadSavedNotes();
  }
}

// ── Load Saved Notes List ──────────────────────────────────
async function loadSavedNotes() {
  const list = document.getElementById("notesList");
  list.innerHTML = `<p style="padding:16px;font-size:0.82rem;color:var(--text-muted)">Loading...</p>`;

  try {
    const res = await fetch(`/api/notebooks/${notebookId}/saved`);
    const data = await res.json();
    const notes = data.notes || [];

    list.innerHTML = "";

    if (notes.length === 0) {
      list.innerHTML = `<p style="padding:16px;font-size:0.82rem;color:#6e7275">No saved notes yet. Hit ☆ Save on any answer.</p>`;
      return;
    }

    notes.forEach(note => {
      const item = document.createElement("div");
      item.className = "saved-note-item";
      // Show first ~80 chars as preview
      const preview = note.content.replace(/[#*`]/g, "").slice(0, 80) + (note.content.length > 80 ? "…" : "");
      item.innerHTML = `
        <div class="saved-note-preview">${preview}</div>
      `;
      item.onclick = () => openNoteDetail(note);
      list.appendChild(item);
    });

  } catch (err) {
    list.innerHTML = `<p style="padding:16px;font-size:0.82rem;color:#f28b82">Failed to load saved notes.</p>`;
    console.error(err);
  }
}

// ── Open a Note in Detail View ─────────────────────────────
function openNoteDetail(note) {
  document.getElementById("notesList").style.display = "none";
  document.getElementById("noteDetail").style.display = "flex";
  document.getElementById("noteDetailTitle").textContent = note.content.replace(/[#*`]/g, "").slice(0, 60);
  document.getElementById("noteDetailContent").innerHTML = marked.parse(note.content);
}

// ── Back to Notes List ─────────────────────────────────────
function closeNoteDetail() {
  document.getElementById("noteDetail").style.display = "none";
  document.getElementById("notesList").style.display = "block";
}