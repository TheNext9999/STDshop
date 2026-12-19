"""
AI/service.py
Logic của Chat AI, tách khỏi lớp HTTP (views.py) để dễ kiểm thử và nâng cấp.
"""

import os
import re
import unicodedata

from openai import OpenAI

from landing.models import MarketProduct
from shop.models import Product

from . import config


STOP_WORDS = {
    "anh", "ban", "bao", "bao nhieu", "cac", "cho", "co", "gi", "giup",
    "hay", "la", "minh", "mua", "nao", "nhe", "nhung", "oi", "sao",
    "san", "pham", "toi", "tim", "tu", "van", "va", "voi", "em", "can",
    "muon", "gia", "re", "duoi", "tren", "khoang", "tam", "tien",
    "sinh", "vien",
    "nhieu", "loai", "the", "nhi", "chiec", "mot",
    "do", "phong", "tro", "mon", "con", "khong", "vay", "qua",
    "pass", "lai", "cu", "thanh", "ly", "hang", "nhat", "khac", "nua",
    "duoc", "chiec", "mot", "chung", "khong", "duoc",
}

MARKET_INTENT_PHRASES = (
    "do cu", "hang cu", "pass lai", "thanh ly", "second hand",
    "da qua su dung", "do da dung", "do cu gia re", "do pass",
)
MARKET_INTENT_TOKENS = {
    "do", "mon", "pass", "lai", "cu", "thanh", "ly", "hang",
    "da", "qua", "su", "dung", "second", "hand", "used",
}
CHEAP_INTENT_PHRASES = (
    "gia re", "re nhat", "gia thap", "gia sinh vien", "duoi",
)
MARKET_DETAIL_KEYWORDS = {"nguyen", "zin", "tot", "dep"}

PRIMARY_TYPE_RULES = (
    (
        "phone",
        ("dien thoai", "smartphone", "phone"),
        ("phone", "dien thoai", "smart phone"),
        ("iphone", "samsung", "oppo", "xiaomi", "realme", "galaxy"),
        ("gia do", "stand", "op lung"),
    ),
    (
        "laptop",
        ("laptop", "may tinh xach tay"),
        ("laptop", "may tinh xach tay"),
        ("laptop", "thinkpad", "macbook"),
        ("gia do", "stand", "tui laptop", "bao laptop"),
    ),
    (
        "headphone",
        ("tai nghe", "headphone", "airpod"),
        ("tai nghe", "am thanh", "audio"),
        ("tai nghe", "headphone", "airpod"),
        (),
    ),
)


def _primary_product_type(message):
    normalized = _normalize(message)
    for type_name, phrases, _, _, _ in PRIMARY_TYPE_RULES:
        if any(phrase in normalized for phrase in phrases):
            return type_name
    return None


def _matches_primary_type(product, product_type):
    if not product_type:
        return True

    rule = next(rule for rule in PRIMARY_TYPE_RULES if rule[0] == product_type)
    category_phrases = rule[2]
    name_aliases = rule[3]
    negative_phrases = rule[4]

    if isinstance(product, MarketProduct):
        name = _normalize(product.name)
        category = _normalize(product.get_category_display())
        description = _normalize(product.description)
        combined = f"{name} {category} {description}"
        if any(negative in combined for negative in negative_phrases):
            return False
        if product.category == (
            "phone" if product_type == "phone"
            else "laptop" if product_type == "laptop"
            else "audio" if product_type == "headphone"
            else ""
        ):
            return True
        if any(phrase in name for phrase in name_aliases):
            return True
        return any(phrase in category for phrase in category_phrases)

    name = _normalize(product.name)
    category_text = _normalize(" ".join(
        category.name or "" for category in product.catergory.all()
    ))
    combined = f"{name} {category_text}"
    if any(negative in combined for negative in negative_phrases):
        return False
    return (
        any(phrase in name for phrase in name_aliases)
        or any(phrase in category_text for phrase in category_phrases)
    )


def _normalize(value):
    value = unicodedata.normalize("NFD", str(value or "").lower())
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    return value.replace("đ", "d")


def _tokens(value):
    return {
        token for token in re.findall(r"[a-z0-9]+", _normalize(value))
        if len(token) > 1
        and not token[0].isdigit()
        and token not in STOP_WORDS
    }


def _extract_budget(message):
    normalized = _normalize(message)
    if not re.search(r"\b(duoi|toi da|khong qua|trong tam|tam gia|budget)\b", normalized):
        return None

    match = re.search(
        r"(?:duoi|toi da|khong qua|trong tam|tam gia|budget)\s*"
        r"([0-9]+(?:[.,][0-9]+)?)\s*(trieu|tr|nghin|ngan|k)?",
        normalized,
    )
    if not match:
        return None

    raw_amount = match.group(1)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw_amount):
        amount = float(re.sub(r"[.,]", "", raw_amount))
    else:
        amount = float(raw_amount.replace(",", "."))
    unit = match.group(2)
    if unit in {"trieu", "tr"}:
        amount *= 1_000_000
    elif unit in {"nghin", "ngan", "k"}:
        amount *= 1_000
    elif amount < 10_000:
        amount *= 1_000
    return int(amount)


def _product_text(product):
    categories = [category.name or "" for category in product.catergory.all()]
    return {
        "name": _normalize(product.name),
        "detail": _normalize(product.detail),
        "categories": _normalize(" ".join(categories)),
        "category_names": categories,
    }


def _market_product_text(product):
    return {
        "name": _normalize(product.name),
        "detail": _normalize(" ".join((
            product.description or "",
            product.brand or "",
            product.location or "",
            product.get_category_display(),
            product.condition_label,
        ))),
        "categories": _normalize(product.get_category_display()),
    }


def _has_market_intent(message):
    normalized = _normalize(message)
    return (
        any(phrase in normalized for phrase in MARKET_INTENT_PHRASES)
        or bool(re.search(r"\b(pass|cu|used)\b", normalized))
    )


def _rank_product(text, keywords, phrase):
    name_tokens = _tokens(text["name"])
    category_tokens = _tokens(text["categories"])
    detail_tokens = _tokens(text["detail"])
    score = 0
    matched = 0
    strong_matches = 0

    for keyword in keywords:
        if keyword in name_tokens:
            score += 4
            matched += 1
            strong_matches += 1
        elif keyword in category_tokens:
            score += 3
            matched += 1
            strong_matches += 1
        elif keyword in detail_tokens:
            score += 1
            matched += 1

    if phrase and phrase in text["name"]:
        score += 5

    required_matches = (len(keywords) * 3 + 3) // 4
    required_strong_matches = 1
    if (
        score < 3
        or matched < required_matches
        or strong_matches < required_strong_matches
    ):
        return 0
    return score


FOLLOW_UP_MARKERS = (
    "cai nay", "cai do", "cai nao", "loai nay", "loai do", "mon nay",
    "mon do", "san pham nay", "san pham do", "con hang", "gia bao nhieu",
    "re nhat", "gia thap nhat", "dat nhat", "so sanh", "chi tiet",
    "con cai nao khac", "con cai nao nua", "con mon nao khac",
    "con mon nao nua", "co cai nao khac", "co mon nao khac",
    "cai khac", "mon khac", "san pham khac",
    "con san pham nao khac", "con san pham nao nua",
    "co san pham nao khac", "co san pham nao nua",
    "con nguyen", "nguyen khong", "con mon nao",
)
ALTERNATIVE_REQUEST_MARKERS = (
    "khac nua", "con cai khac", "con mon khac", "con san pham khac",
    "cai nao khac", "mon nao khac", "san pham nao khac",
    "con den khac", "loai nao khac", "mau nao khac", "lua chon khac",
)


def find_products(user_message, history=None, exclude_product_ids=None):
    """Return relevant approved products and whether to show their cards."""
    message = str(user_message or "").strip()
    normalized_message = _normalize(message)
    primary_product_type = _primary_product_type(
        f"{' '.join(msg.get('content', '') for msg in history or [] if isinstance(msg, dict))} {message}"
        if any(marker in normalized_message for marker in FOLLOW_UP_MARKERS)
        else message
    )
    asking_for_alternatives = (
        any(marker in normalized_message for marker in ALTERNATIVE_REQUEST_MARKERS)
        or bool(re.search(r"\bcon\b.{0,50}\bkhac\b", normalized_message))
    )
    search_message = message
    previous_topic = ""
    if any(marker in normalized_message for marker in FOLLOW_UP_MARKERS):
        for previous in reversed(history or []):
            if (
                isinstance(previous, dict)
                and previous.get("role") == "user"
                and isinstance(previous.get("content"), str)
                and previous["content"].strip()
            ):
                previous_content = previous["content"]
                normalized_previous = _normalize(previous_content)
                if not any(marker in normalized_previous for marker in FOLLOW_UP_MARKERS):
                    search_message = previous_content
                    previous_topic = previous_content
                    break

    combined_query = f"{search_message} {message}"
    normalized_query = _normalize(combined_query)
    market_intent = _has_market_intent(combined_query)
    if previous_topic:
        market_intent = market_intent or _has_market_intent(previous_topic)

    keywords = _tokens(search_message)
    if previous_topic:
        keywords.update(_tokens(message))
    if market_intent:
        keywords.difference_update(MARKET_INTENT_TOKENS)

    budget = _extract_budget(message)
    phrase = _normalize(search_message)
    cheapest_first = any(
        term in normalized_query for term in CHEAP_INTENT_PHRASES
    )
    most_expensive_first = any(
        term in normalized_query for term in ("dat nhat", "gia cao nhat")
    )

    if not keywords and budget is None and not market_intent:
        return [], False

    products = []
    if not market_intent:
        products.extend(
            Product.objects.filter(is_approved=True).prefetch_related("catergory")
        )
    market_products = list(
        MarketProduct.objects.filter(is_approved=True, is_sold=False)
        .select_related("seller")
    )
    products.extend(market_products)
    excluded_ids = []
    excluded_keys = set()
    if asking_for_alternatives:
        excluded_ids = [
            product_id
            for product_id in (exclude_product_ids or [])
            if isinstance(product_id, int) and product_id > 0
        ]
        for product_key in exclude_product_ids or []:
            if isinstance(product_key, str) and ":" in product_key:
                source, raw_id = product_key.split(":", 1)
                if source in {"shop", "market"} and raw_id.isdigit():
                    excluded_keys.add(f"{source}:{int(raw_id)}")

    ranked_products = []
    for product in products:
        is_market_product = isinstance(product, MarketProduct)
        if not _matches_primary_type(product, primary_product_type):
            continue
        product_key = f"{'market' if is_market_product else 'shop'}:{product.id}"
        if product_key in excluded_keys:
            continue

        if excluded_ids and not is_market_product and product.id in excluded_ids:
            continue

        price = product.price if is_market_product else product.sale_price
        if budget is not None and price > budget:
            continue

        text = _market_product_text(product) if is_market_product else _product_text(product)
        if keywords:
            score = _rank_product(text, keywords, phrase)
            all_market_text_tokens = _tokens(
                text["name"] + " " + text["categories"] + " " + text["detail"]
            )
            if (
                is_market_product
                and keywords.intersection(MARKET_DETAIL_KEYWORDS)
                and keywords.issubset(all_market_text_tokens)
            ):
                score = max(score, 1)
            if score == 0:
                continue
        else:
            score = 0
        ranked_products.append((score, product))

    ranked_products.sort(
        key=lambda item: (
            (item[1].price if isinstance(item[1], MarketProduct) else item[1].sale_price)
            if cheapest_first else (
                -(item[1].price if isinstance(item[1], MarketProduct) else item[1].sale_price)
                if most_expensive_first else -item[0]
            ),
            -item[0] if cheapest_first or most_expensive_first else 0,
            (
                item[1].is_sold if isinstance(item[1], MarketProduct)
                else (item[1].stock or 0) <= 0
            ),
            item[1].price if isinstance(item[1], MarketProduct) else item[1].sale_price,
            item[1].id,
        )
    )
    matched_products = [product for _, product in ranked_products[:config.MAX_PRODUCTS]]
    return matched_products, bool(matched_products)


def format_product_info(products):
    """Định dạng dữ liệu sản phẩm có thật để AI tư vấn chính xác."""
    formatted = []
    for product in products or []:
        if isinstance(product, MarketProduct):
            details = [
                f"- {product.name} (đồ thanh lý do người dùng đăng)",
                f"Giá bán: {product.price:,} VNĐ",
                f"Danh mục: {product.get_category_display()}",
                f"Tình trạng: {product.condition_label}",
            ]
            if product.brand:
                details.append(f"Thương hiệu: {product.brand}")
            if product.location:
                details.append(f"Khu vực: {product.location}")
            if product.ship_methods:
                details.append(f"Giao dịch/giao hàng: {product.ship_methods}")
            if product.description:
                details.append(f"Mô tả: {product.description[:300]}")
            formatted.append(" | ".join(details))
            continue

        category_names = [category.name for category in product.catergory.all() if category.name]
        price = int(product.price)
        sale_price = int(product.sale_price)
        details = [
            f"- {product.name}",
            f"Giá: {sale_price:,} VNĐ",
        ]
        if sale_price != price:
            details.append(f"Giá gốc: {price:,} VNĐ")
        if category_names:
            details.append(f"Danh mục: {', '.join(category_names)}")
        if product.stock is not None:
            details.append("Còn hàng" if product.stock > 0 else "Tạm hết hàng")
        if product.detail:
            details.append(f"Mô tả: {product.detail[:300]}")
        formatted.append(" | ".join(details))
    return "\n".join(formatted)


def build_messages(system_prompt, history, user_message):
    """Ghép prompt, các lượt hội thoại gần nhất và tin nhắn mới."""
    messages = [{"role": "system", "content": system_prompt}]
    valid_history = []
    for msg in history or []:
        if not isinstance(msg, dict) or msg.get("role") not in {"user", "assistant"}:
            continue
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            valid_history.append({"role": msg["role"], "content": content[:4000]})
    messages.extend(valid_history[-12:])
    messages.append({"role": "user", "content": str(user_message or "")[:4000]})
    return messages


def ask_ai(system_prompt, history, user_message):
    """Gọi mô hình AI và trả về nội dung câu trả lời đã chuẩn hóa."""
    client = OpenAI(
        api_key=os.environ.get(config.API_KEY_ENV),
        base_url=config.BASE_URL,
    )
    response = client.chat.completions.create(
        model=config.MODEL,
        messages=build_messages(system_prompt, history, user_message),
        max_tokens=config.MAX_TOKENS,
        temperature=config.TEMPERATURE,
    )
    content = response.choices[0].message.content
    return (content or "").strip()


def products_payload(products):
    """Chuyển sản phẩm thành dữ liệu JSON cho thẻ sản phẩm trong khung chat."""
    payload = []
    for product in (products or [])[:config.MAX_PRODUCTS]:
        if isinstance(product, MarketProduct):
            payload.append({
                "id": product.id,
                "product_type": "market",
                "product_key": f"market:{product.id}",
                "name": product.name,
                "price": product.price,
                "sale_price": product.price,
                "discount_percent": product.discount_percent,
                "condition": product.condition_label,
                "location": product.location,
                "image": product.ImageURL,
                "url": f"/landing/product/{product.id}/",
            })
            continue

        payload.append({
            "id": product.id,
            "product_type": "shop",
            "product_key": f"shop:{product.id}",
            "name": product.name,
            "price": product.price,
            "sale_price": product.sale_price,
            "discount_percent": product.discount_percent or 0,
            "stock": product.stock,
            "image": product.ImageURL,
            "url": f"/detail/?id={product.id}",
        })
    return payload
