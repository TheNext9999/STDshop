/* ============================================================
   TRANG ĐĂNG NHẬP / ĐĂNG KÝ - STDShop
   Việc đăng nhập / đăng ký thật do Django xử lý qua form (action="/login/" và "/register/").
   File này chỉ lo phần giao diện: chuyển tab, hiện/ẩn mật khẩu, trạng thái đang gửi,
   kiểm tra xác nhận mật khẩu.
   ============================================================ */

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
            form.dataset.submitting = '1';
            const btn = form.querySelector('.au-submit');
            if (btn) btn.classList.add('is-loading');
        });
    });
    // Bấm "Quay lại" của trình duyệt có thể khôi phục trang từ bộ nhớ đệm với nút đang xoay -> reset
    window.addEventListener('pageshow', e => {
        if (!e.persisted) return;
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