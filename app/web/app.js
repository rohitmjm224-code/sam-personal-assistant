(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };

  // Browser storage can be unavailable, so every use is guarded.
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
    del: function (k) { try { localStorage.removeItem(k); } catch (e) {} }
  };

  var token = store.get("samToken") || "";
  var busy = false;
  var WAITING = "Sam's server is waking up. This can take about a minute\u2026";
  var SLOW = "Still working\u2026 If Sam's server was asleep, the first answer can take about a minute.";

  // On a hosted Sam the server keeps nothing about you. This device holds
  // your recent chat and memories and sends them with each message.
  var cloud = null;
  try { cloud = JSON.parse(store.get("samState") || "null"); } catch (e) { cloud = null; }
  var transcript = [];
  try { transcript = JSON.parse(store.get("samLog") || "[]"); } catch (e) { transcript = []; }
  if (!Array.isArray(transcript)) transcript = [];

  var sleep = function (ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); };

  // ---- Showing text safely -------------------------------------------
  // Text is always added with textContent and text nodes, never as HTML,
  // because Sam's answers contain text copied from web pages.
  function addLinked(el, text) {
    var pattern = /https?:\/\/[^\s<>"')]+/g, last = 0, match;
    while ((match = pattern.exec(text)) !== null) {
      var url = match[0].replace(/[.,;:!?]+$/, "");
      if (match.index > last) el.appendChild(document.createTextNode(text.slice(last, match.index)));
      var a = document.createElement("a");
      a.href = url; a.textContent = url; a.target = "_blank"; a.rel = "noopener noreferrer";
      el.appendChild(a);
      last = match.index + url.length;
      pattern.lastIndex = last;
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
  }

  // A small, safe Markdown reader: code blocks, headings, lists, **bold**,
  // `code` and links.
  function inline(el, text) {
    var pattern = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(https?:\/\/[^\s<>"')]+)/g, last = 0, m;
    while ((m = pattern.exec(text)) !== null) {
      if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
      if (m[1]) {
        var code = document.createElement("code");
        code.textContent = m[1].slice(1, -1); el.appendChild(code);
        last = m.index + m[1].length;
      } else if (m[2]) {
        var bold = document.createElement("strong");
        bold.textContent = m[2].slice(2, -2); el.appendChild(bold);
        last = m.index + m[2].length;
      } else {
        var url = m[3].replace(/[.,;:!?]+$/, "");
        var a = document.createElement("a");
        a.href = url; a.textContent = url; a.target = "_blank"; a.rel = "noopener noreferrer";
        el.appendChild(a);
        last = m.index + url.length;
        pattern.lastIndex = last;
      }
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
  }

  function renderMarkdown(el, text) {
    var lines = String(text).replace(/\r/g, "").split("\n"), i = 0, para = [];
    var item = /^\s*(?:[-*]|\d+\.)\s+(.*)$/;
    function flush() {
      if (!para.length) return;
      var p = document.createElement("p");
      inline(p, para.join("\n")); el.appendChild(p); para = [];
    }
    while (i < lines.length) {
      var line = lines[i];
      if (/^```/.test(line)) {
        flush();
        var code = []; i++;
        while (i < lines.length && !/^```/.test(lines[i])) { code.push(lines[i]); i++; }
        i++;
        var pre = document.createElement("pre"), inner = document.createElement("code");
        inner.textContent = code.join("\n"); pre.appendChild(inner); el.appendChild(pre);
        continue;
      }
      var heading = /^#{1,3}\s+(.*)$/.exec(line);
      if (heading) {
        flush();
        var h = document.createElement("div"); h.className = "h";
        inline(h, heading[1]); el.appendChild(h); i++;
        continue;
      }
      if (item.test(line)) {
        flush();
        var list = document.createElement(/^\s*\d+\./.test(line) ? "ol" : "ul"), found;
        while (i < lines.length && (found = item.exec(lines[i])) !== null) {
          var li = document.createElement("li");
          inline(li, found[1]); list.appendChild(li); i++;
        }
        el.appendChild(list);
        continue;
      }
      if (line.trim() === "") { flush(); i++; continue; }
      para.push(line); i++;
    }
    flush();
  }

  // Sketches are shown as images, so nothing inside them can run.
  function addSketch(el, svg) {
    var url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    var img = document.createElement("img");
    img.className = "sketch"; img.alt = "Sketch drawn by Sam"; img.src = url;
    el.appendChild(img);
    var save = document.createElement("a");
    save.className = "save"; save.href = url; save.download = "sam-sketch.svg";
    save.textContent = "Save sketch"; el.appendChild(save);
  }

  function addBubble(who) {
    var div = document.createElement("div");
    div.className = "msg " + who;
    $("hint").classList.add("hidden");
    $("log").appendChild(div);
    return div;
  }

  function showEntry(entry) {
    var div = addBubble(entry.who);
    if (entry.who === "user") addLinked(div, entry.text);
    else {
      renderMarkdown(div, entry.text);
      if (typeof entry.svg === "string" && entry.svg) addSketch(div, entry.svg);
    }
    return div;
  }

  function scrollDown() {
    var last = $("log").lastElementChild;
    if (last && last.scrollIntoView) last.scrollIntoView({ block: "end" });
  }

  // Keeps the visible chat across reloads, within a size limit.
  function remember(entry) {
    transcript.push(entry);
    transcript = transcript.slice(-40);
    var text = JSON.stringify(transcript);
    while (text.length > 900000 && transcript.length > 1) {
      transcript.shift();
      text = JSON.stringify(transcript);
    }
    store.set("samLog", text);
  }

  function saveState() {
    if (cloud) store.set("samState", JSON.stringify(cloud)); else store.del("samState");
  }

  // ---- Screens ----------------------------------------------------------
  function show(loggedIn) {
    ["top", "log", "composer"].forEach(function (id) { $(id).classList.toggle("hidden", !loggedIn); });
    $("login").style.display = loggedIn ? "none" : "block";
    if (loggedIn) $("input").focus(); else $("tokenInput").focus();
  }

  function setStatus(text) { $("status").textContent = text; }

  // Wakes a sleeping server while you are still typing.
  async function wakeServer() {
    setStatus("Connecting\u2026");
    for (var attempt = 0; attempt < 12; attempt++) {
      try {
        var response = await fetch("/health", { cache: "no-store" });
        var data = await response.json();
        if (data && data.status === "healthy") { setStatus("Ready"); return; }
        setStatus("Starting\u2026");
      } catch (error) {
        setStatus("Waking up the server (up to a minute)\u2026");
      }
      await sleep(5000);
    }
    setStatus("Server not responding");
  }

  function speak(text) {
    if (!("speechSynthesis" in window)) return;
    var clean = String(text).replace(/https?:\/\/\S+/g, "").trim();
    if (!clean) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(clean));
  }

  function errorText(data, status) {
    var detail = data && data.detail;
    return "Error " + status + (typeof detail === "string" ? ": " + detail : "");
  }

  // Sends a message. A server that is still waking up answers with a plain
  // 502, 503 or 504 (or no answer), so those are retried a few times.
  async function post(path, body, bubble) {
    for (var attempt = 1; attempt <= 4; attempt++) {
      var controller = new AbortController();
      var timer = setTimeout(function () { controller.abort(); }, 90000);
      try {
        var response = await fetch(path, {
          method: "POST",
          headers: { "Content-Type": "application/json", "Authorization": "Bearer " + token },
          body: JSON.stringify(body),
          signal: controller.signal
        });
        clearTimeout(timer);
        var data = null;
        try { data = await response.clone().json(); } catch (e) {}
        var gateway = [502, 503, 504].indexOf(response.status) !== -1;
        var hasDetail = data && typeof data.detail === "string";
        if (gateway && !hasDetail && attempt < 4) {
          bubble.textContent = WAITING;
          await sleep(8000);
          continue;
        }
        return { response: response, data: data };
      } catch (error) {
        clearTimeout(timer);
        if (error.name === "AbortError" || attempt === 4) throw error;
        bubble.textContent = WAITING;
        await sleep(8000);
      }
    }
  }

  async function send() {
    var text = $("input").value.trim();
    if (!text || busy) return;
    busy = true; $("send").disabled = true;
    var userEntry = { who: "user", text: text };
    showEntry(userEntry); remember(userEntry);
    $("input").value = "";
    var bubble = addBubble("sam");
    bubble.textContent = "Sam is thinking\u2026";
    scrollDown();
    var slow = setTimeout(function () { if (busy) bubble.textContent = SLOW; }, 12000);
    try {
      var body = { message: text };
      if (cloud) body.state = cloud;
      var result = await post("/chat", body, bubble);
      var response = result.response, data = result.data;
      bubble.textContent = "";
      if (response.status === 401) {
        bubble.textContent = "That token was not accepted. Please enter it again.";
        store.del("samToken"); token = ""; show(false);
      } else if (!response.ok) {
        bubble.textContent = errorText(data, response.status);
      } else {
        renderMarkdown(bubble, data.reply);
        var svg = typeof data.svg === "string" && data.svg ? data.svg : null;
        if (svg) addSketch(bubble, svg);
        remember({ who: "sam", text: String(data.reply), svg: svg });
        cloud = data.state || null;
        saveState();
        if ($("speakOn").checked) speak(data.spoken || data.reply);
      }
    } catch (error) {
      bubble.textContent = error.name === "AbortError"
        ? "Sam took too long to answer."
        : "Could not reach Sam. Check your connection, or try again in a minute.";
    } finally {
      clearTimeout(slow);
      busy = false; $("send").disabled = false;
      scrollDown();
    }
  }

  function newChat() {
    if (busy) return;
    var log = $("log");
    while (log.lastChild && log.lastChild !== $("hint")) log.removeChild(log.lastChild);
    $("hint").classList.remove("hidden");
    transcript = []; store.del("samLog");
    if (cloud) { cloud.history = []; cloud.pending = null; saveState(); }
    // A server that keeps its own chat (on your Mac) is asked to start fresh.
    fetch("/reset", { method: "POST", headers: { "Authorization": "Bearer " + token } }).catch(function () {});
  }

  // ---- Wiring ---------------------------------------------------------
  $("tokenSave").addEventListener("click", function () {
    var value = $("tokenInput").value.trim();
    if (!value) return;
    token = value; store.set("samToken", token); $("tokenInput").value = ""; show(true);
  });
  $("tokenInput").addEventListener("keydown", function (e) { if (e.key === "Enter") $("tokenSave").click(); });
  $("signOut").addEventListener("click", function () { store.del("samToken"); token = ""; show(false); });
  $("newChat").addEventListener("click", newChat);
  $("send").addEventListener("click", send);
  $("speakOn").checked = store.get("samSpeak") === "1";
  $("speakOn").addEventListener("change", function () {
    store.set("samSpeak", $("speakOn").checked ? "1" : "0");
    if (!$("speakOn").checked && "speechSynthesis" in window) window.speechSynthesis.cancel();
  });

  // Install button, shown when the browser says the app can be installed.
  var installEvent = null;
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault(); installEvent = event; $("install").classList.remove("hidden");
  });
  window.addEventListener("appinstalled", function () { $("install").classList.add("hidden"); });
  $("install").addEventListener("click", async function () {
    if (!installEvent) return;
    installEvent.prompt();
    try { await installEvent.userChoice; } catch (e) {}
    installEvent = null; $("install").classList.add("hidden");
  });

  transcript.forEach(showEntry);
  show(Boolean(token));
  scrollDown();
  wakeServer();

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();
