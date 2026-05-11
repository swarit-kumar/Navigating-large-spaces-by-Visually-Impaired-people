// ─── Types ───────────────────────────────────────────────────────────────────

interface LocalizationResult {
    status?: string;
    location_text?: string;
    best_tag_id?: number | null;
    anchor_name?: string;
    visible_tags?: number;
    range_m?: number | null;
    z_forward_m?: number | null;
    x_lateral_m?: number | null;
    yaw_deg?: number | null;
    should_announce?: boolean;
    narration_text?: string;
}

interface LocalizationCallbacks {
    onStart: () => void;
    onResult: (data: LocalizationResult) => void;
    onError: (err: unknown) => void;
    onStop: () => void;
}

// ─── API Object ───────────────────────────────────────────────────────────────

interface LocalizationApi {
    localizationInterval: ReturnType<typeof setInterval> | null;
    isRunning: boolean;

    fetchLocation(): Promise<string>;
    sendFrameForLocalization(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: LocalizationCallbacks
    ): Promise<void>;
    startLocalizationLoop(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: LocalizationCallbacks
    ): void;
    stopLocalizationLoop(callbacks: Pick<LocalizationCallbacks, 'onStop'>): void;
}

// ─── Implementation ───────────────────────────────────────────────────────────

(window as any).localizationApi = {
    localizationInterval: null,
    isRunning: false,

    async fetchLocation(): Promise<string> {
        try {
            const res = await fetch('/location');
            const data: { location?: string } = await res.json();
            return data.location ?? 'No AprilTag detected yet.';
        } catch (err) {
            console.error('Location fetch error:', err);
            return 'No AprilTag detected yet.';
        }
    },

    async sendFrameForLocalization(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: LocalizationCallbacks
    ): Promise<void> {
        if (!video.videoWidth || !video.videoHeight || !this.isRunning) return;

        const targetWidth = 640;
        const scale = targetWidth / video.videoWidth;

        canvas.width = targetWidth;
        canvas.height = Math.round(video.videoHeight * scale);

        const ctx = canvas.getContext('2d')!;
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

        const blob = await new Promise<Blob | null>((resolve) =>
            canvas.toBlob(resolve, 'image/jpeg', 0.8)
        );
        const formData = new FormData();
        formData.append('frame', blob!, 'frame.jpg');

        try {
            const res = await fetch('/localize', { method: 'POST', body: formData });
            const data: LocalizationResult = await res.json();
            callbacks.onResult(data);
        } catch (err) {
            console.error('Localization request failed:', err);
            callbacks.onError(err);
        }
    },

    startLocalizationLoop(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: LocalizationCallbacks
    ): void {
        if (this.isRunning) return;
        this.isRunning = true;
        callbacks.onStart();

        this.localizationInterval = setInterval(() => {
            this.sendFrameForLocalization(video, canvas, callbacks);
        }, 700);
    },

    stopLocalizationLoop(callbacks: Pick<LocalizationCallbacks, 'onStop'>): void {
        this.isRunning = false;
        if (this.localizationInterval) clearInterval(this.localizationInterval);
        this.localizationInterval = null;
        callbacks.onStop();
    },
} satisfies LocalizationApi;
