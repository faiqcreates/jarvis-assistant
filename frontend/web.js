"use strict";

// The "Web search" switch. While it is on, "search ..." goes to Tavily at once. For other questions
// the user is offered a search, and nothing is sent until they click the button.
// "Hands-free search" lets a clear request after "Hey Jarvis" search without a click.

const Web = {
  on: false,
  handsFree: false, // a clear "Hey Jarvis" request may search. Only while web search is on
  groq: false, // Groq writes the search answers. Only while web search is on
  groqReady: false,
  searching: false, // a message that may be a search is being answered

  setup() {
    const box = $("web-switch");
    box.checked = false; // off after every reload
    box.addEventListener("change", () => this.set(box.checked));
    const handsFree = $("hands-free-search-switch");
    handsFree.checked = false;
    handsFree.addEventListener("change", () => this.setHandsFree(handsFree.checked));
    const groq = $("groq-switch");
    groq.checked = false;
    groq.addEventListener("change", () => this.setGroq(groq.checked));
    this.load().catch(() => {});
  },

  async load() {
    const { ok, data } = await api("/api/web/status");
    $("web-switch").disabled = !(ok && data.ready);
    $("web-note").textContent = ok && !data.ready ? data.problem : "";
    $("web-note").hidden = !$("web-note").textContent;
    this.groqReady = Boolean(ok && data.groq_ready);
    $("groq-note").textContent = ok && data.ready && !data.groq_ready ? data.groq_problem : "";
    $("groq-note").hidden = !$("groq-note").textContent;
  },

  set(on) {
    this.on = on;
    $("web-sign").hidden = !on;
    $("hands-free-search-switch").disabled = !on;
    $("groq-switch").disabled = !(on && this.groqReady);
    if (on) {
      addMessage("notice", 'Web search is on. Say "search ..." to search at once. For other questions I show a "Search the web" button. The words you search for go to Tavily, which stores them, so search only for public things.');
    } else {
      if (this.handsFree) this.setHandsFree(false);
      if (this.groq) this.setGroq(false);
      this.removeOffer();
      if (this.searching) stop();
    }
  },

  setHandsFree(on) {
    this.handsFree = on;
    $("hands-free-search-switch").checked = on;
    $("hands-free-search-sign").hidden = !on;
    if (on) {
      addMessage("notice", 'Hands-free search is on. After "Hey Jarvis", a clear request such as "search the web for ..." goes to Tavily at once, without a click. A TV or another person could also start one. Unclear or private-looking words wait in a box. If "Groq for search answers" is on, Groq also gets the words and the web results.');
    } else if (this.searching && handsFreeTurn === turn) {
      stop();
    }
  },

  setGroq(on) {
    this.groq = on;
    $("groq-switch").checked = on;
    $("groq-sign").hidden = !on;
    const note = $("web-offer-note");
    if (note) note.textContent = this.offerNote();
    if (on) {
      addMessage("notice", 'Groq now writes web search answers, also hands-free ones after "Hey Jarvis". It gets your search words and the web results, never files or earlier messages. Everything else stays with the local model.');
    } else if (this.searching) {
      stop();
    }
  },

  offerNote() {
    return this.groq
      ? "Nothing is sent until you click. Then only the words in this box go to Tavily, and those words and the web results go to Groq."
      : "Nothing is sent until you click. Then only the words in this box go to Tavily.";
  },

  about({ web, offer }, model) {
    if (!web) return typeof offer === "string" ? `Not from the web: may be wrong or out of date · ${model}` : model;
    if (!web.sent) return "Nothing was sent to the internet";
    const check = web.sources.length ? "May be wrong: check the sources · " : "";
    const groq = web.groq ? " · Words and web results also sent to Groq" : "";
    return `Sent to Tavily: "${web.sent}"${groq} · ${check}${model}`;
  },

  // "Search the web for this?" under the last answer. Enter does nothing here: only the button sends.
  offer(words, spoken) {
    const box = document.createElement("div");
    box.id = "web-offer";
    box.className = "web-offer";
    const label = document.createElement("label");
    label.htmlFor = "web-query";
    label.textContent = "Search the web for this?";
    const input = document.createElement("input");
    input.id = "web-query";
    input.type = "text";
    input.maxLength = 200;
    input.autocomplete = "off";
    input.value = words;
    input.placeholder = "Type what to search for";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Search the web";
    const note = document.createElement("p");
    note.className = "muted";
    note.id = "web-offer-note";
    note.textContent = this.offerNote();
    const update = () => { button.disabled = !input.value.trim(); };
    input.addEventListener("input", update);
    update();
    button.addEventListener("click", () => {
      const query = input.value.trim();
      if (!query || !this.on || BUSY.includes(phase)) return;
      submitText(query, spoken, undefined, true);
    });
    box.append(label, input, button, note);
    $("messages").lastElementChild.append(box);
    window.scrollTo(0, document.documentElement.scrollHeight);
  },

  removeOffer() {
    const box = $("web-offer");
    if (box) box.remove();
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
