# ============================================================
#  shop/captcha.py
#  Xác minh "không phải robot" bằng CLOUDFLARE TURNSTILE cho các form đăng nhập, đăng ký,
#  quên mật khẩu.
#
#  Cách hoạt động:
#   1. Trình duyệt hiện ô Turnstile, khi xong nó điền 1 mã (token) vào ô ẩn "cf-turnstile-response".
#   2. Khi gửi form, server gửi mã đó cùng khóa bí mật tới Cloudflare để hỏi "mã này có hợp lệ không".
#      (Phải kiểm tra ở server; chỉ hiện ô ở giao diện thì bot vẫn gửi thẳng form được.)
#
#  Bật/tắt: điền TURNSTILE_SITE_KEY và TURNSTILE_SECRET_KEY trong file .env.
#  Chưa điền -> tính năng TỰ TẮT, các form chạy như cũ (không hỏng website).
# ============================================================

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'
FIELD_NAME = 'cf-turnstile-response'     # tên ô ẩn do Cloudflare tự thêm vào form
TIMEOUT = 5                              # giây - Cloudflare không phản hồi thì báo lỗi chứ không treo trang

MSG_MISSING = 'Vui lòng xác minh bạn không phải robot trước khi tiếp tục.'
MSG_FAILED = 'Xác minh không thành công (có thể đã hết hạn). Hãy thử lại.'
MSG_UNREACHABLE = 'Không kết nối được dịch vụ xác minh. Vui lòng thử lại sau ít phút.'


def client_ip(request):
    """Địa chỉ IP của người dùng. Chỉ tin X-Forwarded-For khi kết nối đến từ chính máy này
    (VD ngrok chạy cục bộ), vì ngoài ra header đó có thể bị giả mạo."""
    ip = request.META.get('REMOTE_ADDR', '')
    if ip in ('127.0.0.1', '::1'):
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        if forwarded:
            return forwarded.split(',')[0].strip()
    return ip


def is_enabled():
    return bool(getattr(settings, 'TURNSTILE_SITE_KEY', '') and getattr(settings, 'TURNSTILE_SECRET_KEY', ''))


def context():
    """Dữ liệu đưa vào template. 'turnstile_site_key' rỗng nghĩa là captcha đang tắt.
    Chỉ đưa KHÓA CÔNG KHAI (site key) ra giao diện, khóa bí mật không bao giờ rời server."""
    return {'turnstile_site_key': settings.TURNSTILE_SITE_KEY if is_enabled() else ''}


def verify(request):
    """Kiểm tra mã Turnstile trong form vừa gửi. Trả về (ok, thông báo lỗi).

    Mọi sự cố (thiếu mã, mã sai/hết hạn, Cloudflare không phản hồi, phản hồi lạ) đều trả về
    ok=False kèm thông báo thân thiện, không bao giờ làm văng lỗi 500."""
    if not is_enabled():
        return True, ''

    token = (request.POST.get(FIELD_NAME) or '').strip()
    if not token:
        return False, MSG_MISSING

    try:
        response = requests.post(
            VERIFY_URL,
            data={
                'secret': settings.TURNSTILE_SECRET_KEY,
                'response': token,
                'remoteip': client_ip(request),
            },
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        result = response.json()
    except Exception:
        logger.exception('Không gọi được Cloudflare Turnstile')
        return False, MSG_UNREACHABLE

    if isinstance(result, dict) and result.get('success') is True:
        return True, ''

    codes = result.get('error-codes') if isinstance(result, dict) else None
    logger.warning('Cloudflare Turnstile từ chối mã xác minh: %s', codes)
    return False, MSG_FAILED
