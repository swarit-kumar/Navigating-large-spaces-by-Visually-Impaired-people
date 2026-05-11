// ─── Types ───────────────────────────────────────────────────────────────────

interface WifiStatus {
    scanner_state?: string;
    predicted_location?: string;
    predicted_coordinate?: string;
    matched_features?: number;
    total_model_features?: number;
    visible_networks?: number;
    last_updated?: string;
    signals?: Record<string, number>;
    last_error?: string;
}

interface WifiCallbacks {
    onStart: () => void;
    onResult: (data: WifiStatus) => void;
    onError: (err: unknown) => void;
    onStop: () => void;
}

// ─── API Object ───────────────────────────────────────────────────────────────

interface WifiApi {
    wifiInterval: ReturnType<typeof setInterval> | null;
    isRunning: boolean;

    fetchStatus(callbacks: Pick<WifiCallbacks, 'onResult' | 'onError'>): Promise<void>;
    startWifiLoop(callbacks: WifiCallbacks): void;
    stopWifiLoop(callbacks: Pick<WifiCallbacks, 'onStop'>): void;
}

// ─── Implementation ───────────────────────────────────────────────────────────

(window as any).wifiApi = {
    wifiInterval: null,
    isRunning: false,

    async fetchStatus(callbacks: Pick<WifiCallbacks, 'onResult' | 'onError'>): Promise<void> {
        try {
            const res = await fetch('/wifi/status');
            const data: WifiStatus = await res.json();
            callbacks.onResult(data);
        } catch (err) {
            console.error('Wi-Fi status fetch failed:', err);
            callbacks.onError(err);
        }
    },

    startWifiLoop(callbacks: WifiCallbacks): void {
        if (this.isRunning) return;
        this.isRunning = true;
        callbacks.onStart();

        this.fetchStatus(callbacks);
        this.wifiInterval = setInterval(() => {
            this.fetchStatus(callbacks);
        }, 3000);
    },

    stopWifiLoop(callbacks: Pick<WifiCallbacks, 'onStop'>): void {
        this.isRunning = false;
        if (this.wifiInterval) clearInterval(this.wifiInterval);
        this.wifiInterval = null;
        callbacks.onStop();
    },
} satisfies WifiApi;
