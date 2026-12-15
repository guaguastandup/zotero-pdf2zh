// Exercise the same payloads as the Server regression suite, without starting Zotero.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { messages, locales } from "../plugin/tests/pluginMessages.mts";
import { presentableError, errorDialogSummary } from "../plugin/src/modules/errorCatalog.ts";

const html = fs.readFileSync("server/index.html", "utf8");
const code = html.slice(html.indexOf("const EN_DIAGNOSIS"), html.indexOf("function modelLabel"));
const web = lang => vm.runInNewContext(code + "\ndiagnosisFor", { currentLang: lang });
const zh = web("zh");
const en = web("en");
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
for (const locale of locales) {
    globalThis.Zotero = { locale };
    const bundle = messages(locale);
    const text = key => {
        assert.ok(bundle.has(key), key);
        return bundle.get(key);
    };
    for (const result of cases) {
        const dialog = errorDialogSummary(presentableError(result.message, result, text), text);
        assert.doesNotMatch(dialog, /no_watermark|\.dual\.pdf|Traceback/);
        if (result.serviceLabel) assert.ok(dialog.includes(result.serviceLabel));
        if (locale === "zh-CN") {
            const { userMessage, hint } = zh({ result });
            assert.equal(dialog, userMessage + "\n\n" + hint, result.errorCode);
            console.log(result.errorCode, dialog.replaceAll("\n", " "));
        }
        if (locale === "en-US") {
            const diagnosis = en({ result });
            assert.doesNotMatch(diagnosis.userMessage + diagnosis.hint, /[\u4e00-\u9fff]/);
        }
    }
}
console.log(cases.length, "failure cases,", locales.length, "locales");
