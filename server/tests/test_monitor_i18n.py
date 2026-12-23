"""Exercise the shipped monitor script with server error codes and a minimal browser shell."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from utils.error_catalog import ERROR_RULES


class MonitorLocaleTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the Web Monitor")
    def test_labels_progress_and_diagnosis_survive_a_language_change(self):
        index = Path(__file__).resolve().parents[1] / "index.html"
        check = r"""
const assert = require("node:assert/strict");
const html = require("node:fs").readFileSync(process.argv[1], "utf8");
const elements = {};
let tick;
const context = require("node:vm").createContext({
  navigator: { language: "fr-FR" },
  localStorage: { getItem() { return null; } },
  setInterval(fn) { tick = fn; }, setTimeout() {}, Audio: class { play() { return Promise.resolve(); } },
  window: { addEventListener() {} },
  document: { getElementById(id) { return elements[id] ??= { style: {}, addEventListener() {} }; } },
});
const run = code => require("node:vm").runInContext(code, context);
run(html.split("<script>").find(script => script.includes("function taskMessage(")).split("</script>")[0]);
assert.equal(run("currentLang"), "en");
context.hybrid = {finished:true,status:"success",hybridStats:{bilibili:3,bing:2,repaired:1,unresolved:2}};
assert.match(run("taskMessage(hybrid)"), /1 recovered.*2 unsuccessful/);
assert.deepEqual([...run("Object.keys(I18N.zh)")].sort(), [...run("Object.keys(I18N.en)")].sort());
for (const [, key] of html.matchAll(/data-i18n(?:-title)?="([\w]+)"/g)) {
  assert.ok(run("I18N.en." + key), key);
}
assert.deepEqual([...run("Object.keys(EN_DIAGNOSIS)")].sort(), JSON.parse(process.argv[2]).sort());
context.task = {active: true, taskId: "id", status:"running", modelName:"siliconflowfree (免费服务)",
  message: "正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。"};
context.task.effects = {references:{status:"applied",count:6},tables:{status:"none"},math:{status:"ocr"}};
run("updateTasks([task])");
assert.match(elements.tasksContainer.innerHTML, /Kept 6 fragments/);
assert.match(elements.tasksContainer.innerHTML, /No matching content/);
assert.match(elements.tasksContainer.innerHTML, /Skipped for OCR/);
run("displayHistory([task])");
assert.match(elements.historyList.innerHTML, /Kept 6 fragments/);
assert.match(elements.tasksContainer.innerHTML, /Keep the Server window open/);
assert.doesNotMatch(elements.tasksContainer.innerHTML, /[\u3400-\u9fff]/);
context.failed = {fileName: "User's paper.pdf", status: "failed", error: "KeyError: 'OPENAI_API_KEY'",
  result: {errorCode:"API_KEY_MISSING", userMessage:"缺少密钥", hint:"请配置密钥"}};
run("displayHistory([failed])");
assert.match(elements.historyList.innerHTML, /LLM API Configuration/);
assert.doesNotMatch(elements.historyList.innerHTML, /缺少密钥/);
assert.doesNotMatch(html, /buildErrorSummary|copyErrorSummary/);
const output = "unexpected opening line\n" + "    repeated\n".repeat(210) + "end";
context.fetch = async url => {
    assert.match(url, /\/api\/task\/sample\/log\?full=1/);
    return { ok: true, json: async () => ({ taskId:"sample", logText:output, reportText:"summary" }) };
};
let copied;
context.navigator.clipboard = {writeText: async text => { copied = text; }};
run("copyTaskReport({}, 'sample')").then(() => assert.equal(copied, output));
run("currentLang = 'zh'; updateTasks([task]); displayHistory([failed])");
assert.match(run("taskMessage(hybrid)"), /其中补译成功 1 次.*未取得有效译文 2 次/);
assert.match(elements.tasksContainer.innerHTML, /正在下载首次翻译/);
assert.match(elements.tasksContainer.innerHTML, /保留 6 个片段/);
assert.match(elements.historyList.innerHTML, /缺少密钥/);
(async () => {
  const pending = [];
  context.fetch = () => new Promise(resolve => pending.push(logText =>
    resolve({json: async () => ({status:"success", logText})})));
  run("expandedLogTasks.add('id')");
  tick();
  tick();
  assert.equal(pending.length, 1);
  run("updateTasks([{...task, active:false, status:'failed'}])");
  assert.equal(pending.length, 2);
  pending[1](output);
  await new Promise(setImmediate);
  pending[0]("stale");
  await new Promise(setImmediate);
  tick();
  assert.equal(pending.length, 2);
  assert.equal(elements["log-drawer-id"].textContent, output);
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
        result = subprocess.run(
            ["node", "-e", check, str(index), json.dumps([rule["code"] for rule in ERROR_RULES])],
            capture_output=True, encoding="utf-8", errors="replace", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
