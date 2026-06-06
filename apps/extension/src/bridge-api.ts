import type {
  CreateSessionRequest,
  CreateSessionResponse,
  PairingCompleteResponse,
  PairingStartResponse,
  PublicSession
} from "@hermes-session-bridge/shared";
import type { ExtensionSettings } from "./storage.js";

export class BridgeApi {
  constructor(private readonly settings: ExtensionSettings) {
    if (!settings.bridgeApiUrl) {
      throw new Error("Bridge API URL is not configured.");
    }
  }

  startPairing(origin: string): Promise<PairingStartResponse> {
    return this.request("/v1/pairing/start", {
      method: "POST",
      body: {
        extensionInstallId: this.settings.extensionInstallId,
        origin
      }
    });
  }

  async getPendingPairing(origin: string): Promise<PairingStartResponse | null> {
    if (!this.settings.extensionInstallId) {
      return null;
    }

    const url = new URL("/v1/pairing/pending", this.settings.bridgeApiUrl);
    url.searchParams.set("extensionInstallId", this.settings.extensionInstallId);
    url.searchParams.set("origin", origin);

    const response = await fetch(url);
    const text = await response.text();
    const payload = text ? (JSON.parse(text) as { pairing: PairingStartResponse | null }) : { pairing: null };

    if (!response.ok) {
      throw new Error(JSON.stringify(payload));
    }

    return payload.pairing;
  }

  cancelPairing(pairingId: string): Promise<unknown> {
    return this.request(`/v1/pairing/${pairingId}/cancel`, {
      method: "POST",
      body: {
        extensionInstallId: this.settings.extensionInstallId
      }
    });
  }

  waitForPairingApproval(pairingId: string): Promise<PairingStartResponse> {
    return new Promise((resolve, reject) => {
      const url = new URL(`/v1/pairing/${encodeURIComponent(pairingId)}/events`, this.settings.bridgeApiUrl);
      const events = new EventSource(url);
      const timeout = window.setTimeout(() => {
        events.close();
        reject(new Error("Pairing approval timed out."));
      }, 5 * 60_000);

      events.addEventListener("pairing", (event) => {
        const payload = JSON.parse((event as MessageEvent).data) as PairingStartResponse;

        if (payload.expiresAt && new Date(payload.expiresAt).getTime() <= Date.now()) {
          window.clearTimeout(timeout);
          events.close();
          reject(new Error("Pairing request expired."));
        }

        if (payload.status === "approved") {
          window.clearTimeout(timeout);
          events.close();
          resolve(payload);
        }

        if (payload.status === "denied") {
          window.clearTimeout(timeout);
          events.close();
          reject(new Error("Pairing request denied."));
        }
      });

      events.onerror = () => {
        window.clearTimeout(timeout);
        events.close();
        reject(new Error("Pairing approval stream failed."));
      };
    });
  }

  completePairing(pairingId: string, verificationCode: string): Promise<PairingCompleteResponse> {
    return this.request("/v1/pairing/complete", {
      method: "POST",
      body: {
        pairingId,
        verificationCode,
        extensionInstallId: this.settings.extensionInstallId
      }
    });
  }

  createSession(body: CreateSessionRequest): Promise<CreateSessionResponse> {
    return this.request("/v1/sessions", {
      method: "POST",
      body
    });
  }

  listExtensionSessions(): Promise<{ sessions: PublicSession[] }> {
    return this.request("/v1/extension/sessions", {
      method: "GET"
    });
  }

  revokeExtensionSession(sessionId: string): Promise<unknown> {
    return this.request(`/v1/extension/sessions/${sessionId}`, {
      method: "DELETE"
    });
  }

  private async request<T>(path: string, options: { method: string; body?: unknown }): Promise<T> {
    const response = await fetch(new URL(path, this.settings.bridgeApiUrl), {
      method: options.method,
      headers: {
        ...(options.body === undefined ? {} : { "content-type": "application/json" }),
        ...(this.settings.extensionToken
          ? { authorization: `Bearer ${this.settings.extensionToken}` }
          : {})
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body)
    });

    const text = await response.text();
    const payload = text ? JSON.parse(text) : {};

    if (!response.ok) {
      throw new Error(JSON.stringify(payload));
    }

    return payload as T;
  }
}
