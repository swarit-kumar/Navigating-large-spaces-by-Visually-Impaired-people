window.obstacleApi = {
    stream: null,
    detectionInterval: null,
    isDetecting: false,
    selectedDeviceId: null,
    requestInFlight: false,

    async listCameras(cameraSelect) {
        try {
            const devices = await navigator.mediaDevices.enumerateDevices();
            const videoInputs = devices.filter((d) => d.kind === 'videoinput');
            cameraSelect.innerHTML = '';
            const automatic = document.createElement('option');
            automatic.value = '';
            automatic.textContent = 'Automatic (prefer rear camera)';
            cameraSelect.appendChild(automatic);

            videoInputs.forEach((device, index) => {
                const option = document.createElement('option');
                option.value = device.deviceId;
                option.textContent = device.label || `Camera ${index + 1}`;
                cameraSelect.appendChild(option);
            });

            if (videoInputs.some(d => d.deviceId === this.selectedDeviceId)) {
                cameraSelect.value = this.selectedDeviceId;
            } else {
                this.selectedDeviceId = null;
                const active = this.stream?.getVideoTracks?.()[0]?.getSettings?.().deviceId;
                if (active && videoInputs.some(d => d.deviceId === active)) cameraSelect.value = active;
                else cameraSelect.value = '';
            }
        } catch (err) {
            console.error('Camera listing failed:', err);
        }
    },

    async startCamera(video, cameraSelect) {
        if (this.stream) {
            this.stream.getTracks().forEach((track) => track.stop());
        }

        this.stream = await navigator.mediaDevices.getUserMedia({
            video: this.selectedDeviceId ? { deviceId: { exact: this.selectedDeviceId } } : { facingMode: { ideal: 'environment' } },
            audio: false,
        });
        video.srcObject = this.stream;
        await video.play();
    },

    renderObjects(objectsList, objects) {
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

    generation: 0,
    maxFps: 5,
    maxFrameAgeMs: 2500,
    lastResultAt: null,
    processedFps: 0,

    async sendFrameForDetection(video, canvas, callbacks, generation) {
        if (!video.videoWidth || !video.videoHeight || !this.isDetecting || this.requestInFlight) return;
        this.requestInFlight = true;
        const capturedAt = performance.now();
        let staleTimer;
        try {
            canvas.width = 640;
            canvas.height = Math.max(1, Math.round(video.videoHeight * 640 / video.videoWidth));
            canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
            const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.7));
            if (!blob) throw new Error('Camera frame could not be encoded.');
            if (!this.isDetecting || generation !== this.generation) return;
            const formData = new FormData();
            formData.append('frame', blob, 'frame.jpg');
            formData.append('stream_id', this.streamId);
            callbacks.onDetecting();
            // Do not abort and immediately send another request: Flask may still
            // be doing inference after an HTTP cancellation. Keep one in flight.
            staleTimer = setTimeout(() => {
                if (this.isDetecting && generation === this.generation) {
                    callbacks.onStale?.();
                    window.feedbackAudio?.invalidateDetection();
                }
            }, this.maxFrameAgeMs);
            const res = await fetch('/detect', { method: 'POST', body: formData });
            const data = await res.json();
            if (!this.isDetecting || generation !== this.generation) return;
            if (!res.ok) throw new Error(data.error || `Detection failed (${res.status}).`);
            const receivedAt = performance.now();
            const age = receivedAt - capturedAt;
            if (age > this.maxFrameAgeMs) {
                callbacks.onStale?.();
                window.feedbackAudio?.invalidateDetection();
                this.streamId = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
                return; // Reset temporal decisions after discarding a stale result.
            }
            if (this.lastResultAt !== null) {
                const fps = 1000 / Math.max(1, receivedAt - this.lastResultAt);
                this.processedFps = this.processedFps ? 0.7 * this.processedFps + 0.3 * fps : fps;
            }
            this.lastResultAt = receivedAt;
            data.client_metrics = { frame_age_ms: age, processed_fps: this.processedFps };
            callbacks.onResult(data);
        } catch (err) {
            if (this.isDetecting && generation === this.generation) {
                console.error('Detection request failed:', err);
                callbacks.onError(err);
                callbacks.onStale?.();
                window.feedbackAudio?.invalidateDetection();
            }
        } finally {
            clearTimeout(staleTimer);
            this.requestInFlight = false;
        }
    },

    startDetectionLoop(video, canvas, callbacks, controls) {
        if (this.isDetecting) return;
        this.isDetecting = true;
        const generation = ++this.generation;
        this.streamId = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        this.lastResultAt = null;
        this.processedFps = 0;
        controls.startBtn.disabled = true;
        controls.stopBtn.disabled = false;
        callbacks.onStart();
        const tick = async () => {
            if (!this.isDetecting || generation !== this.generation) return;
            const started = performance.now();
            await this.sendFrameForDetection(video, canvas, callbacks, generation);
            if (!this.isDetecting || generation !== this.generation) return;
            const period = 1000 / Math.max(1, Math.min(15, this.maxFps));
            // A little idle time leaves headroom for UI and localization.
            this.detectionInterval = setTimeout(tick, Math.max(30, period - (performance.now() - started)));
        };
        tick();
    },

    stopDetectionLoop(callbacks, controls) {
        this.isDetecting = false;
        ++this.generation;
        clearTimeout(this.detectionInterval);
        this.detectionInterval = null;
        // An old request retains ownership of requestInFlight until it finishes.
        controls.startBtn.disabled = false;
        controls.stopBtn.disabled = true;
        window.feedbackAudio?.stopDetection();
        callbacks.onStop();
    }
};
