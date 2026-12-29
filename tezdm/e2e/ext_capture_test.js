// Chrome download capture in the extension: TezDM takes a download only when it can
// get the file; otherwise Chrome's own (paused) download goes on.  node e2e/ext_capture_test.js
const fs = require("fs"), vm = require("vm"), path = require("path");
const src = fs.readFileSync(path.join(__dirname, "..", "extension", "background.js"), "utf8");

function load(appAnswer) {
  const calls = [], listeners = {};
  const noop = () => {};
  const evt = name => ({ addListener: fn => { listeners[name] = fn; }, removeListener: noop, hasListener: () => false });
  const deep = (prefix) => new Proxy(function () {}, {
    get: (_, k) => {
      if (k === "then") return undefined;
      if (/^on[A-Z]/.test(k)) return evt(prefix + "." + k);
      return deep(prefix + "." + String(k));
    },
    apply: (_, __, args) => { calls.push([prefix, args]); return Promise.resolve(prefix.endsWith(".search") ? [{ state: "in_progress" }] : prefix.endsWith(".get") ? {} : undefined); }
  });
  const chrome = deep("chrome");
  const fetch = async (url, opts) => {
    calls.push(["fetch", [url, opts && opts.body]]);
    if (url.endsWith("/ping")) return { ok: true, json: async () => ({}) };
    if (url.endsWith("/add")) return { ok: true, json: async () => appAnswer };
    return { ok: true, json: async () => ({}) };
  };
  const ctx = { chrome, fetch, navigator: { userAgent: "UA" }, console, setTimeout, clearTimeout, setInterval, clearInterval, URL, AbortController, Promise };
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  return { calls, listeners };
}

async function run(name, answer, expect) {
  const { calls, listeners } = load(answer);
  await listeners["chrome.downloads.onCreated"]({ id: 7, url: "https://site/x.pdf", finalUrl: "https://site/x.pdf", filename: "C:\\\\x.pdf", referrer: "https://site/" });
  const did = calls.map(c => c[0]).filter(n => /downloads\.(pause|cancel|erase|resume|download)$/.test(n)).map(n => n.split(".").pop());
  const add = calls.find(c => c[0] === "fetch" && String(c[1][0]).endsWith("/add"));
  const sentCheck = add && JSON.parse(add[1][1]).check === true;
  const ok = JSON.stringify(did) === JSON.stringify(expect) && sentCheck;
  console.log((ok ? "PASS " : "FAIL ") + name + ": " + did.join(", ") + (sentCheck ? "" : " (no check sent)"));
  return ok;
}

(async () => {
  const results = [
    await run("TezDM can get it -> takes it", { ok: true, take: true }, ["pause", "cancel", "erase"]),
    await run("TezDM cannot get it -> Chrome goes on", { ok: true, take: false, error: "web page" }, ["pause", "resume"]),
    await run("older TezDM (no answer) -> takes it", { ok: true }, ["pause", "cancel", "erase"]),
  ];
  if (results.includes(false)) process.exit(1);
})();
