"use strict";
// ─── Types ───────────────────────────────────────────────────────────────────
// ─── Implementation ───────────────────────────────────────────────────────────
window.wifiApi = {
    wifiInterval: null,
    isRunning: false,
    async fetchStatus(callbacks) {
        try {
            const res = await fetch('/wifi/status');
            const data = await res.json();
            callbacks.onResult(data);
        }
        catch (err) {
            console.error('Wi-Fi status fetch failed:', err);
            callbacks.onError(err);
        }
    },
    startWifiLoop(callbacks) {
        if (this.isRunning)
            return;
        this.isRunning = true;
        callbacks.onStart();
        this.fetchStatus(callbacks);
        this.wifiInterval = setInterval(() => {
            this.fetchStatus(callbacks);
        }, 3000);
    },
    stopWifiLoop(callbacks) {
        this.isRunning = false;
        if (this.wifiInterval)
            clearInterval(this.wifiInterval);
        this.wifiInterval = null;
        callbacks.onStop();
    },
};
