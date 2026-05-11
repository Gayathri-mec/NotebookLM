let importantNotebooks = [];
let currentTab = "all";

async function loadNotebooks() {
  await loadImportant();

  const res = await fetch("/api/notebooks");
  const data = await res.json();

  const grid = document.getElementById("notebookGrid");
  grid.querySelectorAll(".card-item:not(.create-card)").forEach(c => c.remove());

  Object.entries(data).forEach(([id, nb]) => {
    if (currentTab === "important" && !importantNotebooks.includes(parseInt(id))) return;

    const isImportant = importantNotebooks.includes(parseInt(id));

    const card = document.createElement("div");
    card.className = "card-item";
    card.dataset.id = id;
    card.innerHTML = `
      <div class="card-row">
        <span class="card-title">${nb.name}</span>
        <button class="menu-btn">&#8942;</button>
      </div>
      <div class="card-meta">${nb.sources.length} Sources</div>
      <div class="dropdown hidden">
        <button class="dropdown-item fav-btn">
          ${isImportant ? '★ Remove from Favourites' : '☆ Add to Favourites'}
        </button>
        <button class="dropdown-item delete-btn">🗑 Delete</button>
      </div>
    `;

    card.addEventListener("click", () => openNotebook(id));

    card.querySelector(".menu-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      closeAllDropdowns(card);
      card.querySelector(".dropdown").classList.toggle("hidden");
    });

    card.querySelector(".fav-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      toggleImportant(id, card.querySelector(".fav-btn"), card.querySelector(".dropdown"));
    });

    card.querySelector(".delete-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      deleteNotebook(id, nb.name);
    });

    grid.appendChild(card);
  });

  document.addEventListener("click", () => closeAllDropdowns(), { once: true });
}

async function loadImportant() {
  const res = await fetch("/api/important");
  importantNotebooks = await res.json();  // now returns list of ids
}

async function toggleImportant(id, favBtn, dropdown) {
  const wasImportant = importantNotebooks.includes(parseInt(id));
  try {
    const res = await fetch(`/api/important/${id}`, { method: "POST" });
    if (!res.ok) throw new Error("Server error");

    if (wasImportant) {
      importantNotebooks = importantNotebooks.filter(n => n !== parseInt(id));
      favBtn.textContent = "☆ Add to Favourites";
    } else {
      importantNotebooks.push(parseInt(id));
      favBtn.textContent = "★ Remove from Favourites";
    }

    dropdown.classList.add("hidden");
    if (currentTab === "important" && wasImportant) loadNotebooks();

  } catch (err) {
    console.error("toggleImportant failed:", err);
  }
}

async function deleteNotebook(id, name) {
  if (!confirm(`Delete "${name}"?`)) return;
  try {
    const res = await fetch(`/api/notebooks/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Delete failed");
    loadNotebooks();
  } catch (err) {
    alert("Failed to delete notebook.");
  }
}

async function createAndOpen() {
  const res = await fetch("/api/notebooks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: "Undefined" })
  });
  const data = await res.json();
  if (data.id) {
    window.location.href = `/notebook/${data.id}`;
  }
}

function openNotebook(id) {
  window.location.href = `/notebook/${id}`;
}

function closeAllDropdowns(excludeCard = null) {
  document.querySelectorAll(".dropdown").forEach(d => {
    if (excludeCard && d.closest(".card-item") === excludeCard) return;
    d.classList.add("hidden");
  });
}

function switchTab(tab) {
  currentTab = tab;
  document.querySelectorAll(".tab").forEach(btn => btn.classList.remove("active"));
  if (tab === "all")       document.querySelectorAll(".tab")[0].classList.add("active");
  if (tab === "important") document.querySelectorAll(".tab")[1].classList.add("active");
  loadNotebooks();
}




function openModal() {
  document.getElementById("modalOverlay").classList.remove("hidden");
  setTimeout(() => document.getElementById("notebookName").focus(), 100);
}

function closeModal() {
  document.getElementById("modalOverlay").classList.add("hidden");
  document.getElementById("notebookName").value = "";
}

async function submitNotebook() {
  const name = document.getElementById("notebookName").value.trim();
  if (!name) { alert("Enter a name"); return; }

  const res = await fetch("/api/notebooks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name })
  });

  const data = await res.json();
  if (data.error) {
    alert(data.error);
  } else {
    closeModal();
    loadNotebooks();
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("notebookName").addEventListener("keydown", e => {
    if (e.key === "Enter") submitNotebook();
    if (e.key === "Escape") closeModal();
  });
  loadNotebooks();
});