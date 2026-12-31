# ============================================================
#  shop/password_reset.py
#  Chức năng QUÊN MẬT KHẨU (gửi email tự động) - dựa trên view có sẵn của Django, bổ sung:
#   - liên kết trong email dùng ĐÚNG tên miền người dùng đang truy cập (không dùng
#     "example.com" của Site mặc định)
#   - giới hạn số lần yêu cầu để không bị lợi dụng spam email
#   - lỗi gửi email (SMTP sai, mất mạng...) được ghi log; khi đang phát triển (DEBUG) còn báo rõ
#     trên trang để dễ sửa cấu hình, người dùng thường không bao giờ thấy trang lỗi 500
#   - giao diện + email tiếng Việt, đồng bộ với trang đăng nhập
#  Đường dẫn và tên route giữ nguyên như cũ (xem shop/urls.py).
# ============================================================

import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.views import (
    PasswordResetView, PasswordResetDoneView,
    PasswordResetConfirmView, PasswordResetCompleteView,
)
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.template import loader
from django.urls import reverse_lazy

from . import captcha
from .captcha import client_ip as _client_ip      # dùng chung 1 hàm lấy IP với phần captcha

logger = logging.getLogger(__name__)

SITE_NAME = 'STDShop'

# ---- Giới hạn số lần yêu cầu ----
IP_LIMIT, IP_WINDOW = 5, 15 * 60          # tối đa 5 yêu cầu / 15 phút cho mỗi địa chỉ IP (báo lỗi rõ ràng)
EMAIL_LIMIT, EMAIL_WINDOW = 3, 60 * 60    # tối đa 3 email / giờ cho mỗi địa chỉ email (lặng lẽ bỏ qua phần dư)


def _hit(key, window):
    """Đếm 1 lần gọi trong khoảng `window` giây, trả về tổng số lần đã gọi (kể cả lần này)."""
    if cache.add(key, 1, window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:                     # khóa vừa hết hạn đúng lúc
        cache.set(key, 1, window)
        return 1


def timeout_text():
    """Thời hạn của liên kết đặt lại mật khẩu, viết cho người đọc: '1 giờ', '30 phút'..."""
    seconds = int(settings.PASSWORD_RESET_TIMEOUT)
    if seconds >= 3600 and seconds % 3600 == 0:
        return f'{seconds // 3600} giờ'
    return f'{max(1, round(seconds / 60))} phút'


class StdPasswordResetForm(PasswordResetForm):
    """Mỗi địa chỉ email chỉ nhận tối đa EMAIL_LIMIT email đặt lại mật khẩu trong EMAIL_WINDOW.
    Vượt giới hạn thì bỏ qua lặng lẽ (người dùng vẫn thấy trang 'đã gửi') để kẻ xấu không
    thể biết email nào đã đăng ký, cũng không thể dùng chức năng này để spam một hộp thư."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.send_errors = []          # lỗi gửi email (nếu có) để view quyết định cách báo

    def get_users(self, email):
        users = list(super().get_users(email))
        if not users:
            return iter(())
        if _hit(f'pwreset-email:{email.strip().lower()}', EMAIL_WINDOW) > EMAIL_LIMIT:
            return iter(())
        return iter(users)

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        """Gửi email như bản gốc của Django, nhưng ghi lại lỗi (SMTP sai mật khẩu, mất mạng...) thay vì
        chỉ nuốt im lặng. Bản Django mới cố ý không để lỗi gửi mail lộ ra người dùng (tránh dò xem email
        nào đã đăng ký) nên người phát triển rất khó biết vì sao email không tới."""
        subject = ''.join(loader.render_to_string(subject_template_name, context).splitlines())
        body = loader.render_to_string(email_template_name, context)
        message = EmailMultiAlternatives(subject, body, from_email, [to_email])
        if html_email_template_name is not None:
            message.attach_alternative(loader.render_to_string(html_email_template_name, context), 'text/html')
        try:
            message.send()
        except Exception as exc:
            logger.exception('Không gửi được email đặt lại mật khẩu cho user id=%s', context['user'].pk)
            self.send_errors.append(f'{type(exc).__name__}: {exc}')


# Thông báo lỗi mật khẩu của Django mặc định bằng tiếng Anh -> dịch sang tiếng Việt theo mã lỗi.
# (Không đổi LANGUAGE_CODE của cả site vì nó còn đổi cách hiển thị số thập phân, có thể làm hỏng
#  các giá trị như "width: 45.5%" trong giao diện.)
VI_PASSWORD_ERRORS = {
    'password_mismatch': 'Hai mật khẩu không khớp.',
    'password_too_similar': 'Mật khẩu quá giống tên đăng nhập hoặc thông tin cá nhân của bạn.',
    'password_too_short': 'Mật khẩu quá ngắn, cần ít nhất %(min_length)d ký tự.',
    'password_too_common': 'Mật khẩu này quá phổ biến, rất dễ bị đoán ra.',
    'password_entirely_numeric': 'Mật khẩu không được chỉ gồm chữ số.',
}


class StdSetPasswordForm(SetPasswordForm):
    """Form đặt mật khẩu mới, thông báo lỗi bằng tiếng Việt.

    Dịch ở add_error (điểm chung mọi lỗi đi qua) nên chạy đúng với cả Django cũ (clean_new_password2)
    lẫn Django mới (validate_passwords / validate_password_for_user)."""

    def add_error(self, field, error):
        if isinstance(error, ValidationError) and hasattr(error, 'error_list'):
            translated = []
            for item in error.error_list:
                template = VI_PASSWORD_ERRORS.get(item.code)
                if template:
                    translated.append(ValidationError(template % (item.params or {}), code=item.code))
                else:
                    translated.append(item)
            error = ValidationError(translated)
        super().add_error(field, error)


class StdPasswordResetView(PasswordResetView):
    template_name = 'shop/account/password_reset_form.html'
    form_class = StdPasswordResetForm
    email_template_name = 'shop/account/emails/password_reset_email.txt'
    html_email_template_name = 'shop/account/emails/password_reset_email.html'
    subject_template_name = 'shop/account/emails/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')

    def post(self, request, *args, **kwargs):
        if _hit(f'pwreset-ip:{_client_ip(request)}', IP_WINDOW) > IP_LIMIT:
            form = self.get_form()
            form.add_error(None, 'Bạn đã yêu cầu quá nhiều lần. Vui lòng thử lại sau ít phút.')
            return self.render_to_response(self.get_context_data(form=form), status=429)

        captcha_ok, captcha_error = captcha.verify(request)      # Cloudflare Turnstile (tự tắt nếu chưa có khóa)
        if not captcha_ok:
            form = self.get_form()
            form.add_error(None, captcha_error)
            return self.render_to_response(self.get_context_data(form=form))
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(captcha.context())
        return ctx

    def form_valid(self, form):
        # domain lấy từ chính địa chỉ đang truy cập (localhost:8000, tên miền ngrok...) để liên kết
        # trong email mở được, thay vì "example.com" của Site mặc định.
        self.extra_email_context = {
            'domain': self.request.get_host(),
            'site_name': SITE_NAME,
            'timeout_text': timeout_text(),
        }
        response = super().form_valid(form)
        # Gửi email lỗi: người dùng bình thường vẫn thấy trang "đã gửi" (để không lộ email nào có tài khoản),
        # lỗi nằm trong terminal/log. Riêng khi đang phát triển (DEBUG) thì báo rõ để dễ sửa cấu hình.
        if form.send_errors and settings.DEBUG:
            messages.error(
                self.request,
                'Chế độ phát triển: không gửi được email (' + form.send_errors[0] + '). '
                'Hãy kiểm tra EMAIL_HOST_USER / EMAIL_HOST_PASSWORD trong file .env và cửa sổ terminal.'
            )
        return response


class StdPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'shop/account/password_reset_done.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['timeout_text'] = timeout_text()
        # Khi đang phát triển (chưa cấu hình SMTP), email được in ra cửa sổ terminal chứ không gửi đi
        ctx['console_mode'] = settings.EMAIL_BACKEND.endswith('console.EmailBackend')
        return ctx


class StdPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'shop/account/password_reset_confirm.html'
    form_class = StdSetPasswordForm
    success_url = reverse_lazy('password_reset_complete')


class StdPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'shop/account/password_reset_complete.html'