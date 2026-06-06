export interface PendingPairingState {
  bridgeApiUrl: string;
  pairingId: string;
  verificationCode: string;
  origin: string;
  expiresAt: string;
}

export interface ExtensionSettings {
  bridgeApiUrl?: string;
  extensionInstallId?: string;
  extensionToken?: string;
  pendingPairing?: PendingPairingState;
  ttlEnabled?: boolean;
  ttlMinutes?: number;
  includeSubdomains?: boolean;
}

const SETTINGS_KEY = "hermesSessionBridgeSettings";

export async function loadSettings(): Promise<ExtensionSettings> {
  const result = await chrome.storage.local.get(SETTINGS_KEY);
  return result[SETTINGS_KEY] ?? {};
}

export async function saveSettings(settings: ExtensionSettings): Promise<void> {
  await chrome.storage.local.set({
    [SETTINGS_KEY]: settings
  });
}

export async function clearPairing(settings: ExtensionSettings): Promise<ExtensionSettings> {
  const next = {
    ...settings,
    extensionToken: undefined,
    pendingPairing: undefined
  };

  await saveSettings(next);
  return next;
}

export function getOrCreateInstallId(settings: ExtensionSettings): ExtensionSettings {
  if (settings.extensionInstallId) {
    return settings;
  }

  return {
    ...settings,
    extensionInstallId: crypto.randomUUID()
  };
}
