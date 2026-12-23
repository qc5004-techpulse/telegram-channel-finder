// واجهة البحث: تاب بحث القنوات + تاب البحث عن نص، وتصدير Excel.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const statusLabels = {
    match: "مطابق للسعر",
    no_range: "سعر بره المدى",
    no_price: "مفيش سعر واضح",
  };
  const verdictLabels = {
    exact: "النص نفسه",
    strong: "مطابقة قوية",
    similar: "كلام مشابه",
    far: "بعيد",
  };

  let lastPayload = null;
  let lastTextPayload = null;
  let mockMode = false;

  // ---------------- أدوات ----------------
  function toast(message, kind) {
    const el = $("toast");
    el.textContent = message;
    el.className = "toast " + (kind || "");
    el.classList.remove("hidden");
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.add("hidden"), kind === "err" ? 9000 : 4500);
  }

  function showLoader(text) {
    $("loaderText").textContent = text || "بندور…";
    $("loader").classList.remove("hidden");
  }

  function hideLoader() {
    $("loader").classList.add("hidden");
  }

  function fmtNumber(value) {
    return Number(value || 0).toLocaleString("en-US");
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function api(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    if (response.status === 401) {
      window.location.href = "/login";
      return { ok: false, error: "الجلسة انتهت.", login: true };
    }
    let data = {};
    try {
      data = await response.json();
    } catch (err) {
      data = { ok: false, error: "رد غير مفهوم من السيرفر." };
    }
    if (!response.ok && !data.error) {
      data.error = "حصل خطأ (" + response.status + ")";
    }
    return data;
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // البحث بيتم في الخلفية على السيرفر، والواجهة بتسأل عن حالته كل شوية.
  async function runJob(startPath, body, onProgress) {
    const started = await api(startPath, body);
    if (!started.ok) return started;
    const jobId = started.job_id;
    let lastLog = "";
    const deadline = Date.now() + 20 * 60 * 1000;
    while (Date.now() < deadline) {
      await sleep(1500);
      let response;
      try {
        response = await fetch("/api/job/" + jobId, { cache: "no-store" });
      } catch (err) {
        continue;
      }
      if (response.status === 401) {
        window.location.href = "/login";
        return { ok: false, error: "الجلسة انتهت.", login: true };
      }
      let data = {};
      try {
        data = await response.json();
      } catch (err) {
        continue;
      }
      if (data.logs && data.logs.length) {
        const latest = data.logs[data.logs.length - 1];
        if (latest !== lastLog) {
          lastLog = latest;
          if (onProgress) onProgress(latest);
        }
      }
      if (data.status === "done") return data.result || { ok: false, error: "مفيش نتيجة راجعة." };
      if (data.status === "error") return { ok: false, error: data.error || "البحث مش ناجح." };
    }
    return { ok: false, error: "البحث خد وقت طويل أوي. جرّب تقلّل عدد القنوات أو الرسائل وجرّب تاني." };
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  // ---------------- التابات ----------------
  function switchTab(name) {
    const isText = name === "text";
    $("panelChannels").classList.toggle("hidden", isText);
    $("panelText").classList.toggle("hidden", !isText);
    $("tabBtnChannels").classList.toggle("active", !isText);
    $("tabBtnText").classList.toggle("active", isText);
  }

  function bindTabs() {
    $("tabBtnChannels").addEventListener("click", () => switchTab("channels"));
    $("tabBtnText").addEventListener("click", () => switchTab("text"));
  }

  // ---------------- الحالة وتسجيل الدخول ----------------
  async function refreshStatus() {
    try {
      const response = await fetch("/api/status", { cache: "no-store" });
      if (response.status === 401 || response.redirected) {
        window.location.href = "/login";
        return;
      }
      const data = await response.json();
      mockMode = !!data.mock_mode;
      if (mockMode) {
        $("authState").innerHTML = "وضع التجربة شغّال: مفيش اتصال بتليجرام، والنتايج بيانات وهمية للتجربة.";
        ["stepSetup", "stepPhone", "stepCode", "stepPassword"].forEach((id) => $(id).classList.add("hidden"));
        $("stepAuthorized").classList.remove("hidden");
      } else if (!data.has_credentials) {
        $("authState").innerHTML = '<span class="pill pill-bad">محتاج مفاتيح تليجرام</span> املأ API_ID و API_HASH الأول.';
        ["stepAuthorized", "stepPhone", "stepCode", "stepPassword"].forEach((id) => $(id).classList.add("hidden"));
        $("stepSetup").classList.remove("hidden");
        $("authCard").classList.remove("hidden");
      } else if (data.authorized) {
        $("authState").innerHTML = '<span class="pill pill-ok">الجلسة شغّالة — مسجّل دخول</span>';
        ["stepSetup", "stepPhone", "stepCode", "stepPassword"].forEach((id) => $(id).classList.add("hidden"));
        $("stepAuthorized").classList.remove("hidden");
      } else {
        const err = data.error ? " — " + data.error : "";
        $("authState").innerHTML = '<span class="pill pill-bad">مش مسجّل دخول</span> سجّل رقمك الأول.' + err;
        $("stepSetup").classList.add("hidden");
        $("stepAuthorized").classList.add("hidden");
        $("stepPhone").classList.remove("hidden");
        $("authCard").classList.remove("hidden");
      }
    } catch (err) {
      $("authState").textContent = "مش قادر أوصل للسيرفر.";
    }
  }

  function bindAuth() {
    $("authToggle").addEventListener("click", () => $("authCard").classList.toggle("hidden"));

    $("disconnectBtn").addEventListener("click", async () => {
      if (!window.confirm("متأكد إنك عايز تفصل الحساب؟ الجلسة هتتشال من السيرفر وهتحتاج تسجّل دخول تاني.")) return;
      $("disconnectBtn").disabled = true;
      try {
        const data = await api("/api/auth/logout", {});
        if (!data.ok) return toast(data.error || "مش قادر أفصل الحساب.", "err");
        toast("تم فصل الحساب، والجلسة اتشالت من السيرفر.", "ok");
        refreshStatus();
      } finally {
        $("disconnectBtn").disabled = false;
      }
    });

    $("saveSetupBtn").addEventListener("click", async () => {
      const apiId = $("apiIdInput").value.trim();
      const apiHash = $("apiHashInput").value.trim();
      if (!apiId || !apiHash) return toast("اكتب API ID و API HASH الأول.", "err");
      $("saveSetupBtn").disabled = true;
      try {
        const data = await api("/api/setup", { api_id: apiId, api_hash: apiHash });
        if (!data.ok) return toast(data.error || "مش قادر أحفظ المفاتيح.", "err");
        $("apiHashInput").value = "";
        toast("المفاتيح اتحفظت. اكتب رقمك وكود تليجرام دلوقتي.", "ok");
        refreshStatus();
      } finally {
        $("saveSetupBtn").disabled = false;
      }
    });

    $("sendCodeBtn").addEventListener("click", async () => {
      const phone = $("phoneInput").value.trim();
      if (!phone) return toast("اكتب رقم الموبايل الأول.", "err");
      const data = await api("/api/auth/send-code", { phone });
      if (!data.ok) return toast(data.error || "مش قادر أبعت الكود.", "err");
      if (data.authorized) {
        toast("الجلسة شغّالة أصلاً.", "ok");
        return refreshStatus();
      }
      $("stepCode").classList.remove("hidden");
      toast("بعتنالك كود على تليجرام. اكتبه هنا.", "ok");
    });

    $("verifyCodeBtn").addEventListener("click", async () => {
      const code = $("codeInput").value.trim();
      if (!code) return toast("اكتب الكود اللي وصلّك.", "err");
      const data = await api("/api/auth/verify-code", { code });
      if (!data.ok) return toast(data.error || "الكود مش مقبول.", "err");
      if (data.needs_password) {
        $("stepPassword").classList.remove("hidden");
        return toast("الحساب عليه تحقق بخطوتين، اكتب الباسورد.", "ok");
      }
      toast("تم تسجيل الدخول.", "ok");
      refreshStatus();
    });

    $("verifyPassBtn").addEventListener("click", async () => {
      const password = $("passwordInput").value;
      if (!password) return toast("اكتب باسورد التحقق بخطوتين.", "err");
      const data = await api("/api/auth/verify-password", { password });
      if (!data.ok) return toast(data.error || "الباسورد مش مقبول.", "err");
      $("passwordInput").value = "";
      toast("تم تسجيل الدخول.", "ok");
      refreshStatus();
    });
  }

  // ---------------- الإعدادات ----------------
  function bindSettings() {
    $("saveSettingsBtn").addEventListener("click", async () => {
      const data = await api("/api/settings", {
        max_channels: $("maxChannels").value,
        delay_seconds: $("delaySeconds").value,
        messages_per_channel: $("messagesPerChannel").value,
      });
      $("maxChannels").value = data.max_channels;
      $("delaySeconds").value = data.delay_seconds;
      $("messagesPerChannel").value = data.messages_per_channel;
      toast("الإعدادات اتحفظت.", "ok");
    });
  }

  // ---------------- تاب ١: رسم نتايج القنوات ----------------
  function statusBadge(row) {
    if (row.status === "match") {
      return '<span class="pill pill-ok">' + statusLabels.match + "</span>";
    }
    if (row.status === "no_range") {
      return '<span class="pill pill-bad">' + statusLabels.no_range + "</span>";
    }
    return '<span class="pill pill-neutral">' + statusLabels.no_price + "</span>";
  }

  function priceChips(row) {
    const prices = row.prices || [];
    if (!prices.length) return '<span class="sample">مفيش أرقام بجنيه في الرسائل الأخيرة</span>';
    const hits = row.matched_prices || [];
    const shown = prices.slice(0, 6);
    const chips = shown
      .map((price) => {
        const hit = hits.indexOf(price) !== -1 ? " hit" : "";
        return '<span class="price-chip' + hit + '">' + fmtNumber(price) + " ج.م</span>";
      })
      .join("");
    const more = prices.length > shown.length ? '<span class="sample">+ ' + (prices.length - shown.length) + " سعر كمان</span>" : "";
    const sample = row.samples && row.samples[0] ? '<div class="sample">' + escapeHtml(row.samples[0].text) + "</div>" : "";
    return chips + more + sample;
  }

  function renderResults() {
    if (!lastPayload) return;
    const onlyMatched = $("onlyMatched").checked;
    const rows = onlyMatched
      ? lastPayload.results.filter((row) => row.status === "match")
      : lastPayload.results;

    const body = $("resultsBody");
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="empty">مفيش قنوات مطابقة للشروط دي. جرّب توسّع مدى السعر أو تغيّر الكلمة.</td></tr>';
    } else {
      body.innerHTML = rows
        .map((row) => {
          const muted = row.status === "match" ? "" : "row-muted";
          return (
            '<tr class="' + muted + '">' +
              '<td><div class="ch-name">' + escapeHtml(row.title) + "</div>" +
                '<div class="ch-about">' + escapeHtml(row.about || "") + "</div></td>" +
              '<td class="link"><a href="' + escapeHtml(row.link) + '" target="_blank" rel="noopener">' + escapeHtml(row.link.replace("https://", "")) + "</a></td>" +
              '<td class="num">' + fmtNumber(row.subscribers) + "</td>" +
              "<td>" + priceChips(row) + "</td>" +
              "<td>" + statusBadge(row) + "</td>" +
            "</tr>"
          );
        })
        .join("");
    }

    $("resultsCard").classList.remove("hidden");
    $("tableHint").textContent = onlyMatched
      ? "بنتعرض القنوات اللي فيها سعر داخل المدى بس."
      : "الترتيب: المطابق الأول، وبعده الأعلى مشتركين.";
  }

  function renderSummary(payload) {
    const minText = payload.min_price != null ? fmtNumber(payload.min_price) : "بدون حد";
    const maxText = payload.max_price != null ? fmtNumber(payload.max_price) : "بدون حد";
    const mockNote = payload.mock ? ' <span class="pill pill-warn">بيانات تجريبية</span>' : "";
    $("summary").innerHTML =
      "كلمة البحث: <b>" + escapeHtml(payload.keyword) + "</b> — المدى: <b>" + minText + " → " + maxText + " ج.م</b>" +
      " — لقينا <b>" + payload.matched_count + "</b> قناة مطابقة من <b>" + payload.scanned + "</b> قناة اتفحصت" +
      " — الوقت: <b>" + payload.elapsed_seconds + " ثانية</b>" + mockNote;
  }

  function bindSearch() {
    $("searchForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const keyword = $("keyword").value.trim();
      if (!keyword) return toast("اكتب كلمة البحث الأول.", "err");

      $("searchBtn").disabled = true;
      showLoader("بندور على القنوات…");
      try {
        const payload = await runJob("/api/search/start", {
          keyword: keyword,
          min_price: $("minPrice").value || null,
          max_price: $("maxPrice").value || null,
          max_channels: $("maxChannels").value,
          delay_seconds: $("delaySeconds").value,
        }, (log) => showLoader(log));
        if (!payload.ok) {
          toast(payload.error || "البحث مش ناجح.", "err");
          return;
        }
        lastPayload = payload;
        renderSummary(payload);
        renderResults();
        $("resultsCard").scrollIntoView({ behavior: "smooth", block: "start" });
        if (payload.matched_count === 0) {
          toast("مفيش قناة فيها سعر داخل المدى. جرّب مدى أوسع.", "err");
        }
      } catch (err) {
        toast("حصل خطأ في الاتصال بالسيرفر.", "err");
      } finally {
        $("searchBtn").disabled = false;
        hideLoader();
      }
    });

    $("onlyMatched").addEventListener("change", renderResults);
  }

  function bindExport() {
    $("exportBtn").addEventListener("click", async () => {
      if (!lastPayload || !lastPayload.results.length) {
        return toast("اعمل بحث الأول عشان تصدّر نتايج.", "err");
      }
      $("exportBtn").disabled = true;
      try {
        const response = await fetch("/api/export", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            results: lastPayload.results,
            keyword: lastPayload.keyword,
            min_price: lastPayload.min_price,
            max_price: lastPayload.max_price,
          }),
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          return toast(data.error || "التصدير مش ناجح.", "err");
        }
        downloadBlob(await response.blob(), "نتائج_قنوات_تليجرام.xlsx");
        toast("ملف Excel اتنزّل.", "ok");
      } finally {
        $("exportBtn").disabled = false;
      }
    });
  }

  // ---------------- تاب ٢: البحث عن نص ----------------
  function scoreBar(score) {
    const percent = Math.round(Number(score || 0) * 100);
    const kind = percent >= 97 ? "bar-exact" : percent >= 85 ? "bar-strong" : percent >= 60 ? "bar-similar" : "bar-far";
    return (
      '<div class="score">' +
        '<span class="score-num">' + percent + "%</span>" +
        '<div class="bar"><div class="bar-fill ' + kind + '" style="width:' + percent + '%"></div></div>' +
      "</div>"
    );
  }

  function matchesLabel(count) {
    if (count === 2) return "رسالتين قريبة";
    if (count <= 10) return count + " رسائل قريبة";
    return count + " رسالة قريبة";
  }

  function verdictBadge(row) {
    const kind = row.verdict || "far";
    const css = kind === "exact" ? "pill-ok" : kind === "strong" ? "pill-ok" : kind === "similar" ? "pill-warn" : "pill-neutral";
    return '<span class="pill ' + css + '">' + (verdictLabels[kind] || "") + "</span>";
  }

  function renderTextResults() {
    if (!lastTextPayload) return;
    const rows = lastTextPayload.results || [];
    const body = $("textResultsBody");

    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="empty">مفيش أي رسالة قريبة من النص ده. جرّب تلصق جزء أوضح أو أطول من النص.</td></tr>';
    } else {
      body.innerHTML = rows
        .map((row) => {
          const link = row.link
            ? '<a href="' + escapeHtml(row.link) + '" target="_blank" rel="noopener">' + escapeHtml(row.link.replace("https://", "")) + "</a>"
            : '<span class="sample">قناة بدون لينك عام</span>';
          const date = row.date ? escapeHtml(row.date.slice(0, 10)) : "—";
          return (
            "<tr>" +
              '<td><div class="ch-name">' + escapeHtml(row.title) + "</div>" + verdictBadge(row) +
                (row.matches > 1 ? '<div class="sample">' + matchesLabel(row.matches) + "</div>" : "") + "</td>" +
              '<td class="link">' + link + "</td>" +
              "<td>" + scoreBar(row.score) + "</td>" +
              '<td><div class="snippet">' + escapeHtml(row.snippet) + "</div></td>" +
              '<td class="num">' + date + "</td>" +
            "</tr>"
          );
        })
        .join("");
    }

    $("textResultsCard").classList.remove("hidden");

    const top = rows[0];
    const head = $("textSummary");
    const mockNote = lastTextPayload.mock ? ' <span class="pill pill-warn">بيانات تجريبية</span>' : "";
    if (!top) {
      head.innerHTML = "مفيش نتايج. " + mockNote;
    } else if (top.score >= 0.97) {
      head.innerHTML =
        "النص ده موجود بنفسه في قناة <b>" + escapeHtml(top.title) + "</b> (تشابه " + Math.round(top.score * 100) + "%)" +
        " — اتفحصت <b>" + fmtNumber(lastTextPayload.messages_scanned) + "</b> رسالة في <b>" + lastTextPayload.elapsed_seconds + "</b> ثانية" + mockNote;
    } else if (top.score >= 0.85) {
      head.innerHTML =
        "أقرب قناة للنص ده: <b>" + escapeHtml(top.title) + "</b> بتشابه " + Math.round(top.score * 100) + "%" +
        " — غالبًا النص متعدّل شوية أو منسوخ منها" + mockNote;
    } else {
      head.innerHTML =
        "مفيش تطابق قوي، ودي أقرب القنوات للنص (أعلى تشابه " + Math.round(top.score * 100) + "%)" + mockNote;
    }

    $("textHint").textContent =
      "النتايج مرتبة بنسبة التشابه. النسبة دي تقديرية (مقارنة نصية)، فالأفضل تراجع المقتطف واللينك بنفسك. البحث بيغطي القنوات والمجموعات العامة اللي تليجرام بيفهرسها.";
  }

  function bindTextSearch() {
    $("textForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const text = $("textQuery").value.trim();
      if (text.length < 8) return toast("الصق نص أطول شوية عشان نقدر ندور عليه.", "err");

      $("textSearchBtn").disabled = true;
      showLoader("بندور على النص في القنوات…");
      try {
        const payload = await runJob("/api/search-text/start", {
          text: text,
          limit: $("textLimit").value,
          max_channels: $("textMaxChannels").value,
        }, (log) => showLoader(log));
        if (!payload.ok) {
          toast(payload.error || "البحث مش ناجح.", "err");
          return;
        }
        lastTextPayload = payload;
        renderTextResults();
        $("textResultsCard").scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (err) {
        toast("حصل خطأ في الاتصال بالسيرفر.", "err");
      } finally {
        $("textSearchBtn").disabled = false;
        hideLoader();
      }
    });

    $("textExportBtn").addEventListener("click", async () => {
      if (!lastTextPayload || !lastTextPayload.results.length) {
        return toast("اعمل بحث عن نص الأول.", "err");
      }
      $("textExportBtn").disabled = true;
      try {
        const response = await fetch("/api/export", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ kind: "text", results: lastTextPayload.results }),
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          return toast(data.error || "التصدير مش ناجح.", "err");
        }
        downloadBlob(await response.blob(), "نتائج_البحث_عن_نص.xlsx");
        toast("ملف Excel اتنزّل.", "ok");
      } finally {
        $("textExportBtn").disabled = false;
      }
    });
  }

  // ---------------- تجربة سريعة ----------------
  function maybeDemo() {
    const params = new URLSearchParams(window.location.search);
    if (!params.has("demo")) return;
    const which = params.get("demo");
    if (which === "text") {
      switchTab("text");
      $("textQuery").value = params.get("q") ||
        "عرض الأسبوع: طقم كامل 1200 ج.م بدل 1500 جنيه";
      $("textForm").dispatchEvent(new Event("submit", { cancelable: true }));
      return;
    }
    $("keyword").value = params.get("keyword") || "مكتب هدوم شبابي";
    $("minPrice").value = params.get("min") || "200";
    $("maxPrice").value = params.get("max") || "1000";
    $("searchForm").dispatchEvent(new Event("submit", { cancelable: true }));
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindTabs();
    bindAuth();
    bindSettings();
    bindSearch();
    bindExport();
    bindTextSearch();
    refreshStatus().then(maybeDemo);
  });
})();
