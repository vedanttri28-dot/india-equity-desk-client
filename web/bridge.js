/* Inside Streamlit there is no address to fetch from. This file sits in front of the page's own fetch: each "/api/..." question goes to the
   Streamlit app as a message, and its answer comes back the same way. It shows a sign-in only when the app has access codes in its Secrets. */
window.CLIENT = true;
(() => {
  const real = window.fetch.bind(window), open = new Map(), KEY = "desk_pass";
  let id = 0, n = 0, timer = 0, heard = Date.now(), pass = null, box = null;
  const me = Math.random().toString(36).slice(2, 9) + "-";                     // a reload starts its own numbering, so it never takes an answer meant for the page before
  try { pass = localStorage.getItem(KEY); } catch (e) { /* private window: sign in each time */ }
  const post = (type, more) => parent.postMessage({isStreamlitMessage: true, type: "streamlit:" + type, ...more}, "*");
  const send = extra => post("setComponentValue", {dataType: "json", value: {n: ++n, pass, ask: [...open].map(([k, w]) => w.body ? [k, w.url, w.body] : [k, w.url]), ...extra}});
  const soon = () => { clearTimeout(timer); timer = setTimeout(send, 6); };
  window.fetch = (url, opt) => typeof url === "string" && url.startsWith("/api/") ? new Promise(ok => { open.set(me + ++id, {url, ok, body: opt?.body}); if (!box) soon(); }) : real(url, opt);

  const body = async a => {
    if (!a.z) return a.b;
    const raw = Uint8Array.from(atob(a.b), c => c.charCodeAt(0));
    return new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"))).text();
  };
  function gate(say) {
    if (!box) {
      box = document.createElement("div");
      box.className = "cgate";
      box.innerHTML = `<style>.cgate{position:fixed;inset:0;z-index:9999;display:grid;place-items:center;background:#F6F3EC;color:#1F1B16;font:16px/1.5 Jakarta,system-ui,sans-serif;padding:20px}
        .cgate form{width:min(400px,100%)}.cgate h1{font:500 34px/1.15 Fraunces,Georgia,serif;margin:0 0 8px}.cgate label{display:block;margin:22px 0 6px;font-weight:600}
        .cgate input{width:100%;height:48px;padding:0 14px;font:inherit;border:1px solid #8C8375;border-radius:8px;background:#fff;color:inherit}.cgate button{display:block;text-align:center;width:100%;height:48px;margin-top:12px;border:0;border-radius:8px;background:#0E5446;color:#fff;font:600 16px Jakarta,system-ui,sans-serif;cursor:pointer}
        .cgate button:disabled{opacity:.6}.cgate :focus-visible{outline:3px solid #A67C2D;outline-offset:2px}.cgate .no{color:#9B2C1F;min-height:24px;margin:10px 0 0}</style>
        <form><h1>Fund desk</h1><p>Research on Indian equity funds. Please sign in.</p><label for="cgcode">Your access code</label><input id="cgcode" type="password" autocomplete="current-password" required><button>Sign in</button><p class="no" role="alert"></p></form>`;
      box.querySelector("form").addEventListener("submit", e => { e.preventDefault(); const f = box.querySelector("input"); if (!f.value.trim()) return; box.querySelector("button").disabled = true; box.querySelector(".no").textContent = ""; send({code: f.value.trim()}); });
      document.body.append(box);
    }
    box.querySelector("button").disabled = false;
    box.querySelector(".no").textContent = say || "";
  }

  const css = document.createElement("style");                                 // links into the owner's own records, which are not in this copy
  css.textContent = ["score", "audit", "library", "excel", "method"].map(x => `html body a[href^="#/${x}"][href]`).join() + "{display:none!important}";
  document.head.append(css);

  window.addEventListener("message", async e => {
    if (e.source !== parent || !e.data || e.data.type !== "streamlit:render") return;
    const r = e.data.args && e.data.args.reply;
    if (!r) return;
    heard = Date.now();
    if (!r.ok) {
      if (pass && !r.n) return;                                                 // the first reply comes before we have shown our sign-in
      if (pass) { pass = null; try { localStorage.removeItem(KEY); } catch (x) { /* nothing kept */ } }
      if (r.n === n || !box) gate(r.say);
      return;
    }
    if (r.pass) { pass = r.pass; try { localStorage.setItem(KEY, pass); } catch (x) { /* nothing kept */ } }
    if (box) { box.remove(); box = null; if (open.size) soon(); }
    for (const [k, a] of Object.entries(r.got || {})) {
      const w = open.get(k);
      if (!w) continue;                                                        // answered already: Streamlit repeats the last reply
      open.delete(k);
      w.ok(new Response(await body(a), {status: a.s, headers: {"Content-Type": a.t}}));
    }
    if (r.n === n && r.left && open.size) soon();
  });
  setInterval(() => { if (open.size && !box && Date.now() - heard > 25000) { heard = Date.now(); soon(); } }, 5000);      // the connection dropped on the way: ask again
  post("componentReady", {apiVersion: 1});
  post("setFrameHeight", {height: 900});
  addEventListener("DOMContentLoaded", () => { if (!open.size) soon(); });
})();
