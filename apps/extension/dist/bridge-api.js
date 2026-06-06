export class BridgeApi {
    settings;
    constructor(settings) {
        this.settings = settings;
        if (!settings.bridgeApiUrl) {
            throw new Error("Bridge API URL is not configured.");
        }
    }
    startPairing(origin) {
        return this.request("/v1/pairing/start", {
            method: "POST",
            body: {
                extensionInstallId: this.settings.extensionInstallId,
                origin
            }
        });
    }
    async getPendingPairing(origin) {
        if (!this.settings.extensionInstallId) {
            return null;
        }
        const url = new URL("/v1/pairing/pending", this.settings.bridgeApiUrl);
        url.searchParams.set("extensionInstallId", this.settings.extensionInstallId);
        url.searchParams.set("origin", origin);
        const response = await fetch(url);
        const text = await response.text();
        const payload = text ? JSON.parse(text) : { pairing: null };
        if (!response.ok) {
            throw new Error(JSON.stringify(payload));
        }
        return payload.pairing;
    }
    cancelPairing(pairingId) {
        return this.request(`/v1/pairing/${pairingId}/cancel`, {
            method: "POST",
            body: {
                extensionInstallId: this.settings.extensionInstallId
            }
        });
    }
    waitForPairingApproval(pairingId) {
        return new Promise((resolve, reject) => {
            const url = new URL(`/v1/pairing/${encodeURIComponent(pairingId)}/events`, this.settings.bridgeApiUrl);
            const events = new EventSource(url);
            const timeout = window.setTimeout(() => {
                events.close();
                reject(new Error("Pairing approval timed out."));
            }, 5 * 60_000);
            events.addEventListener("pairing", (event) => {
                const payload = JSON.parse(event.data);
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
    completePairing(pairingId, verificationCode) {
        return this.request("/v1/pairing/complete", {
            method: "POST",
            body: {
                pairingId,
                verificationCode,
                extensionInstallId: this.settings.extensionInstallId
            }
        });
    }
    createSession(body) {
        return this.request("/v1/sessions", {
            method: "POST",
            body
        });
    }
    listExtensionSessions() {
        return this.request("/v1/extension/sessions", {
            method: "GET"
        });
    }
    revokeExtensionSession(sessionId) {
        return this.request(`/v1/extension/sessions/${sessionId}`, {
            method: "DELETE"
        });
    }
    async request(path, options) {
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
        return payload;
    }
}
//# sourceMappingURL=bridge-api.js.map