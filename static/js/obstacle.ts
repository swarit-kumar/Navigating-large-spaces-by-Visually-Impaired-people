// ─── Types ───────────────────────────────────────────────────────────────────

interface DetectedObject {
    type: string;
    direction: string;
    risk: string;
    confidence: number | string;
}

interface DetectionResult {
    status_text?: string;
    inference_ms?: number;
    person_count?: number;
    crowd_level?: string;
    all_objects?: DetectedObject[];
    should_speak?: boolean;
    speech_text?: string;
}

interface DetectionCallbacks {
    onStart: () => void;
    onDetecting: () => void;
    onResult: (data: DetectionResult) => void;
    onError: (err: unknown) => void;
    onStop: () => void;
}

interface DetectionControls {
    startBtn: HTMLButtonElement;
    stopBtn: HTMLButtonElement;
}

// ─── API Object ───────────────────────────────────────────────────────────────

interface ObstacleApi {
    stream: MediaStream | null;
    detectionInterval: ReturnType<typeof setInterval> | null;
    isDetecting: boolean;
    selectedDeviceId: string | null;

    listCameras(cameraSelect: HTMLSelectElement): Promise<void>;
    startCamera(video: HTMLVideoElement, cameraSelect: HTMLSelectElement): Promise<void>;
    renderObjects(objectsList: HTMLElement, objects: DetectedObject[]): void;
    sendFrameForDetection(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: DetectionCallbacks
    ): Promise<void>;
    startDetectionLoop(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: DetectionCallbacks,
        controls: DetectionControls
    ): void;
    stopDetectionLoop(callbacks: Pick<DetectionCallbacks, 'onStop'>, controls: DetectionControls): void;
}

// ─── Implementation ───────────────────────────────────────────────────────────

(window as any).obstacleApi = {
    stream: null,
    detectionInterval: null,
    isDetecting: false,
    selectedDeviceId: null,

    async listCameras(cameraSelect: HTMLSelectElement): Promise<void> {
        try {
            const devices: MediaDeviceInfo[] = await navigator.mediaDevices.enumerateDevices();
            const videoInputs = devices.filter((d) => d.kind === 'videoinput');
            cameraSelect.innerHTML = '';

            videoInputs.forEach((device, index) => {
                const option = document.createElement('option');
                option.value = device.deviceId;
                option.textContent = device.label || `Camera ${index + 1}`;
                cameraSelect.appendChild(option);
            });

            if (videoInputs.length > 0) {
                if (
                    this.selectedDeviceId &&
                    videoInputs.some((d) => d.deviceId === this.selectedDeviceId)
                ) {
                    cameraSelect.value = this.selectedDeviceId;
                } else {
                    this.selectedDeviceId = videoInputs[0].deviceId;
                    cameraSelect.value = this.selectedDeviceId;
                }
            }
        } catch (err) {
            console.error('Camera listing failed:', err);
        }
    },

    async startCamera(video: HTMLVideoElement, cameraSelect: HTMLSelectElement): Promise<void> {
        if (this.stream) {
            this.stream.getTracks().forEach((track: MediaStreamTrack) => track.stop());
        }

        this.selectedDeviceId = cameraSelect.value || this.selectedDeviceId;
        this.stream = await navigator.mediaDevices.getUserMedia({
            video: this.selectedDeviceId ? { deviceId: { exact: this.selectedDeviceId } } : true,
            audio: false,
        });
        video.srcObject = this.stream;
        await video.play();
    },

    renderObjects(objectsList: HTMLElement, objects: DetectedObject[]): void {
        objectsList.innerHTML = '';
        if (!objects || objects.length === 0) {
            objectsList.innerHTML = '<li>No obstacle detected.</li>';
            return;
        }

        objects.slice(0, 5).forEach((obj) => {
            const item = document.createElement('li');
            item.textContent = `${obj.type} | ${obj.direction} | ${obj.risk} | conf ${obj.confidence}`;
            objectsList.appendChild(item);
        });
    },

    async sendFrameForDetection(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: DetectionCallbacks
    ): Promise<void> {
        if (!video.videoWidth || !video.videoHeight || !this.isDetecting) return;

        const targetWidth = 640;
        const scale = targetWidth / video.videoWidth;
        canvas.width = targetWidth;
        canvas.height = Math.round(video.videoHeight * scale);

        const ctx = canvas.getContext('2d')!;
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

        const blob = await new Promise<Blob | null>((resolve) =>
            canvas.toBlob(resolve, 'image/jpeg', 0.7)
        );
        const formData = new FormData();
        formData.append('frame', blob!, 'frame.jpg');

        try {
            callbacks.onDetecting();
            const res = await fetch('/detect', { method: 'POST', body: formData });
            const data: DetectionResult = await res.json();
            callbacks.onResult(data);
        } catch (err) {
            console.error('Detection request failed:', err);
            callbacks.onError(err);
        }
    },

    startDetectionLoop(
        video: HTMLVideoElement,
        canvas: HTMLCanvasElement,
        callbacks: DetectionCallbacks,
        controls: DetectionControls
    ): void {
        if (this.isDetecting) return;
        this.isDetecting = true;
        controls.startBtn.disabled = true;
        controls.stopBtn.disabled = false;
        callbacks.onStart();
        this.detectionInterval = setInterval(
            () => this.sendFrameForDetection(video, canvas, callbacks),
            900
        );
    },

    stopDetectionLoop(
        callbacks: Pick<DetectionCallbacks, 'onStop'>,
        controls: DetectionControls
    ): void {
        this.isDetecting = false;
        if (this.detectionInterval) clearInterval(this.detectionInterval);
        this.detectionInterval = null;
        controls.startBtn.disabled = false;
        controls.stopBtn.disabled = true;
        callbacks.onStop();
    },
} satisfies ObstacleApi;
