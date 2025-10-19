
// --- Simple toast utility ---
function toast(message, type = 'info'){
    let el = document.createElement('div');
    el.className = 'toast ' + type;
    el.textContent = message;
    document.body.appendChild(el);
    setTimeout(()=> el.classList.add('visible'), 20);
    setTimeout(()=>{ el.classList.remove('visible'); setTimeout(()=>el.remove(),300); }, 3500);
}

// Access webcam
const video = document.getElementById('video');
const canvas = document.getElementById('canvas');
const ctx = canvas.getContext?.('2d');
const markInBtn = () => document.querySelector('.controls .btn.primary');
const markOutBtn = () => document.querySelector('.controls .btn.outline');
let cameraReady = false;
let cameraAvailable = true;

async function initCamera(){
    try{
        const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' } });
        video.srcObject = stream;
        // enable buttons when video has data
        video.addEventListener('loadeddata', ()=>{
            cameraReady = true;
            const btnIn = markInBtn();
            const btnOut = markOutBtn();
            if(btnIn) btnIn.disabled = false;
            if(btnOut) btnOut.disabled = false;
        });
    }catch(e){
        console.error('Webcam error', e);
        cameraAvailable = false;
        toast('Unable to access webcam. Use upload fallback below.', 'error');
    }
}
initCamera();

function captureImage(){
    return new Promise((resolve, reject)=>{
        if(!cameraAvailable){
            return reject(new Error('Camera not available'));
        }
        const width = video.videoWidth;
        const height = video.videoHeight;
        if(!width || !height){
            return reject(new Error('Camera not ready'));
        }
        canvas.width = width;
        canvas.height = height;
        const context = canvas.getContext('2d');
        try{
            context.drawImage(video, 0, 0, canvas.width, canvas.height);
            canvas.toBlob(b=>{
                if(b) resolve(b);
                else reject(new Error('Failed to convert canvas to blob'));
            }, 'image/jpeg', 0.9);
        }catch(err){
            reject(err);
        }
    });
}

async function doCapturePost(url){
    const btns = document.querySelectorAll('button');
    btns.forEach(b=> b.disabled = true);
    try{
        const blob = await captureImage();
        const fd = new FormData();
        fd.append('image', blob, 'snapshot.jpg');
        const res = await fetch(url, { method:'POST', body: fd });
        const data = await res.json();
        if(res.ok){
            toast(data.message || 'OK', 'success');
            loadAttendance();
        } else {
            toast(data.message || 'Error', 'error');
        }
    }catch(err){
        console.error('capture error:', err);
        // if camera not available, prompt to upload
        if(err && err.message && (err.message.includes('Camera not') || err.message.includes('not available'))){
            toast('Camera not available — please use the Upload image button.', 'error');
        } else {
            toast('Capture failed: ' + (err.message || 'unknown'), 'error');
        }
    }finally{ btns.forEach(b=> b.disabled = false); }
}

function markIn(){ doCapturePost('/mark_in'); }
function markOut(){ doCapturePost('/mark_out'); }

// Upload fallback handlers
document.addEventListener('DOMContentLoaded', ()=>{
    const uploadEl = document.getElementById('uploadImage');
    const uploadIn = document.getElementById('uploadIn');
    const uploadOut = document.getElementById('uploadOut');
    uploadIn?.addEventListener('click', async ()=>{
        if(!uploadEl || !uploadEl.files.length){ toast('Select an image first','error'); return; }
        const fd = new FormData(); fd.append('image', uploadEl.files[0]);
        try{ const res = await fetch('/mark_in', { method:'POST', body: fd }); const data = await res.json(); if(res.ok) toast(data.message || 'OK','success'); else toast(data.message || 'Error','error'); }catch(e){ console.error(e); toast('Upload failed','error'); }
    });
    uploadOut?.addEventListener('click', async ()=>{
        if(!uploadEl || !uploadEl.files.length){ toast('Select an image first','error'); return; }
        const fd = new FormData(); fd.append('image', uploadEl.files[0]);
        try{ const res = await fetch('/mark_out', { method:'POST', body: fd }); const data = await res.json(); if(res.ok) toast(data.message || 'OK','success'); else toast(data.message || 'Error','error'); }catch(e){ console.error(e); toast('Upload failed','error'); }
    });
});

async function markQR(){
    const val = document.getElementById('qrInput').value.trim();
    if(!val){ toast('Enter QR or ID', 'error'); return; }
    try{
        const res = await fetch('/mark_qr', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ student_id: val }) });
        const data = await res.json();
    if(res.ok){ toast(data.message || 'OK', 'success'); document.getElementById('qrInput').value=''; }
        else toast(data.message || 'Error', 'error');
    }catch(e){ console.error(e); toast('Request failed','error'); }
}

async function loadAttendance(){
    try{
        const res = await fetch('/get_attendance');
        const data = await res.json();
        const tbody = document.querySelector('#attendanceTable tbody');
        tbody.innerHTML = '';
        data.forEach(row=>{
            const tr = document.createElement('tr');
            row.forEach(cell=>{ const td = document.createElement('td'); td.textContent = cell ?? ''; tr.appendChild(td); });
            tbody.appendChild(tr);
        });
    }catch(e){ console.error(e); toast('Failed to load attendance','error'); }
}

// Modal visibility controller
function Modal(id) {
    const modal = document.getElementById(id);
    if (!modal) {
        console.error(`Modal ${id} not found`);
        return null;
    }

    return {
        show() {
            console.log(`Showing modal ${id}`);
            modal.style.display = 'flex';
            modal.setAttribute('aria-hidden', 'false');
            const input = modal.querySelector('input');
            if (input) {
                input.value = '';
                setTimeout(() => input.focus(), 50);
            }
        },
        hide() {
            console.log(`Hiding modal ${id}`);
            modal.style.display = 'none';
            modal.setAttribute('aria-hidden', 'true');
            const input = modal.querySelector('input');
            if (input) input.value = '';
        }
    };
}

// Initialize login modal controller
const loginModal = Modal('loginModal');

// Expose modal functions globally
window.showLoginModal = function(forAdmin=false) {
    console.log('Show login modal called');
    if (loginModal) {
        window.loginState = { isAdmin: true }; // Always redirect to admin
        loginModal.show();
    }
};

window.hideLoginModal = function() {
    console.log('Hide login modal called');
    if (loginModal) {
        window.loginState = { isAdmin: false };
        loginModal.hide();
    }
};

// Initialize all interactive elements
document.addEventListener('DOMContentLoaded', function(){
    console.log('Setting up page handlers');
    
    const submitPinBtn = document.getElementById('submitPin');
    const adminPinInput = document.getElementById('adminPinInput');
    
    // Log what we found
    console.log('Elements found:', {
        submitPinBtn: !!submitPinBtn,
        adminPinInput: !!adminPinInput,
        loginModal: !!document.getElementById('loginModal')
    });

    // Close button in modal closes it
    document.querySelectorAll('[onclick="hideLoginModal()"]').forEach(el => {
        el.onclick = () => window.hideLoginModal();
    });

    // Enter key in PIN input
    if(adminPinInput){
        adminPinInput.addEventListener('keydown', (ev) => {
            if(ev.key === 'Enter'){
                ev.preventDefault();
                submitPinBtn?.click();
            }
        });
    }

    // Submit PIN handler
    if(submitPinBtn){
        submitPinBtn.onclick = function(){
            const pin = adminPinInput?.value?.trim();
            if(!pin){ toast('Enter PIN','error'); return; }

            fetch('/api/check_pin', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ pin })
            })
            .then(res => res.json().then(data => ({res, data})))
            .then(({res, data}) => {
                if(res.ok && data.valid){
                    console.log('Login successful, admin:', window.loginState.isAdmin);
                    window.hideLoginModal();
                    // Always redirect to admin page on successful login
                    window.location.href = '/admin';
                    return;
                } else {
                    toast('Invalid PIN', 'error');
                    throw new Error('Invalid PIN');
                }
            })
            .then(res => res?.json())
            .then(data => {
                if(!data) return; // skip if redirected to admin
                const tbody = document.querySelector('#attendanceTable tbody');
                tbody.innerHTML = '';
                data.forEach(row => {
                    const tr = document.createElement('tr');
                    row.forEach(cell => {
                        const td = document.createElement('td');
                        td.textContent = cell ?? '';
                        tr.appendChild(td);
                    });
                    tbody.appendChild(tr);
                });
            })
            .catch(err => {
                if(err.message !== 'Invalid PIN'){ // don't double-toast
                    console.error('PIN check failed:', err);
                    toast('PIN check failed', 'error');
                }
            });
        };
    }

    // Provide old function names for compatibility
    window.showPinModal = window.showLoginModal;
    window.hidePinModal = window.hideLoginModal;
});

// Note: loading attendance requires admin PIN and must be done via the Refresh button

// append a minimal toast style
const toastStyle = document.createElement('style');
toastStyle.textContent = `
.toast{position:fixed;right:20px;bottom:20px;padding:10px 16px;border-radius:8px;background:#0b1220;color:#e6eef8;opacity:0;transform:translateY(8px);transition:all .25s}
.toast.visible{opacity:1;transform:translateY(0)}
.toast.success{background:linear-gradient(90deg,#16a34a,#059669)}
.toast.error{background:linear-gradient(90deg,#dc2626,#b91c1c)}
`;
document.head.appendChild(toastStyle);

// --- Setup modal logic (single student) ---
const setupModal = document.getElementById('setupModal');
const setupForm = document.getElementById('setupForm');

function showSetup(show=true){ if(!setupModal) return; setupModal.setAttribute('aria-hidden', show? 'false' : 'true'); }

setupForm?.addEventListener('submit', async (e)=>{
    e.preventDefault();
    const form = e.target;
    const name = form.querySelector('input[name="name"]').value.trim();
    const roll_number = form.querySelector('input[name="roll_number"]').value.trim();
    const dob = form.querySelector('input[name="dob"]').value;
    const klass = form.querySelector('input[name="class"]').value.trim();
    const section = form.querySelector('input[name="section"]').value.trim();
    const college = form.querySelector('input[name="college"]').value.trim();
    const file = form.querySelector('input[name="image"]').files[0];
    if(!name || !roll_number || !dob || !klass || !section || !college || !file){ toast('Please fill all fields', 'error'); return; }
    const fd = new FormData();
    fd.append('name', name);
    fd.append('roll_number', roll_number);
    fd.append('dob', dob);
    fd.append('class', klass);
    fd.append('section', section);
    fd.append('college', college);
    fd.append('image', file);
    try{
        const res = await fetch('/api/setup', { method: 'POST', body: fd });
        const data = await res.json();
    if(res.ok){ toast('Setup complete', 'success'); setupModal.setAttribute('aria-hidden','true'); }
        else toast(data.message || 'Setup failed', 'error');
    }catch(e){ console.error(e); toast('Setup request failed','error'); }
});

// on load check
(async function(){
    try{
        const res = await fetch('/api/is_setup');
        const data = await res.json();
        if(!data.setup) showSetup(true);
    }catch(e){ console.error(e); }
})();
