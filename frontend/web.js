"use strict";

// The "Web search" switch. While it is on, messages that start with "search" or "look up" go to
// Tavily. The server decides which words are sent and shows them under Tool activity.

const Web = {
  on: false,
  searching: false, // a message that may be a search is being answered

  setup() {
    const box = $("web-switch");
    box.checked = false; // off after every reload
    box.addEventListener("change", () => this.set(box.checked));
    this.load().catch(() => {});
  },

  async load() {
    const { ok, data } = await api("/api/web/status");
    $("web-switch").disabled = !(ok && data.ready);
    $("web-note").textContent = ok && !data.ready ? data.problem : "";
    $("web-note").hidden = !$("web-note").textContent;
  },

  set(on) {
    this.on = on;
    $("web-sign").hidden = !on;
    if (on) {
      addMessage("notice", 'Web search is on. Start a message with "search" or "look up". Those words go to Tavily, which stores them, so search only for public things.');
    } else if (this.searching) {
      stop();
    }
  },

  about(web, model) {
    if (!web) return model;
    if (!web.sent) return "Nothing was sent to the internet";
    const check = web.sources.length ? "May be wrong: check the sources · " : "";
    return `Sent to Tavily: "${web.sent}" · ${check}${model}`;
  },

  // Links come from Tavily, never from the model. The server allows only http and https.
  sourceList(sources) {
    const list = document.createElement("ol");
    list.className = "sources";
    for (const s of sources) {
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.textContent = s.title;
      if (/^https?:\/\//i.test(s.url)) link.href = s.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const about = document.createElement("span");
      about.textContent = ` ${s.site} · ${s.date || "no date given"}`;
      li.append(link, about);
      list.append(li);
    }
    return list;
  },
};
