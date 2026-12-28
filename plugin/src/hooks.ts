// lifecycle hooks
import { PDF2zhBasicFactory, PDF2zhUIFactory } from "./modules/pdf2zh";
import { PDF2zhHelperFactory } from "./modules/pdf2zhHelper";
import { getString, initLocale } from "./utils/locale";
import { registerPrefsScripts } from "./modules/preferenceScript";
import { PDF2zhMcpBridgeManager } from "./modules/pdf2zhMcpBridge";

async function onStartup() {
    await Promise.all([
        Zotero.initializationPromise,
        Zotero.unlockPromise,
        Zotero.uiReadyPromise,
    ]);
    if (!addon.data.alive) return;
    initLocale(); // 初始化多语言
    await PDF2zhBasicFactory.registerPrefs(); // 注册偏好设置
    if (!addon.data.alive) return;
    try {
        // Optional local MCP bridge; default-off unless mcpEnabled is explicitly true.
        await PDF2zhMcpBridgeManager.getInstance().startIfEnabled();
    } catch (error) {
        Zotero.logError(
            error instanceof Error ? error : new Error(String(error)),
        );
    }
    await Promise.all(
        Zotero.getMainWindows().map((win) => onMainWindowLoad(win)),
    );
}

async function onMainWindowLoad(win: Window): Promise<void> {
    if (!addon.data.alive || win.closed) return;
    // 注册右键菜单, 显示加载弹窗
    PDF2zhUIFactory.registerRightClickMenuItem(win);
}

async function onPrefsEvent(type: string, data: { [key: string]: any }) {
    if (!addon.data.alive) return;
    switch (type) {
        case "load":
            try {
                await registerPrefsScripts(data.window);
            } catch (error) {
                const win = data.window as Window;
                if (!addon.data.alive || win.closed) return;
                // Keep the settings visible even if a widget failed to initialize.
                const notice = win.document.getElementById(
                    "zotero-prefpane-pdf2zh-load-error",
                );
                if (notice) notice.removeAttribute("hidden");
                Zotero.logError(
                    error instanceof Error ? error : new Error(String(error)),
                );
            }
            break;
        default:
            return;
    }
}

async function onMainWindowUnload(win: Window): Promise<void> {
    // The toolkit is shared by all windows; only remove this window's menu.
    win.document.querySelector("#zotero-itemmenu-pdf2zh")?.remove();
    addon.data.dialog?.window?.close();
}

function onShutdown(): void {
    if (!addon.data.alive) return;
    addon.data.alive = false;
    // Zotero owns pane unregistration. Never remove a newer instance's pane.
    for (const cleanup of [
        // Stop the bridge and release its pref observer on plugin unload.
        () => void PDF2zhMcpBridgeManager.getInstance().shutdown(),
        () => ztoolkit.unregisterAll(),
        () => addon.data.dialog?.window?.close(),
    ]) {
        try {
            cleanup();
        } catch (error) {
            Zotero.logError(
                error instanceof Error ? error : new Error(String(error)),
            );
        }
    }
    const host = Zotero as unknown as Record<string, unknown>;
    const key = addon.data.config.addonInstance;
    if (host[key] === addon) delete host[key];
}

/**
 * This function is just an example of dispatcher for Notify events.
 * Any operations should be placed in a function to keep this funcion clear.
 */
async function onNotify(
    event: string,
    type: string,
    ids: Array<string | number>,
    extraData: { [key: string]: any },
) {
    return;
}

function onShortcuts(type: string) {
    switch (type) {
        default:
            break;
    }
}

function onDialogEvents(type: string) {
    switch (type) {
        case "translatePDF":
            PDF2zhHelperFactory.processWorker("translate");
            break;
        case "cropPDF":
            PDF2zhHelperFactory.processWorker("crop");
            break;
        case "crop-comparePDF":
            PDF2zhHelperFactory.processWorker("crop-compare");
            break;
        case "comparePDF":
            PDF2zhHelperFactory.processWorker("compare");
            break;
        default:
            break;
    }
}

export default {
    onStartup,
    onShutdown,
    onMainWindowLoad,
    onMainWindowUnload,
    onNotify,
    onPrefsEvent,
    onShortcuts,
    onDialogEvents,
};
