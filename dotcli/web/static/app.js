(function () {
  function appendLine(container, line) {
    if (!container) return;
    const text = String(line || "").trim();
    if (!text) return;
    if (container.textContent && !container.textContent.endsWith("\n")) {
      container.textContent += "\n";
    }
    container.textContent += text + "\n";
    container.scrollTop = container.scrollHeight;
  }

  function setStatus(status) {
    const badge = document.getElementById("stream-status");
    if (!badge) return;
    badge.textContent = status;
    badge.className = "status-pill status-" + status;
  }

  function setSummary(summary) {
    const target = document.getElementById("stream-summary");
    if (target) {
      target.textContent = summary || "";
    }
  }

  function bindOperationStream() {
    const container = document.getElementById("stream-log");
    if (!container) return;
    const streamUrl = container.dataset.streamUrl;
    if (!streamUrl || typeof EventSource === "undefined") return;

    const source = new EventSource(streamUrl);

    source.addEventListener("snapshot", function (event) {
      const payload = JSON.parse(event.data);
      container.textContent = "";
      (payload.lines || []).forEach(function (line) {
        appendLine(container, line);
      });
      setStatus(payload.status || "running");
      setSummary(payload.summary || "");
    });

    source.addEventListener("message", function (event) {
      const payload = JSON.parse(event.data);
      if (payload.type === "line") {
        appendLine(container, payload.line);
      } else if (payload.type === "done" || payload.type === "error") {
        const snapshot = payload.snapshot || {};
        setStatus(snapshot.status || (payload.type === "error" ? "error" : "success"));
        setSummary(snapshot.summary || payload.line || "");
        if (payload.line) {
          appendLine(container, payload.line);
        }
      }
    });

    source.addEventListener("end", function () {
      source.close();
    });

    source.onerror = function () {
      setStatus("error");
      appendLine(container, "Stream connection dropped. Reload the page if the operation is still running.");
      source.close();
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindOperationStream);
  } else {
    bindOperationStream();
  }
})();
