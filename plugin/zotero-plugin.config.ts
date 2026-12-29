import { defineConfig } from "zotero-plugin-scaffold";
import pkg from "./package.json";
import { resolve } from "node:path";
import { mkdirSync } from "node:fs";

// Keep hot reload, development prefs and scaffold shutdown out of the daily profile.
const dev = process.env.npm_lifecycle_event === "dev";
const dist = dev ? ".scaffold/pdf2zh-build" : "build";
if (dev) {
    const home = resolve(process.env.PDF2ZH_DEV_HOME || ".scaffold/pdf2zh-dev");
    process.env.ZOTERO_PLUGIN_PROFILE_PATH = resolve(home, "profile");
    process.env.ZOTERO_PLUGIN_DATA_DIR = resolve(home, "data");
    mkdirSync(process.env.ZOTERO_PLUGIN_DATA_DIR, { recursive: true });
    // Scaffold already stops the child it launched. Its fallback kills all Zotero instances.
    process.env.ZOTERO_PLUGIN_KILL_COMMAND = "echo PDF2zh dev stopped";
}

export default defineConfig({
    source: ["src", "addon"],
    dist,
    ...(dev && {
        server: { devtools: false, startArgs: ["-no-remote", "-new-instance"] },
    }),
    name: pkg.config.addonName,
    id: pkg.config.addonID,
    namespace: pkg.config.addonRef,
    updateURL: `https://github.com/{{owner}}/{{repo}}/releases/download/release/${
        pkg.version.includes("-") ? "update-beta.json" : "update.json"
    }`,
    xpiDownloadLink:
        "https://github.com/{{owner}}/{{repo}}/releases/download/v{{version}}/{{xpiName}}.xpi",

    build: {
        assets: ["addon/**/*.*"],
        define: {
            ...pkg.config,
            author: pkg.author,
            description: pkg.description,
            homepage: pkg.homepage,
            buildVersion: pkg.version,
            buildTime: "{{buildTime}}",
        },
        esbuildOptions: [
            {
                entryPoints: ["src/index.ts"],
                define: {
                    __env__: `"${process.env.NODE_ENV}"`,
                },
                bundle: true,
                target: "firefox115",
                outfile: `${dist}/addon/content/scripts/${pkg.config.addonRef}.js`,
            },
        ],
    },

    // If you need to see a more detailed log, uncomment the following line:
    // logLevel: "trace",
});
