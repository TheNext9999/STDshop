/* ============================================================
   TRANG ĐĂNG NHẬP / ĐĂNG KÝ - STDShop
   Việc đăng nhập / đăng ký thật do Django xử lý qua form (action="/login/" và "/register/").
   File này chỉ lo phần giao diện: chuyển tab, hiện/ẩn mật khẩu, trạng thái đang gửi,
   kiểm tra xác nhận mật khẩu.
   ============================================================ */

// ===== Cloudflare Turnstile =====
// api.js của Cloudflare gọi hàm này khi tải xong. Có thể xảy ra trước hoặc sau khi trang dựng xong
// nên lưu cờ và để phần khởi tạo bên dưới (renderCaptchas) tự gọi khi đã sẵn sàng.
let renderCaptchas = null;
window.onTurnstileLoad = function () { if (renderCaptchas) renderCaptchas(); };

document.addEventListener('DOMContentLoaded', () => {

    const forms = {
        login: document.getElementById('form-login'),
        register: document.getElementById('form-register')
    };
    const tabs = {
        login: document.getElementById('tab-login'),
        register: document.getElementById('tab-register')
    };
    const title = document.getElementById('auTitle');
    const subtitle = document.getElementById('auSubtitle');
    const googleLabel = document.querySelector('.au-google-label');
    // Trang quên mật khẩu dùng chung file này nhưng không có tab đăng nhập/đăng ký
    const hasTabs = !!(forms.login && forms.register);

    if (hasTabs) {
        const TEXT = {
            login: {
                title: 'Chào mừng trở lại',
                subtitle: 'Đăng nhập để tiếp tục mua sắm cùng STDShop',
                google: 'Đăng nhập bằng Google'
            },
            register: {
                title: 'Tạo tài khoản mới',
                subtitle: 'Chỉ mất một phút để bắt đầu mua sắm với giá sinh viên',
                google: 'Đăng ký bằng Google'
            }
        };

        // ===== 1. CHUYỂN TAB ĐĂNG NHẬP / ĐĂNG KÝ =====
        function setTab(name) {
            Object.keys(forms).forEach(key => {
                const active = key === name;
                forms[key].hidden = !active;
                tabs[key].classList.toggle('active', active);
                tabs[key].setAttribute('aria-selected', active ? 'true' : 'false');
            });
            document.querySelectorAll('[data-for]').forEach(el => { el.hidden = el.dataset.for !== name; });
            if (title) title.textContent = TEXT[name].title;
            if (subtitle) subtitle.textContent = TEXT[name].subtitle;
            if (googleLabel) googleLabel.textContent = TEXT[name].google;
        if (renderCaptchas) renderCaptchas();      // ô captcha của form vừa hiện ra
        }

        tabs.login.addEventListener('click', () => setTab('login'));
        tabs.register.addEventListener('click', () => setTab('register'));
        document.querySelectorAll('[data-goto]').forEach(btn => {
            btn.addEventListener('click', () => setTab(btn.dataset.goto));
        });
        setTab(forms.register.hidden ? 'login' : 'register');   // khớp với tab mà server đã chọn
    }

    // ===== 2. HIỆN / ẨN MẬT KHẨU =====
    document.querySelectorAll('[data-toggle-password]').forEach(btn => {
        btn.addEventListener('click', () => {
            const input = document.getElementById(btn.dataset.togglePassword);
            if (!input) return;
            const show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            const icon = btn.querySelector('i');
            if (icon) {
                icon.classList.toggle('fa-eye', !show);
                icon.classList.toggle('fa-eye-slash', show);
            }
            btn.setAttribute('aria-pressed', show ? 'true' : 'false');
        });
    });

    // ===== 3. KIỂM TRA XÁC NHẬN MẬT KHẨU (form đăng ký) =====
    const pass1 = document.getElementById('regPassword1');
    const pass2 = document.getElementById('regPassword2');
    const matchHint = document.getElementById('regMatchHint');
    function checkMatch() {
        if (!pass1 || !pass2 || !matchHint) return;
        if (!pass2.value) {
            pass2.setCustomValidity('');
            matchHint.hidden = true;
            return;
        }
        const same = pass1.value === pass2.value;
        pass2.setCustomValidity(same ? '' : 'Mật khẩu xác nhận chưa khớp');
        matchHint.hidden = false;
        matchHint.textContent = same ? '✓ Mật khẩu khớp' : 'Mật khẩu xác nhận chưa khớp';
        matchHint.classList.toggle('ok', same);
        matchHint.classList.toggle('bad', !same);
    }
    if (pass1 && pass2) {
        pass1.addEventListener('input', checkMatch);
        pass2.addEventListener('input', checkMatch);
    }

    // ===== 4. TRẠNG THÁI "ĐANG XỬ LÝ" + CHẶN BẤM ĐÚP =====
    const submitForms = Array.from(document.querySelectorAll('form.au-form'));
    submitForms.forEach(form => {
        form.addEventListener('submit', e => {
            if (form.dataset.submitting) { e.preventDefault(); return; }

            // Captcha bật: chưa có mã xác minh thì chưa cho gửi (server cũng kiểm tra lại, đây chỉ để báo sớm)
            const captchaHolder = form.querySelector('.au-captcha[data-sitekey]');
            if (captchaHolder) {
                const oldNote = form.querySelector('.au-captcha-note');
                if (oldNote) oldNote.remove();
                let problem = '';
                if (!window.turnstile) {
                    problem = 'Không tải được bộ xác minh Cloudflare. Hãy tắt trình chặn quảng cáo hoặc tải lại trang.';
                } else {
                    const tokenInput = form.querySelector('input[name="cf-turnstile-response"]');
                    if (!tokenInput || !tokenInput.value) problem = 'Vui lòng chờ bộ xác minh hoàn tất (vài giây) rồi bấm lại.';
                }
                if (problem) {
                    e.preventDefault();
                    const note = document.createElement('p');
                    note.className = 'au-error au-captcha-note';
                    note.textContent = problem;
                    captchaHolder.insertAdjacentElement('afterend', note);
                    return;
                }
            }

            form.dataset.submitting = '1';
            const btn = form.querySelector('.au-submit');
            if (btn) btn.classList.add('is-loading');
        });
    });
    // ===== 6. CLOUDFLARE TURNSTILE: vẽ ô xác minh cho form đang hiện =====
    const widgetIds = new Map();
    renderCaptchas = function () {
        if (!window.turnstile) return;                       // Cloudflare chưa tải xong
        submitForms.forEach(form => {
            if (form.hidden || widgetIds.has(form)) return;  // form đang ẩn (tab kia) thì chờ tới khi hiện
            const holder = form.querySelector('.au-captcha[data-sitekey]');
            if (!holder) return;
            widgetIds.set(form, window.turnstile.render(holder, {
                sitekey: holder.dataset.sitekey, theme: 'light', size: 'flexible'
            }));
        });
    };
    renderCaptchas();     // Cloudflare có thể đã tải xong trước khi trang dựng xong

    // Bấm "Quay lại" của trình duyệt có thể khôi phục trang từ bộ nhớ đệm với nút đang xoay -> reset
    window.addEventListener('pageshow', e => {
        if (!e.persisted) return;
        widgetIds.forEach(id => { if (window.turnstile) window.turnstile.reset(id); });   // mã cũ đã dùng rồi
        submitForms.forEach(form => {
            delete form.dataset.submitting;
            const btn = form.querySelector('.au-submit');
            if (btn) btn.classList.remove('is-loading');
        });
    });

    // ===== 5. GOOGLE CHƯA ĐƯỢC CẤU HÌNH: báo rõ thay vì dẫn tới trang lỗi =====
    const googleOff = document.getElementById('auGoogleOff');
    const googleNote = document.getElementById('auGoogleNote');
    if (googleOff && googleNote) {
        googleOff.addEventListener('click', () => { googleNote.hidden = false; });
    }
});