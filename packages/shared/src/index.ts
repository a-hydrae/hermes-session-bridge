export type SessionProfile = "session_cookie";

export type RiskLevel = "dangerous";

export type SessionStatus = "active" | "expired" | "revoked";

export type BrowserStatus = "closed" | "opening" | "open" | "failed";

export interface PublicSession {
  id: string;
  profile: SessionProfile;
  riskLevel: RiskLevel;
  origin: string;
  cookieDomains: string[];
  includeSubdomains: boolean;
  createdAt: string;
  expiresAt: string | null;
  revokedAt: string | null;
  status: SessionStatus;
  browserStatus: BrowserStatus;
}

export interface CookieSecret {
  name: string;
  value: string;
  domain: string;
  path: string;
  secure: boolean;
  httpOnly: boolean;
  sameSite?: "Strict" | "Lax" | "None" | "strict" | "lax" | "no_restriction" | "unspecified";
  expirationDate?: number;
}

export interface SessionExportSource {
  browser: "chrome" | "brave" | "edge" | "chromium" | "unknown";
  extensionInstallId: string;
  tabUrl: string;
  fingerprint?: BrowserFingerprint;
  storage?: BrowserStorageSnapshot;
}

export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

export interface BrowserStorageSnapshot {
  origin: string;
  localStorage: Record<string, string>;
  sessionStorage: Record<string, string>;
  indexedDB: IndexedDBSnapshot;
}

export interface IndexedDBSnapshot {
  databases: IndexedDBDatabaseSnapshot[];
  warnings: string[];
}

export interface IndexedDBDatabaseSnapshot {
  name: string;
  version?: number;
  objectStores: IndexedDBObjectStoreSnapshot[];
}

export interface IndexedDBObjectStoreSnapshot {
  name: string;
  records: IndexedDBRecordSnapshot[];
  truncated: boolean;
}

export interface IndexedDBRecordSnapshot {
  key: JsonValue;
  value: JsonValue;
}

export interface BrowserFingerprint {
  userAgent: string;
  language?: string;
  languages?: string[];
  platform?: string;
  hardwareConcurrency?: number;
  deviceMemory?: number;
  timezone?: string;
  viewport?: {
    width: number;
    height: number;
  };
  screen?: {
    width: number;
    height: number;
    availWidth: number;
    availHeight: number;
    colorDepth: number;
    pixelDepth: number;
  };
  devicePixelRatio?: number;
  colorScheme?: "dark" | "light" | "no-preference";
}

export interface CreateSessionRequest {
  profile: "session_cookie";
  origin: string;
  includeSubdomains: boolean;
  ttlMinutes?: number | null;
  cookies: CookieSecret[];
  source: SessionExportSource;
}

export interface CreateSessionResponse {
  session: PublicSession;
}

export interface PairingStartRequest {
  extensionInstallId: string;
  origin: string;
}

export interface PairingStartResponse {
  pairingId: string;
  verificationCode: string;
  status: "pending" | "approved" | "denied";
  extensionInstallId: string;
  origin: string;
  expiresAt: string;
}

export interface PairingCancelRequest {
  extensionInstallId: string;
}

export interface PairingCompleteRequest {
  pairingId: string;
  verificationCode: string;
  extensionInstallId: string;
}

export interface PairingCompleteResponse {
  extensionToken: string;
  extensionInstallId: string;
}
