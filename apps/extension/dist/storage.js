const SETTINGS_KEY = "hermesSessionBridgeSettings";
export async function loadSettings() {
    const result = await chrome.storage.local.get(SETTINGS_KEY);
    return result[SETTINGS_KEY] ?? {};
}
export async function saveSettings(settings) {
    await chrome.storage.local.set({
        [SETTINGS_KEY]: settings
    });
}
export async function clearPairing(settings) {
    const next = {
        ...settings,
        extensionToken: undefined,
        pendingPairing: undefined
    };
    await saveSettings(next);
    return next;
}
export function getOrCreateInstallId(settings) {
    if (settings.extensionInstallId) {
        return settings;
    }
    return {
        ...settings,
        extensionInstallId: crypto.randomUUID()
    };
}
//# sourceMappingURL=storage.js.map