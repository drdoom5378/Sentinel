import { FFmpeg } from "./vendor/ffmpeg/index.js";
import { toBlobURL } from "./vendor/util/index.js";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const $ = (id) => document.getElementById(id);
const status = (t) => { $("status").textContent = t; };
const PIPE_FILES = ["engine.py", "darkfmt.py", "layout.py", "render_frames.py",
  "dev_d/host_d.py"];
const GF = "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/ibmplexmono/";
const OS = "https://cdn.jsdelivr.net/gh/marcologous/Open-Sauce-Fonts@master/fonts/ttf/";
const FONT_FILES = { "IBMPlexMono-Medium.ttf": GF, "IBMPlexMono-SemiBold.ttf": GF, "IBMPlexMono-Bold.ttf": GF,
  "OpenSauceSans-Black.ttf": OS, "OpenSauceSans-Bold.ttf": OS, "OpenSauceSans-ExtraBold.ttf": OS, "OpenSauceSans-SemiBold.ttf": OS };

const emojiDone = new Set();
function emojiChars(text) {
  const out = new Set();
  for (const ch of text || "") {
    const o = ch.codePointAt(0);
    if (o >= 0x1f000 || (o >= 0x2600 && o <= 0x27bf) || (o >= 0x2b00 && o <= 0x2bff) || [0x231a, 0x231b, 0x23f0, 0x25b6, 0x2139, 0x2122].includes(o)) out.add(ch);
  }
  return out;
}
async function loadEmojiFor(text) {
  const base = ["\ud83d\udcac", "\ud83d\udc47", "\ud83d\udc40", "\ud83d\udccc", "\ud83d\ude05", "\u2b07\ufe0f"];
  const want = new Set([...emojiChars(text), ...base.flatMap(e => [...emojiChars(e)])]);
  for (const ch of want) {
    const cp = ch.codePointAt(0).toString(16);
    if (emojiDone.has(cp)) continue;
    emojiDone.add(cp);
    try {
      const r = await fetch(`https://fonts.gstatic.com/s/e/notoemoji/latest/${cp}/512.png`);
      if (r.ok) py.FS.writeFile(`/pipeline/emoji/${cp.toUpperCase()}.png`, new Uint8Array(await r.arrayBuffer()));
    } catch (e) {}
  }
}
async function unpackTarGz(url, dest) {
  mkdirs(dest);
  const gz = await (await fetch(url)).arrayBuffer();
  const tar = new Uint8Array(await new Response(new Blob([gz]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  for (let off = 0; off + 512 <= tar.length;) {
    const head = tar.subarray(off, off + 512);
    const name = new TextDecoder().decode(head.subarray(0, 100)).replace(/\0.*$/, "");
    if (!name) break;
    const size = parseInt(new TextDecoder().decode(head.subarray(124, 136)).replace(/\0.*$/, "").trim() || "0", 8);
    if (name.endsWith(".png")) py.FS.writeFile(dest + name.replace(/^.*\//, ""), tar.subarray(off + 512, off + 512 + size));
    off += 512 + Math.ceil(size / 512) * 512;
  }
}
let py = null, ffmpeg = null, sampleCode = "";

async function emojiList() {
  const r = await fetch("./pipeline/emoji/index.txt");
  return (await r.text()).split("\n").map(s => s.trim()).filter(Boolean);
}
function mkdirs(p) { try { py.FS.mkdirTree(p); } catch (e) {} }
async function put(url, dest) {
  const r = await fetch(url); if (!r.ok) throw new Error("Missing " + url);
  mkdirs(dest.substring(0, dest.lastIndexOf("/")));
  py.FS.writeFile(dest, new Uint8Array(await r.arrayBuffer()));
}

async function boot() {
  await new Promise((res, rej) => { const s = document.createElement("script"); s.src = PYODIDE + "pyodide.js"; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
  py = await loadPyodide({ indexURL: PYODIDE });
  await py.loadPackage(["pillow", "numpy"]);
  for (const f of PIPE_FILES) await put("./pipeline/" + f, "/pipeline/" + f);
  for (const [f, base] of Object.entries(FONT_FILES)) await put(base + f, "/pipeline/fonts/" + f);
  await unpackTarGz("./pipeline/dev_d.tar.gz", "/pipeline/dev_d/");
  mkdirs("/pipeline/emoji");
  await loadEmojiFor("");
py.runPython('import sys; sys.path.insert(0, "/pipeline")\nimport render_frames');
  sampleCode = await (await fetch("./sample_vault.py")).text();
  $("code").value = sampleCode;
  $("make").disabled = false;
  status("Ready. Edit the script and press Make Reel.");
}

const clean = (s, n) => (s || "").replace(/\t/g, " ").trim().slice(0, n);
function fitOut(text) {
  const out = [];
  for (const ln of (text || "").split("\n")) {
    const l = ln.replace(/\s+$/, "");
    if (!l.trim()) continue;
    out.push(l.length <= 31 ? l : l.slice(0, 30) + "\u2026");
    if (out.length === 5) break;
  }
  return out.length ? out : ["Done"];
}

async function loadFfmpeg() {
  if (ffmpeg) return ffmpeg;
  ffmpeg = new FFmpeg();
  const base = "https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.6/dist/esm";
  await ffmpeg.load({ classWorkerURL: new URL("./vendor/ffmpeg/worker.js", location.href).href, coreURL: await toBlobURL("./vendor/core/ffmpeg-core.js", "text/javascript"), wasmURL: await toBlobURL(base + "/ffmpeg-core.wasm", "application/wasm") });
  return ffmpeg;
}

async function makeReel() {
  $("make").disabled = true;
  try {
    let code = $("code").value.replace(/\r\n/g, "\n").replace(/\t/g, "    ").replace(/\s+$/, "") + "\n";
    if (!code.trim()) throw new Error("Paste a Python script or upload a .py file.");
    const total = code.split("\n").length;
    if (total > 400) throw new Error("Script has more than 400 lines. Please shorten it.");
    const nLines = code.split("\n").filter(l => l.trim()).length;
    const toolNo = clean($("tool_no").value, 4) || "1";
    let cmd = clean($("cmd").value, 31) || "$ python tool.py";
    if (!cmd.startsWith("$")) cmd = "$ " + cmd;
    const cfg = {
      script: "/tool.py", chip: "PYTHON TOOL #" + toolNo, level: $("level").value,
      out: fitOut($("output").value), cmd: cmd.slice(0, 31),
      a_hook: [[clean($("hook").value, 28) || "Tiny Python tool \ud83d\udc40", null]], a_cap: "Tool #" + toolNo + " \u00b7 demo run",
      a_bub: [[clean($("bubble").value, 34) || "Save this for later", null]],
      keyword: clean($("keyword").value, 30) || "Python tool", d_hook: [["Run it. Boom \ud83d\udc40", null]],
      d_cap: "Demo run, real output", d_bub: [["Works on your laptop", null]], teaser: "Next tool",
      next_tool: clean($("next").value, 30) || "More tiny tools", e_bub: [["Send to a friend \ud83d\ude05", null]],
    };
    await loadEmojiFor(code + " " + $("hook").value + " " + $("output").value + " " + $("bubble").value);
    py.FS.writeFile("/tool.py", code);
    try { py.FS.mkdir("/out"); } catch (e) {}
    for (const f of py.FS.readdir("/out")) if (f !== "." && f !== "..") py.FS.unlink("/out/" + f);
    const info = JSON.parse(py.runPython(`render_frames.prepare(${JSON.stringify(JSON.stringify(cfg))})`));
    const t0 = performance.now();
    for (let i = 0; i < info.frames; i++) {
      py.runPython(`render_frames.render_frame(${i}, "/out")`);
      if (i % 5 === 0) {
        $("prog").value = Math.round(80 * i / info.frames);
        status(`Drawing frames ${i + 1}/${info.frames} (${info.duration} s video)`);
        await new Promise(r => setTimeout(r, 0));
      }
    }
    py.runPython('render_frames.write_audio("/out/sfx.wav")');
    status("Encoding MP4..."); $("prog").value = 85;
    const ff = await loadFfmpeg();
    for (let i = 0; i < info.frames; i++) {
      const name = "f_" + String(i).padStart(5, "0") + ".png";
      await ff.writeFile(name, py.FS.readFile("/out/" + name));
      py.FS.unlink("/out/" + name);
    }
    await ff.writeFile("sfx.wav", py.FS.readFile("/out/sfx.wav"));
    await ff.exec(["-y", "-framerate", String(info.fps), "-i", "f_%05d.png", "-i", "sfx.wav", "-vf", "setsar=1",
      "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "veryfast", "-r", String(info.fps),
      "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", "-movflags", "+faststart", "out.mp4"]);
    const data = await ff.readFile("out.mp4");
    const url = URL.createObjectURL(new Blob([data.buffer], { type: "video/mp4" }));
    $("video").src = url; $("dl").href = url; $("dl").hidden = false;
    const ci = py.runPython("render_frames.cover_index()");
    // cover: redrawn from the encoded video is not needed; use frame 2.6 s which was deleted, so re-render it
    py.runPython(`render_frames.render_frame(${ci}, "/out")`);
    const png = py.FS.readFile("/out/f_" + String(ci).padStart(5, "0") + ".png");
    const bmp = await createImageBitmap(new Blob([png], { type: "image/png" }));
    const cv = document.createElement("canvas"); cv.width = bmp.width; cv.height = bmp.height;
    cv.getContext("2d").drawImage(bmp, 0, 0);
    const jpg = await new Promise(r => cv.toBlob(r, "image/jpeg", 0.93));
    const curl = URL.createObjectURL(jpg);
    $("cover").src = curl; $("cover").hidden = false; $("dlc").href = curl; $("dlc").hidden = false;
    for (let i = 0; i < info.frames; i++) { try { await ff.deleteFile("f_" + String(i).padStart(5, "0") + ".png"); } catch (e) {} }
    $("prog").value = 100;
    status(`Done in ${Math.round((performance.now() - t0) / 1000)} s \u00b7 ${info.duration} s \u00b7 1080x1920 \u00b7 ${nLines} code lines (${info.rows} display rows)`);
  } catch (e) {
    status("Error: " + (e && e.message ? e.message : e));
  }
  $("make").disabled = false;
}

$("make").onclick = makeReel;
$("sample").onclick = () => {
  $("code").value = sampleCode; $("tool_no").value = "15"; $("hook").value = "Passwords locked? \ud83d\udd10";
  $("output").value = "bank\ncollege\ngmail\n3 entries (passwords hidden)"; $("cmd").value = "$ python vault.py list";
  $("level").value = "Intermediate"; $("keyword").value = "Password vault \u00b7 Python"; $("bubble").value = "Encrypted with AES!"; $("next").value = "EMI planner";
};
$("file").onchange = async (e) => { const f = e.target.files[0]; if (f) $("code").value = await f.text(); };
boot().catch(e => status("Could not load the renderer: " + e.message));
