document.addEventListener('DOMContentLoaded', () => {
    // Selectors - Inputs
    const fileA = document.getElementById('file-a');
    const fileB = document.getElementById('file-b');
    const previewA = document.getElementById('preview-a');
    const previewB = document.getElementById('preview-b');
    const btnGenerate = document.getElementById('btn-generate');
    
    // Selectors - Progress
    const progressArea = document.getElementById('progress-area');
    const progressBar = document.getElementById('progress-bar');
    const progressPercent = document.getElementById('progress-percent');
    const statusMsg = document.getElementById('status-msg');
    
    // Selectors - Result
    const videoPlaceholder = document.getElementById('video-placeholder');
    const resultWrapper = document.getElementById('result-wrapper');
    const resultVideo = document.getElementById('result-video');
    const btnDownload = document.getElementById('btn-download');
    const btnRestart = document.getElementById('btn-restart');

    let jobId = null;
    let pollInterval = null;

    // ── Image Handling ──────────────────────────────

    function handleFile(file, preview, cardId) {
        if (!file) return;
        const reader = new FileReader();
        reader.onload = (e) => {
            preview.src = e.target.result;
            preview.classList.remove('hidden');
            document.querySelector(`#${cardId} .drop-zone-content`).classList.add('hidden');
            checkReady();
        };
        reader.readAsDataURL(file);
    }

    fileA.addEventListener('change', (e) => handleFile(e.target.files[0], previewA, 'card-a'));
    fileB.addEventListener('change', (e) => handleFile(e.target.files[0], previewB, 'card-b'));

    function checkReady() {
        if (fileA.files[0] && fileB.files[0]) {
            btnGenerate.disabled = false;
        }
    }

    // ── Generation Request ─────────────────────────────────

    btnGenerate.addEventListener('click', async () => {
        const formData = new FormData();
        formData.append('dog_a', fileA.files[0]);
        formData.append('dog_b', fileB.files[0]);

        btnGenerate.disabled = true;
        btnGenerate.querySelector('.btn-text').innerText = 'Processing...';
        
        try {
            const response = await fetch('/api/generate', {
                method: 'POST',
                body: formData
            });
            const data = await response.json();
            jobId = data.job_id;
            
            startPolling();
        } catch (err) {
            console.error('Generation failed:', err);
            alert('영상 생성 요청에 실패했습니다.');
            btnGenerate.disabled = false;
            btnGenerate.querySelector('.btn-text').innerText = 'Generate Tikitaka';
        }
    });

    // ── Status Polling ─────────────────────────────────

    function startPolling() {
        progressArea.classList.remove('hidden');
        pollInterval = setInterval(async () => {
            try {
                const response = await fetch(`/api/status/${jobId}`);
                if (!response.ok) throw new Error('Status check failed');
                
                const data = await response.json();
                updateProgress(data);
                
                if (data.status === 'completed') {
                    stopPolling();
                    showResult(data.video_url);
                } else if (data.status === 'failed') {
                    stopPolling();
                    alert('영상 생성에 실패했습니다: ' + (data.error || '알 수 없는 오류'));
                }
            } catch (err) {
                console.error('Polling error:', err);
            }
        }, 2000);
    }

    function stopPolling() {
        if (pollInterval) clearInterval(pollInterval);
    }

    function updateProgress(data) {
        progressBar.style.width = `${data.progress}%`;
        progressPercent.innerText = `${data.progress}%`;
        statusMsg.innerText = data.message;

        // Step active state management
        const steps = document.querySelectorAll('.step');
        steps.forEach(s => s.classList.remove('active', 'done'));

        if (data.progress > 0) steps[0].classList.add('active');
        if (data.progress >= 30) { steps[0].classList.add('done'); steps[1].classList.add('active'); }
        if (data.progress >= 60) { steps[1].classList.add('done'); steps[2].classList.add('active'); }
        if (data.progress >= 80) { steps[2].classList.add('done'); steps[3].classList.add('active'); }
        if (data.progress === 100) steps[3].classList.add('done');
    }

    // ── Result Display ─────────────────────────────────

    function showResult(videoUrl) {
        // Hide placeholder and show video wrapper
        videoPlaceholder.classList.add('hidden');
        resultWrapper.classList.remove('hidden');
        
        resultVideo.src = videoUrl;
        resultVideo.play();
        btnDownload.href = videoUrl;
        
        // Update button text
        btnGenerate.querySelector('.btn-text').innerText = 'Video Ready!';
    }

    btnRestart.addEventListener('click', () => {
        location.reload();
    });
});
