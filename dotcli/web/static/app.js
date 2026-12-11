(function () {
  function appendLine(container, line) {
    if (!container) return;
    const text = String(line === undefined || line === null ? "" : line);
    if (container.textContent && !container.textContent.endsWith("\n")) {
      container.textContent += "\n";
    }
    container.textContent += text + "\n";
    container.scrollTop = container.scrollHeight;
  }

  function setStatus(status) {
    const rendered = status || "running";
    const badge = document.getElementById("stream-status");
    if (!badge) return;
    badge.textContent = rendered;
    badge.className = "status-pill status-" + rendered;
    badge.setAttribute("aria-label", "Operation status: " + rendered);
  }

  function setSummary(summary) {
    const target = document.getElementById("stream-summary");
    if (target) {
      target.textContent = summary || "";
    }
  }

  function setDuration(snapshot) {
    const target = document.getElementById("stream-duration");
    if (target && snapshot) {
      target.textContent = snapshot.duration_text || "—";
    }
  }

  function setFinishedAt(snapshot) {
    const target = document.getElementById("stream-finished-at");
    if (target && snapshot) {
      target.textContent = snapshot.finished_at || "—";
    }
  }

  function reconcileSnapshot(snapshot) {
    if (!snapshot) return;
    setStatus(snapshot.status || "running");
    setSummary(snapshot.summary || "");
    setDuration(snapshot);
    setFinishedAt(snapshot);
    const cancelForm = document.getElementById("stream-cancel-form");
    if (cancelForm) {
      const button = cancelForm.querySelector("button");
      if (button) button.disabled = Boolean(snapshot.cancel_requested || snapshot.completed_at);
    }
  }

  function bindOperationStream() {
    const container = document.getElementById("stream-log");
    if (!container) return;
    const streamUrl = container.dataset.streamUrl;
    if (!streamUrl || typeof EventSource === "undefined") return;

    const source = new EventSource(streamUrl);
    const liveRegion = document.getElementById("stream-live-region");

    source.addEventListener("snapshot", function (event) {
      const payload = JSON.parse(event.data);
      container.textContent = "";
      (payload.lines || []).forEach(function (line) {
        appendLine(container, line);
      });
      reconcileSnapshot(payload);
      if (liveRegion) liveRegion.textContent = "Operation stream connected.";
    });

    source.addEventListener("message", function (event) {
      const payload = JSON.parse(event.data);
      if (payload.type === "line") {
        appendLine(container, payload.line);
      } else if (payload.type === "done" || payload.type === "error") {
        const snapshot = payload.snapshot || {};
        reconcileSnapshot(snapshot);
        if (payload.line !== undefined && payload.line !== null) {
          appendLine(container, payload.line);
        }
        if (liveRegion) {
          liveRegion.textContent = snapshot.summary || payload.line || "Operation completed.";
        }
      } else if (payload.snapshot) {
        reconcileSnapshot(payload.snapshot);
      }
    });

    source.addEventListener("end", function () {
      if (liveRegion) liveRegion.textContent = "Operation stream finished.";
      source.close();
    });

    source.onerror = function () {
      // EventSource automatically retries and sends Last-Event-ID for recovery.
      // A broken transport is not the same as a failed operation, so keep the
      // operation status intact and surface the connection state separately.
      if (liveRegion) {
        liveRegion.textContent = "Stream connection interrupted; reconnecting with the last event cursor.";
      }
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindOperationStream);
  } else {
    bindOperationStream();
  }
})();
