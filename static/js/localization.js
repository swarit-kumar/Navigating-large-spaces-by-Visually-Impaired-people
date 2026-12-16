window.localizationApi = {
    localizationInterval: null,
    isRunning: false,
    requestInFlight: false,

    async fetchLocation() {
        try {
            const res = await fetch('/location');
            const data = await res.json();
            return data.location || 'No AprilTag detected yet.';
        } catch (err) {
            console.error('Location fetch error:', err);
            return 'No AprilTag detected yet.';
        }
    },

    async sendFrameForLocalization(video, canvas, callbacks) {
        if (!video.videoWidth || !video.videoHeight || !this.isRunning || this.requestInFlight) return;
        this.requestInFlight = true;

        try {
            const targetWidth = 640;
            const scale = targetWidth / video.videoWidth;
            canvas.width = targetWidth;
            canvas.height = Math.round(video.videoHeight * scale);

            const ctx = canvas.getContext('2d');
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

            const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.8));
            if (!blob) return;

            const formData = new FormData();
            formData.append('frame', blob, 'frame.jpg');

            const res = await fetch('/localize', { method: 'POST', body: formData });
            const data = await res.json();
            callbacks.onResult(data);
        } catch (err) {
            console.error('Localization request failed:', err);
            callbacks.onError(err);
        } finally {
            this.requestInFlight = false;
        }
    },

    startLocalizationLoop(video, canvas, callbacks) {
        if (this.isRunning) return;
        this.isRunning = true;
        callbacks.onStart();

        this.sendFrameForLocalization(video, canvas, callbacks);
        this.localizationInterval = setInterval(() => {
            this.sendFrameForLocalization(video, canvas, callbacks);
        }, 700);
    },

    stopLocalizationLoop(callbacks) {
        this.isRunning = false;
        if (this.localizationInterval) clearInterval(this.localizationInterval);
        this.localizationInterval = null;
        this.requestInFlight = false;
        callbacks.onStop();
    }
};
