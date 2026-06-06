import type {
  BrowserFingerprint,
  BrowserStorageSnapshot,
  CookieSecret,
  CreateSessionRequest
} from "@hermes-session-bridge/shared";

export interface CurrentTabContext {
  tabId: number;
  url: string;
  origin: string;
}

export async function getCurrentTabContext(): Promise<CurrentTabContext> {
  const [tab] = await chrome.tabs.query({
    active: true,
    currentWindow: true
  });

  if (!tab?.id || !tab.url) {
    throw new Error("No active tab URL available.");
  }

  const url = new URL(tab.url);

  if (!["http:", "https:"].includes(url.protocol)) {
    throw new Error("Only http and https tabs can be shared.");
  }

  return {
    tabId: tab.id,
    url: tab.url,
    origin: url.origin
  };
}

export async function buildSessionExport(input: {
  tab: CurrentTabContext;
  ttlMinutes: number | null;
  includeSubdomains: boolean;
  extensionInstallId: string;
}): Promise<CreateSessionRequest> {
  const cookies = await chrome.cookies.getAll({
    url: input.tab.origin
  });
  const fingerprint = await collectBrowserFingerprint(input.tab.tabId);
  const storage = await collectBrowserStorage(input.tab.tabId, input.tab.origin);

  return {
    profile: "session_cookie",
    origin: input.tab.origin,
    includeSubdomains: input.includeSubdomains,
    ttlMinutes: input.ttlMinutes,
    cookies: cookies.map(toCookieSecret),
    source: {
      browser: detectBrowser(),
      extensionInstallId: input.extensionInstallId,
      tabUrl: input.tab.url,
      fingerprint,
      storage
    }
  };
}

function toCookieSecret(cookie: chrome.cookies.Cookie): CookieSecret {
  return {
    name: cookie.name,
    value: cookie.value,
    domain: cookie.domain,
    path: cookie.path,
    secure: cookie.secure,
    httpOnly: cookie.httpOnly,
    sameSite: cookie.sameSite,
    expirationDate: cookie.expirationDate
  };
}

function detectBrowser(): "chrome" | "brave" | "edge" | "chromium" | "unknown" {
  const userAgent = navigator.userAgent.toLowerCase();

  if (userAgent.includes("edg/")) {
    return "edge";
  }

  if (userAgent.includes("chrome/")) {
    return "chrome";
  }

  if (userAgent.includes("chromium/")) {
    return "chromium";
  }

  return "unknown";
}

async function collectBrowserFingerprint(tabId: number): Promise<BrowserFingerprint | undefined> {
  const [result] = await chrome.scripting.executeScript({
    target: {
      tabId
    },
    func: () => {
      const nav = window.navigator;
      const media = window.matchMedia?.("(prefers-color-scheme: dark)");

      return {
        userAgent: nav.userAgent,
        language: nav.language,
        languages: Array.from(nav.languages ?? []),
        platform: nav.platform,
        hardwareConcurrency: nav.hardwareConcurrency,
        deviceMemory: (nav as Navigator & { deviceMemory?: number }).deviceMemory,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        viewport: {
          width: window.innerWidth,
          height: window.innerHeight
        },
        screen: {
          width: window.screen.width,
          height: window.screen.height,
          availWidth: window.screen.availWidth,
          availHeight: window.screen.availHeight,
          colorDepth: window.screen.colorDepth,
          pixelDepth: window.screen.pixelDepth
        },
        devicePixelRatio: window.devicePixelRatio,
        colorScheme: media?.matches ? ("dark" as const) : ("light" as const)
      };
    }
  });

  return result?.result;
}

async function collectBrowserStorage(
  tabId: number,
  origin: string
): Promise<BrowserStorageSnapshot | undefined> {
  const [result] = await chrome.scripting.executeScript({
    target: {
      tabId
    },
    func: async (snapshotOrigin) => {
      const maxRecordsPerStore = 500;
      const warnings: string[] = [];

      const localStorageEntries = storageToRecord(window.localStorage);
      const sessionStorageEntries = storageToRecord(window.sessionStorage);

      const databases: Array<{
        name: string;
        version?: number;
        objectStores: Array<{
          name: string;
          records: Array<{ key: unknown; value: unknown }>;
          truncated: boolean;
        }>;
      }> = [];

      if (!("indexedDB" in window) || !indexedDB.databases) {
        warnings.push("indexedDB.databases() is not available.");
      } else {
        const databaseInfos = await indexedDB.databases();

        for (const databaseInfo of databaseInfos) {
          if (!databaseInfo.name) {
            continue;
          }

          try {
            const database = await openDatabase(databaseInfo.name);
            const objectStores = [];

            for (const storeName of Array.from(database.objectStoreNames)) {
              const records: Array<{ key: unknown; value: unknown }> = [];
              let truncated = false;

              try {
                const transaction = database.transaction(storeName, "readonly");
                const store = transaction.objectStore(storeName);
                const cursorRequest = store.openCursor();

                await new Promise<void>((resolve, reject) => {
                  cursorRequest.onerror = () => reject(cursorRequest.error);
                  cursorRequest.onsuccess = () => {
                    const cursor = cursorRequest.result;

                    if (!cursor) {
                      resolve();
                      return;
                    }

                    const key = toJsonValue(cursor.key);
                    const value = toJsonValue(cursor.value);

                    if (key !== undefined && value !== undefined) {
                      records.push({ key, value });
                    }

                    if (records.length >= maxRecordsPerStore) {
                      truncated = true;
                      resolve();
                      return;
                    }

                    cursor.continue();
                  };
                });
              } catch (error) {
                warnings.push(
                  `Unable to read IndexedDB store ${databaseInfo.name}/${storeName}: ${
                    error instanceof Error ? error.message : String(error)
                  }`
                );
              }

              objectStores.push({
                name: storeName,
                records,
                truncated
              });
            }

            databases.push({
              name: database.name,
              version: database.version,
              objectStores
            });
            database.close();
          } catch (error) {
            warnings.push(
              `Unable to open IndexedDB database ${databaseInfo.name}: ${
                error instanceof Error ? error.message : String(error)
              }`
            );
          }
        }
      }

      return {
        origin: snapshotOrigin,
        localStorage: localStorageEntries,
        sessionStorage: sessionStorageEntries,
        indexedDB: {
          databases,
          warnings
        }
      };

      function openDatabase(name: string): Promise<IDBDatabase> {
        return new Promise((resolve, reject) => {
          const request = indexedDB.open(name);

          request.onerror = () => reject(request.error);
          request.onsuccess = () => resolve(request.result);
          request.onupgradeneeded = () => {
            request.transaction?.abort();
            reject(new Error("Unexpected IndexedDB upgrade request."));
          };
        });
      }

      function storageToRecord(storage: Storage): Record<string, string> {
        const entries: Record<string, string> = {};

        for (let index = 0; index < storage.length; index += 1) {
          const key = storage.key(index);

          if (key) {
            entries[key] = storage.getItem(key) ?? "";
          }
        }

        return entries;
      }

      function toJsonValue(value: unknown): unknown {
        if (value === undefined) {
          return undefined;
        }

        try {
          return JSON.parse(JSON.stringify(value)) as unknown;
        } catch {
          return undefined;
        }
      }
    },
    args: [origin]
  });

  return result?.result as BrowserStorageSnapshot | undefined;
}
