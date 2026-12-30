/* eslint-disable no-undef */
pref("__prefsPrefix__.new_serverip", "http://localhost:8890");

pref("__prefsPrefix__.sourceLang", "en");
pref("__prefsPrefix__.targetLang", "zh-CN");
pref("__prefsPrefix__.sourceLangSelect", "en");
pref("__prefsPrefix__.targetLangSelect", "zh-CN");

pref("__prefsPrefix__.engine", "pdf2zh_next");
pref("__prefsPrefix__.engineSelect", "pdf2zh_next");

pref("__prefsPrefix__.service", "bing");
pref("__prefsPrefix__.serviceSelect", "bing");
pref("__prefsPrefix__.next_service", "siliconflowfree");
pref("__prefsPrefix__.next_serviceSelect", "siliconflowfree");

pref("__prefsPrefix__.skipLastPages", 0);
pref("__prefsPrefix__.threadNum", 4);
pref("__prefsPrefix__.poolEnableLocal", false);
pref("__prefsPrefix__.hymtQps", 10);
pref("__prefsPrefix__.hymtPoolSize", 0);
pref("__prefsPrefix__.poolEnableFlash", false);
pref("__prefsPrefix__.qps", 10);
pref("__prefsPrefix__.poolSize", 0);
pref("__prefsPrefix__.rename", true);
pref("__prefsPrefix__.renameStyle", "shortTitleOrPrefix");
pref("__prefsPrefix__.renamePrefixLength", 20);
pref("__prefsPrefix__.renameTemplate", "{titlePrefix}-{year}-{service}-{type}");
pref("__prefsPrefix__.showProgress", true);

// pdf1x
pref("__prefsPrefix__.skipSubsetFonts", false);
pref("__prefsPrefix__.babeldoc", false);
pref("__prefsPrefix__.fontFile", "");

// pdf2x
pref("__prefsPrefix__.fontFamily", "auto");
pref("__prefsPrefix__.dualMode", "LR");
// Match BabelDOC's default: original page/content first. In LR mode this means original on the left.
pref("__prefsPrefix__.transFirst", false);
pref("__prefsPrefix__.ocr", false);
pref("__prefsPrefix__.autoOcr", true);
pref("__prefsPrefix__.noWatermark", true);
pref("__prefsPrefix__.saveGlossary", false);
pref("__prefsPrefix__.glossaryFile", "");
// 选择文件那一刻就把内容存进设置; 翻译时不再读磁盘, 原文件移动/删除均不影响。
pref("__prefsPrefix__.glossaryCsv", "");
// Opt in to extra model requests. Imported CSV glossaries work independently.
pref("__prefsPrefix__.disableGlossary", true);
pref("__prefsPrefix__.noDual", false);
pref("__prefsPrefix__.noMono", false);
pref("__prefsPrefix__.skipClean", false);
pref("__prefsPrefix__.disableRichTextTranslate", false);
pref("__prefsPrefix__.enhanceCompatibility", false);
pref("__prefsPrefix__.translateTableText", false);
// Keep new features opt-in for existing installations.
pref("__prefsPrefix__.prettierTables", false);
pref("__prefsPrefix__.preferOmniPaper", false);
pref("__prefsPrefix__.skipReferences", false);
pref("__prefsPrefix__.ignoreCache", false);
pref("__prefsPrefix__.onlyIncludeTranslatedPage", false);

// Wenyi plugin defaults; keep the CLI's own preset unchanged.
pref("__prefsPrefix__.wenyi.prompt_genre", "academic");
pref("__prefsPrefix__.wenyi.book_understanding", "false");
pref("__prefsPrefix__.wenyi.translation_mode", "standard");
pref("__prefsPrefix__.wenyi.polish", "false");
pref("__prefsPrefix__.wenyi.review", "false");
pref("__prefsPrefix__.wenyi.annotation_alignment", "false");
pref("__prefsPrefix__.wenyi.mono", "true");
pref("__prefsPrefix__.wenyi.bilingual", "false");
pref("__prefsPrefix__.wenyi.bilingual_order", "target_first");

// generate
pref("__prefsPrefix__.mono", true);
pref("__prefsPrefix__.dual", true);
pref("__prefsPrefix__.mono-cut", false);
pref("__prefsPrefix__.dual-cut", false);
pref("__prefsPrefix__.crop-compare", false);
pref("__prefsPrefix__.compare", false);

// generate open
pref("__prefsPrefix__.mono-open", false);
pref("__prefsPrefix__.dual-open", false);
pref("__prefsPrefix__.mono-cut-open", false);
pref("__prefsPrefix__.dual-cut-open", false);
pref("__prefsPrefix__.crop-compare-open", false);
pref("__prefsPrefix__.compare-open", false);

pref("__prefsPrefix__.omniService", "");
pref("__prefsPrefix__.omniFont", "serif");
pref("__prefsPrefix__.omniBilingual", false);
pref("__prefsPrefix__.quickConfigShortcut", "Alt+P");

// llmapi
pref("__prefsPrefix__.dialog-service", "openaliked");
pref("__prefsPrefix__.dialog-serviceSelect", "openaliked");

pref("__prefsPrefix__.mathCompatibility", false);
pref("__prefsPrefix__.bilingual-open", false);
pref("__prefsPrefix__.omniTimeout", 600);
pref("__prefsPrefix__.omniRetries", 2);
pref("__prefsPrefix__.omniRpm", 0);
pref("__prefsPrefix__.omniTpm", 0);
pref("__prefsPrefix__.omniStream", false);
