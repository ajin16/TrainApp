document.addEventListener("DOMContentLoaded", () => {
  // 1. Station Swap Button
  const swapBtn = document.getElementById("swapStationsBtn");
  if (swapBtn) {
    swapBtn.addEventListener("click", () => {
      const fromInput = document.getElementById("from_station");
      const toInput = document.getElementById("to_station");
      if (fromInput && toInput) {
        const tmp = fromInput.value;
        fromInput.value = toInput.value;
        toInput.value = tmp;
      }
    });
  }

  // 2. Dynamic 1-6 Passenger Row Builder (book.html)
  const paxContainer = document.getElementById("passengerRowsContainer");
  const addPaxBtn = document.getElementById("addPassengerBtn");
  const paxTemplate = document.getElementById("passengerRowTemplate");
  const paxCountBadge = document.getElementById("paxCountBadge");
  const farePaxCount = document.getElementById("farePaxCount");
  const fareTotalDisplay = document.getElementById("fareTotalDisplay");
  const insuranceCheckbox = document.getElementById("travel_insurance_opted");
  const insuranceRowDisplay = document.getElementById("insuranceRowDisplay");
  const nomineeWrapper = document.getElementById("nomineeWrapper");

  function updateBookingSummary() {
    if (!paxContainer) return;
    const rows = paxContainer.querySelectorAll(".passenger-row");
    const count = rows.length;
    rows.forEach((row, idx) => {
      const numEl = row.querySelector(".pax-row-num");
      if (numEl) numEl.textContent = idx + 1;
      const removeBtn = row.querySelector(".remove-pax-btn");
      if (removeBtn) removeBtn.disabled = count <= 1;
    });
    if (paxCountBadge) paxCountBadge.textContent = `${count} / 6`;
    if (addPaxBtn) addPaxBtn.disabled = count >= 6;

    const perPaxFare = parseFloat(paxContainer.dataset.farePerPax || "0");
    const insPerPax = parseFloat(paxContainer.dataset.insPerPax || "0.45");
    const insOpted = insuranceCheckbox ? insuranceCheckbox.checked : false;
    if (nomineeWrapper) {
      nomineeWrapper.style.display = insOpted ? "block" : "none";
    }
    const insTotal = insOpted ? count * insPerPax : 0;
    const grandTotal = count * perPaxFare + insTotal;

    if (farePaxCount) farePaxCount.textContent = count;
    if (insuranceRowDisplay) insuranceRowDisplay.textContent = `₹${insTotal.toFixed(2)}`;
    if (fareTotalDisplay) fareTotalDisplay.textContent = `₹${grandTotal.toFixed(2)}`;
  }

  if (paxContainer && paxTemplate) {
    if (addPaxBtn) {
      addPaxBtn.addEventListener("click", () => {
        const current = paxContainer.querySelectorAll(".passenger-row").length;
        if (current >= 6) return;
        const clone = paxTemplate.content.cloneNode(true);
        paxContainer.appendChild(clone);
        updateBookingSummary();
      });
    }

    paxContainer.addEventListener("click", (e) => {
      const btn = e.target.closest(".remove-pax-btn");
      if (!btn) return;
      const rows = paxContainer.querySelectorAll(".passenger-row");
      if (rows.length <= 1) return;
      btn.closest(".passenger-row").remove();
      updateBookingSummary();
    });

    if (insuranceCheckbox) {
      insuranceCheckbox.addEventListener("change", updateBookingSummary);
    }

    // Master Passenger 1-Tap Autofill Chips
    document.querySelectorAll(".master-pax-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const name = chip.dataset.name || "";
        const age = chip.dataset.age || "";
        const gender = chip.dataset.gender || "Male";
        const berth = chip.dataset.berth || "No Preference";

        let targetRow = Array.from(
          paxContainer.querySelectorAll(".passenger-row")
        ).find((r) => {
          const inp = r.querySelector('input[name="pax_name"]');
          return inp && !inp.value.trim();
        });

        if (!targetRow) {
          const current = paxContainer.querySelectorAll(".passenger-row").length;
          if (current >= 6) return;
          const clone = paxTemplate.content.cloneNode(true);
          paxContainer.appendChild(clone);
          const rows = paxContainer.querySelectorAll(".passenger-row");
          targetRow = rows[rows.length - 1];
        }

        targetRow.querySelector('input[name="pax_name"]').value = name;
        targetRow.querySelector('input[name="pax_age"]').value = age;
        targetRow.querySelector('select[name="pax_gender"]').value = gender;
        targetRow.querySelector('select[name="pax_berth"]').value = berth;
        updateBookingSummary();
      });
    });

    updateBookingSummary();
  }

  // 3. Ask Disha 2.0 Floating Chat Widget
  const dishaFab = document.getElementById("dishaFabBtn");
  const dishaDrawer = document.getElementById("dishaDrawer");
  const dishaClose = document.getElementById("dishaCloseBtn");
  const dishaMessages = document.getElementById("dishaMessages");
  const dishaForm = document.getElementById("dishaChatForm");
  const dishaInput = document.getElementById("dishaInput");
  let dishaLoaded = false;

  function appendDishaBubble(text, sender, actionUrl) {
    if (!dishaMessages) return;
    const div = document.createElement("div");
    div.className = `disha-bubble ${sender}`;
    div.textContent = text;
    if (actionUrl && sender === "bot") {
      const linkWrap = document.createElement("div");
      linkWrap.className = "mt-1";
      const a = document.createElement("a");
      a.href = actionUrl;
      a.className = "small fw-semibold text-primary text-decoration-none";
      a.textContent = "Open Page →";
      linkWrap.appendChild(a);
      div.appendChild(linkWrap);
    }
    dishaMessages.appendChild(div);
    dishaMessages.scrollTop = dishaMessages.scrollHeight;
  }

  async function loadDishaHistory() {
    if (dishaLoaded || !dishaMessages) return;
    dishaLoaded = true;
    try {
      const resp = await fetch("/api/ask-disha/history");
      if (resp.ok) {
        const data = await resp.json();
        if (data.history && data.history.length > 0) {
          dishaMessages.innerHTML = "";
          data.history.forEach((turn) => {
            if (turn.user_message) appendDishaBubble(turn.user_message, "user");
            appendDishaBubble(
              turn.bot_reply,
              "bot",
              turn.action ? turn.action.url : null
            );
          });
        }
      }
    } catch (_err) {
      // Ignore silent network error on history fetch
    }
  }

  if (dishaFab && dishaDrawer) {
    dishaFab.addEventListener("click", () => {
      dishaDrawer.classList.toggle("open");
      if (dishaDrawer.classList.contains("open")) {
        loadDishaHistory();
        if (dishaInput) dishaInput.focus();
      }
    });
  }

  if (dishaClose && dishaDrawer) {
    dishaClose.addEventListener("click", () => {
      dishaDrawer.classList.remove("open");
    });
  }

  if (dishaForm && dishaInput) {
    dishaForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msg = dishaInput.value.trim();
      if (!msg) return;
      appendDishaBubble(msg, "user");
      dishaInput.value = "";
      try {
        const resp = await fetch("/api/ask-disha/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: msg }),
        });
        const data = await resp.json();
        appendDishaBubble(
          data.reply || "How can I assist with your rail journey?",
          "bot",
          data.action ? data.action.url : null
        );
      } catch (_err) {
        appendDishaBubble("Unable to reach Ask Disha 2.0 right now.", "bot");
      }
    });
  }
});
