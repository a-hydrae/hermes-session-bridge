import { BridgeApi } from "./bridge-api.js";
import type { PublicSession } from "@hermes-session-bridge/shared";
import {
  buildSessionExport,
  type CurrentTabContext,
  getCurrentTabContext
} from "./session-export.js";
import {
  type ExtensionSettings,
  type PendingPairingState,
  getOrCreateInstallId,
  loadSettings,
  saveSettings
} from "./storage.js";

const apiUrlInput = requireElement<HTMLInputElement>("bridge-api-url");
const ttlEnabledInput = requireElement<HTMLInputElement>("ttl-enabled");
const ttlInput = requireElement<HTMLInputElement>("ttl-minutes");
const includeSubdomainsInput = requireElement<HTMLInputElement>("include-subdomains");
const statusOutput = requireElement<HTMLElement>("status");
const contextOutput = requireElement<HTMLElement>("current-context");
const sessionListOutput = requireElement<HTMLUListElement>("session-list");
const shareBadgeOutput = requireElement<HTMLElement>("share-badge");
const shareStateOutput = requireElement<HTMLElement>("share-state");
const sharingToggle = requireElement<HTMLInputElement>("session-sharing-toggle");
const refreshSessionsButton = requireElement<HTMLButtonElement>("refresh-sessions");

let currentTab: CurrentTabContext | null = null;
let isRendering = false;
let resumeInProgress = false;

void initialize();

async function initialize(): Promise<void> {
  const settings = getOrCreateInstallId(await loadSettings());
  await saveSettings(settings);

  apiUrlInput.value = settings.bridgeApiUrl ?? "http://127.0.0.1:8080";
  ttlEnabledInput.checked = settings.ttlEnabled ?? false;
  ttlInput.value = String(settings.ttlMinutes ?? 60);
  ttlInput.disabled = !ttlEnabledInput.checked;
  includeSubdomainsInput.checked = settings.includeSubdomains ?? false;
  renderSharingState([], settings);

  try {
    currentTab = await getCurrentTabContext();
    contextOutput.textContent = currentTab.origin;
  } catch (error) {
    contextOutput.textContent = error instanceof Error ? error.message : "Unknown tab error";
    sharingToggle.disabled = true;
  }

  sharingToggle.addEventListener("change", () => {
    if (!isRendering) {
      void runUiAction(toggleSessionSharing);
    }
  });
  apiUrlInput.addEventListener("input", () => {
    void persistFormSettings();
  });
  ttlInput.addEventListener("input", () => {
    void persistFormSettings();
  });
  ttlEnabledInput.addEventListener("change", () => {
    ttlInput.disabled = !ttlEnabledInput.checked;
    void persistFormSettings();
  });
  includeSubdomainsInput.addEventListener("change", () => {
    void persistFormSettings();
  });
  refreshSessionsButton.addEventListener("click", () => runUiAction(refreshSessions));

  await refreshSessions();
  void resumePendingPairingIfNeeded();
}

async function toggleSessionSharing(): Promise<void> {
  if (sharingToggle.checked) {
    await shareCurrentOrigin();
    return;
  }

  await revokeCurrentOriginSessions();
}

async function ensurePaired(): Promise<ExtensionSettings> {
  const settings = await persistFormSettings();

  if (settings.extensionToken) {
    return settings;
  }

  const tab = currentTab ?? (await getCurrentTabContext());
  const api = new BridgeApi(settings);
  await api.getPendingPairing(tab.origin);
  const challenge = await api.startPairing(tab.origin);
  await savePendingPairing(settings, challenge);
  setStatus(`Waiting for Hermes approval. Pairing code: ${challenge.verificationCode}`);
  const approved = await waitForApprovedPairing(api, settings, challenge.pairingId);
  const response = await api.completePairing(approved.pairingId, approved.verificationCode);
  const pairedSettings = {
    ...settings,
    pendingPairing: undefined,
    extensionToken: response.extensionToken,
    extensionInstallId: response.extensionInstallId
  };

  await saveSettings(pairedSettings);
  return pairedSettings;
}

async function resumePendingPairingIfNeeded(): Promise<void> {
  if (resumeInProgress || !currentTab) {
    return;
  }

  const settings = await persistFormSettings();

  if (
    settings.extensionToken ||
    !isCurrentPendingPairing(settings.pendingPairing, currentTab.origin, settings.bridgeApiUrl)
  ) {
    return;
  }

  resumeInProgress = true;

  try {
    setStatus(`Waiting for Hermes approval. Pairing code: ${settings.pendingPairing.verificationCode}`);
    const api = new BridgeApi(settings);
    const approved = await waitForApprovedPairing(api, settings, settings.pendingPairing.pairingId);
    const response = await api.completePairing(approved.pairingId, approved.verificationCode);
    const pairedSettings = {
      ...settings,
      pendingPairing: undefined,
      extensionToken: response.extensionToken,
      extensionInstallId: response.extensionInstallId
    };

    await saveSettings(pairedSettings);
    await shareCurrentOrigin();
  } catch (error) {
    if (isPairingTerminalError(error)) {
      await clearPendingPairing(settings);
      setStatus(error instanceof Error ? error.message : "Pairing request was not approved.");
      return;
    }

    setStatus(error instanceof Error ? error.message : "Unable to resume pending pairing.");
    await refreshSessions();
  } finally {
    resumeInProgress = false;
  }
}

async function waitForApprovedPairing(
  api: BridgeApi,
  settings: ExtensionSettings,
  pairingId: string
) {
  try {
    return await api.waitForPairingApproval(pairingId);
  } catch (error) {
    if (isPairingTerminalError(error)) {
      await clearPendingPairing(settings);
    }

    throw error;
  }
}

async function shareCurrentOrigin(): Promise<void> {
  let settings = await ensurePaired();

  if (!settings.extensionInstallId) {
    throw new Error("Missing extension install id.");
  }

  const tab = currentTab ?? (await getCurrentTabContext());
  const exportRequest = await buildSessionExport({
    tab,
    ttlMinutes: settings.ttlEnabled ? Math.max(settings.ttlMinutes ?? 60, 60) : null,
    includeSubdomains: includeSubdomainsInput.checked,
    extensionInstallId: settings.extensionInstallId
  });

  if (exportRequest.cookies.length === 0) {
    setStatus("No cookies found for current origin.");
    await refreshSessions();
    return;
  }

  let api = new BridgeApi(settings);
  let response: Awaited<ReturnType<BridgeApi["createSession"]>>;

  try {
    response = await api.createSession(exportRequest);
  } catch (error) {
    if (!isInvalidExtensionTokenError(error)) {
      throw error;
    }

    settings = await clearInvalidExtensionToken(settings);
    settings = await ensurePaired();
    api = new BridgeApi(settings);
    response = await api.createSession({
      ...exportRequest,
      source: {
        ...exportRequest.source,
        extensionInstallId: settings.extensionInstallId ?? exportRequest.source.extensionInstallId
      }
    });
  }

  setStatus(
    response.session.expiresAt
      ? `Shared session ${response.session.id}. Expires at ${response.session.expiresAt}.`
      : `Shared session ${response.session.id}.`
  );
  await refreshSessions();
}

async function revokeCurrentOriginSessions(): Promise<void> {
  const settings = await persistFormSettings();
  const tab = currentTab ?? (await getCurrentTabContext());

  if (isCurrentPendingPairing(settings.pendingPairing, tab.origin, settings.bridgeApiUrl)) {
    const api = new BridgeApi(settings);
    await api.cancelPairing(settings.pendingPairing.pairingId).catch(() => undefined);
    await saveSettings({
      ...settings,
      pendingPairing: undefined
    });
    setStatus(`Cancelled pending pairing for ${tab.origin}.`);
    renderSharingState([], {
      ...settings,
      pendingPairing: undefined
    });
    return;
  }

  if (!settings.extensionToken) {
    await refreshSessions();
    return;
  }

  const api = new BridgeApi(settings);
  let response: { sessions: PublicSession[] };

  try {
    response = await api.listExtensionSessions();
  } catch (error) {
    if (isInvalidExtensionTokenError(error)) {
      await clearInvalidExtensionToken(settings);
      setStatus("Extension token expired locally. Enable sharing again to pair.");
      await refreshSessions();
      return;
    }

    throw error;
  }
  const activeForOrigin = response.sessions.filter(
    (session) => session.status === "active" && session.origin === tab.origin
  );

  await Promise.all(activeForOrigin.map((session) => api.revokeExtensionSession(session.id)));
  setStatus(
    activeForOrigin.length === 0
      ? "No active session for current origin."
      : `Revoked ${activeForOrigin.length} session(s) for ${tab.origin}.`
  );
  renderSessions(response.sessions);
  await refreshSessions();
}

async function refreshSessions(): Promise<void> {
  const settings = await persistFormSettings();

  if (!settings.extensionToken) {
    renderSessions([]);
    renderSharingState([], settings);
    return;
  }

  try {
    const api = new BridgeApi(settings);
    const response = await api.listExtensionSessions();
    renderSessions(response.sessions);
    renderSharingState(response.sessions, settings);
  } catch (error) {
    if (isInvalidExtensionTokenError(error)) {
      const next = await clearInvalidExtensionToken(settings);
      renderSessions([]);
      renderSharingState([], next);
      setStatus("Extension token expired locally. Enable sharing again to pair.");
      return;
    }

    setStatus(error instanceof Error ? error.message : "Unable to refresh sessions.");
    renderSharingState([], settings);
  }
}

async function revokeSession(sessionId: string): Promise<void> {
  const settings = await persistFormSettings();
  const api = new BridgeApi(settings);
  try {
    await api.revokeExtensionSession(sessionId);
  } catch (error) {
    if (isInvalidExtensionTokenError(error)) {
      await clearInvalidExtensionToken(settings);
      setStatus("Extension token expired locally. Enable sharing again to pair.");
      await refreshSessions();
      return;
    }

    throw error;
  }
  setStatus(`Revoked ${sessionId}.`);
  await refreshSessions();
}

function renderSessions(sessions: PublicSession[]): void {
  sessionListOutput.replaceChildren();

  if (sessions.length === 0) {
    const empty = document.createElement("li");
    empty.textContent = "No sessions from this extension.";
    sessionListOutput.append(empty);
    return;
  }

  for (const session of sessions) {
    const item = document.createElement("li");
    const meta = document.createElement("div");
    const revokeButton = document.createElement("button");

    meta.className = "session-meta";
    meta.textContent = `${session.id} · ${session.status} · ${session.origin} · ${
      session.expiresAt ? `expires ${new Date(session.expiresAt).toLocaleTimeString()}` : "no TTL"
    }`;

    revokeButton.type = "button";
    revokeButton.textContent = "Revoke";
    revokeButton.disabled = session.status !== "active";
    revokeButton.addEventListener("click", () => runUiAction(() => revokeSession(session.id)));

    item.append(meta, revokeButton);
    sessionListOutput.append(item);
  }
}

function renderSharingState(sessions: PublicSession[], settings: ExtensionSettings): void {
  const activeForCurrentOrigin = currentTab
    ? sessions.find((session) => session.status === "active" && session.origin === currentTab?.origin)
    : undefined;
  const pendingForCurrentOrigin = currentTab
    ? isCurrentPendingPairing(settings.pendingPairing, currentTab.origin, settings.bridgeApiUrl)
    : false;

  isRendering = true;
  sharingToggle.checked = Boolean(activeForCurrentOrigin || pendingForCurrentOrigin);
  sharingToggle.disabled = !currentTab;
  isRendering = false;

  if (!currentTab) {
    setShareBadge("error", "Unavailable");
    shareStateOutput.textContent = "Unavailable on this tab";
    return;
  }

  if (activeForCurrentOrigin) {
    setShareBadge("on", "On");
    shareStateOutput.textContent = activeForCurrentOrigin.expiresAt
      ? `On · expires ${new Date(activeForCurrentOrigin.expiresAt).toLocaleTimeString()}`
      : "On · no TTL";
    return;
  }

  if (pendingForCurrentOrigin && settings.pendingPairing) {
    setShareBadge("pending", "Pending");
    shareStateOutput.textContent = `Pending approval · code ${settings.pendingPairing.verificationCode}`;
    return;
  }

  setShareBadge("off", "Off");
  shareStateOutput.textContent = settings.extensionToken
    ? "Off · paired and ready"
    : "Off · pairing will run automatically";
}

function setShareBadge(state: "off" | "on" | "pending" | "error", label: string): void {
  shareBadgeOutput.className = `badge ${state}`;
  shareBadgeOutput.textContent = label;
}

async function savePendingPairing(
  settings: ExtensionSettings,
  challenge: {
    pairingId: string;
    verificationCode: string;
    origin: string;
    expiresAt: string;
  }
): Promise<void> {
  const pendingPairing: PendingPairingState = {
    bridgeApiUrl: settings.bridgeApiUrl ?? "",
    pairingId: challenge.pairingId,
    verificationCode: challenge.verificationCode,
    origin: challenge.origin,
    expiresAt: challenge.expiresAt
  };

  await saveSettings({
    ...settings,
    pendingPairing
  });
  renderSharingState([], {
    ...settings,
    pendingPairing
  });
}

function isCurrentPendingPairing(
  pendingPairing: PendingPairingState | undefined,
  origin: string,
  bridgeApiUrl: string | undefined
): pendingPairing is PendingPairingState {
  return Boolean(
    pendingPairing &&
      pendingPairing.origin === origin &&
      pendingPairing.bridgeApiUrl === bridgeApiUrl &&
      new Date(pendingPairing.expiresAt).getTime() > Date.now()
  );
}

async function persistFormSettings() {
  const current = getOrCreateInstallId(await loadSettings());
  const settings = {
    ...current,
    bridgeApiUrl: apiUrlInput.value.trim(),
    ttlEnabled: ttlEnabledInput.checked,
    ttlMinutes: Math.max(Number(ttlInput.value || 60), 60),
    includeSubdomains: includeSubdomainsInput.checked
  };

  await saveSettings(settings);
  return settings;
}

function setStatus(message: string): void {
  statusOutput.textContent = message;
}

async function clearInvalidExtensionToken(settings: ExtensionSettings): Promise<ExtensionSettings> {
  const next = {
    ...settings,
    extensionToken: undefined,
    pendingPairing: undefined
  };

  await saveSettings(next);
  return next;
}

async function clearPendingPairing(settings: ExtensionSettings): Promise<ExtensionSettings> {
  const next = {
    ...settings,
    pendingPairing: undefined
  };

  await saveSettings(next);
  renderSharingState([], next);
  return next;
}

function isInvalidExtensionTokenError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);

  return message.includes("UNAUTHORIZED") && message.includes("Invalid extension token");
}

function isPairingTerminalError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);

  return (
    message.includes("Pairing request denied") ||
    message.includes("Pairing request expired") ||
    message.includes("Pairing approval timed out")
  );
}

async function runUiAction(action: () => Promise<void>): Promise<void> {
  try {
    setStatus("Working...");
    await action();
  } catch (error) {
    if (isPairingTerminalError(error)) {
      setStatus(error instanceof Error ? error.message : "Pairing request was not approved.");
      return;
    }

    setStatus(error instanceof Error ? error.message : "Unexpected extension error.");
    await refreshSessions();
  }
}

function requireElement<T extends HTMLElement>(id: string): T {
  const element = document.getElementById(id);

  if (!element) {
    throw new Error(`Missing element #${id}`);
  }

  return element as T;
}
