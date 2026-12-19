from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import User

from landing.models import MarketProduct
from shop.models import Catergory, Product

from .service import find_products, format_product_info, products_payload


class ProductRecommendationTests(TestCase):
    def setUp(self):
        self.category = Catergory.objects.create(
            name="Đồ trang trí",
            slug="do-trang-tri",
        )
        self.decor_lamp = self.create_product(
            "Đèn decor bàn học",
            150000,
            "Đèn LED trang trí phòng trọ",
        )
        self.cheap_lamp = self.create_product(
            "Đèn LED mini decor",
            75000,
            "Đèn trang trí bàn học",
        )
        self.keyboard = self.create_product(
            "Bàn phím cơ gaming",
            450000,
            "Bàn phím máy tính",
        )

    def create_product(self, name, price, detail, **extra):
        product = Product.objects.create(
            name=name,
            price=price,
            detail=detail,
            **extra,
        )
        product.catergory.add(self.category)
        return product

    def create_market_product(self, name, price, description, **extra):
        seller = User.objects.create_user(
            username=f"seller-{MarketProduct.objects.count()}",
            password="test-password",
        )
        return MarketProduct.objects.create(
            seller=seller,
            name=name,
            price=price,
            description=description,
            category=extra.pop("category", "audio"),
            **extra,
        )

    def test_search_ranks_matching_category_without_unrelated_products(self):
        products, show_products = find_products("Đồ decor bàn học phòng trọ")

        self.assertTrue(show_products)
        self.assertEqual({product.id for product in products}, {
            self.decor_lamp.id,
            self.cheap_lamp.id,
        })

    def test_specific_search_requires_keyword_coverage_and_name_or_category_match(self):
        headset_category = Catergory.objects.create(
            name="Tai nghe",
            slug="tai-nghe",
        )
        gaming_headset = self.create_product(
            "Tai nghe gaming có dây",
            350000,
            "Micro chống ồn cho game",
        )
        gaming_headset.catergory.clear()
        gaming_headset.catergory.add(headset_category)

        non_gaming_headset = self.create_product(
            "Tai nghe Bluetooth không dây",
            250000,
            "Âm thanh không dây dùng hằng ngày",
        )
        non_gaming_headset.catergory.clear()
        non_gaming_headset.catergory.add(headset_category)

        unrelated_product = self.create_product(
            "Đèn pin đội đầu",
            45000,
            "Phù hợp chơi game, nghe nhạc khi cắm trại",
        )

        products, show_products = find_products(
            "Có bao nhiêu loại tai nghe gaming thế nhỉ?"
        )

        self.assertTrue(show_products)
        self.assertEqual([product.id for product in products], [gaming_headset.id])
        self.assertNotIn(non_gaming_headset.id, [product.id for product in products])
        self.assertNotIn(unrelated_product.id, [product.id for product in products])

    def test_cheap_phone_request_excludes_laptop_stands_and_other_categories(self):
        phone = self.create_market_product(
            "OPPO Reno 12",
            450000,
            "Điện thoại đã qua sử dụng",
            category="phone",
        )
        iphone = self.create_market_product(
            "Apple iPhone 13",
            700000,
            "Điện thoại zin",
            category="phone",
        )
        laptop = self.create_market_product(
            "Laptop ThinkPad",
            350000,
            "Laptop văn phòng",
            category="laptop",
        )
        laptop_stand = self.create_market_product(
            "Giá đỡ laptop",
            120000,
            "Giá đỡ cho laptop và điện thoại",
            category="accessory",
        )

        products, show_products = find_products(
            "Tôi muốn mua một chiếc điện thoại giá rẻ bạn tìm cho tôi có được không?"
        )

        self.assertTrue(show_products)
        self.assertIn(phone.id, [product.id for product in products])
        self.assertIn(iphone.id, [product.id for product in products])
        self.assertNotIn(laptop.id, [product.id for product in products])
        self.assertNotIn(laptop_stand.id, [product.id for product in products])
        self.assertTrue(all(
            isinstance(product, MarketProduct) and product.category == "phone"
            for product in products
        ))

    def test_search_includes_approved_unsold_market_listings(self):
        headset = self.create_market_product(
            "Tai nghe gaming Logitech",
            275000,
            "Tai nghe cũ, mic hoạt động tốt",
            brand="Logitech",
            location="Quận 7",
        )
        self.create_market_product(
            "Tai nghe gaming đã bán",
            100000,
            "Tai nghe gaming",
            is_sold=True,
        )
        self.create_market_product(
            "Tai nghe gaming chờ duyệt",
            120000,
            "Tai nghe gaming",
            is_approved=False,
        )

        products, show_products = find_products("Tai nghe gaming")

        self.assertTrue(show_products)
        self.assertEqual(products, [headset])

    def test_market_payload_uses_listing_detail_url_and_real_attributes(self):
        headset = self.create_market_product(
            "Tai nghe gaming Logitech",
            275000,
            "Tai nghe cũ, mic hoạt động tốt",
            brand="Logitech",
            location="Quận 7",
        )

        payload = products_payload([headset])[0]
        formatted = format_product_info([headset])

        self.assertEqual(payload["product_type"], "market")
        self.assertEqual(payload["product_key"], f"market:{headset.id}")
        self.assertEqual(payload["url"], f"/landing/product/{headset.id}/")
        self.assertEqual(payload["condition"], headset.condition_label)
        self.assertIn("đồ thanh lý", formatted)
        self.assertIn("Quận 7", formatted)

    @patch("AI.views.service.ask_ai", return_value="Có một tin tai nghe thanh lý phù hợp.")
    def test_chat_endpoint_returns_market_listing_cards(self, ask_ai):
        headset = self.create_market_product(
            "Tai nghe gaming Logitech",
            275000,
            "Tai nghe cũ, mic hoạt động tốt",
        )

        response = self.client.post(
            reverse("chat_ai"),
            data='{"message":"Tai nghe gaming","history":[]}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["products"][0]["id"], headset.id)
        self.assertEqual(response.json()["products"][0]["product_type"], "market")
        self.assertEqual(
            response.json()["products"][0]["url"],
            f"/landing/product/{headset.id}/",
        )
        ask_ai.assert_called_once()

    def test_excluding_market_listing_does_not_hide_shop_product_with_same_id(self):
        market_item = self.create_market_product(
            self.decor_lamp.name,
            50000,
            "Đèn decor bàn học",
            category="study",
        )
        market_item.pk = self.decor_lamp.pk
        market_item.save()

        products, show_products = find_products(
            "Còn đèn decor bàn học nào khác?",
            [{"role": "user", "content": self.decor_lamp.name}],
            exclude_product_ids=[f"market:{market_item.id}"],
        )

        self.assertTrue(show_products)
        self.assertIn(self.decor_lamp, products)
        self.assertNotIn(market_item, products)

    def test_budget_filters_by_current_sale_price(self):
        self.decor_lamp.discount_percent = 50
        self.decor_lamp.save()

        products, show_products = find_products("Đèn decor dưới 100k")

        self.assertTrue(show_products)
        self.assertEqual([product.id for product in products], [self.decor_lamp.id, self.cheap_lamp.id])

    def test_greeting_does_not_return_random_products(self):
        products, show_products = find_products("Xin chào")

        self.assertFalse(show_products)
        self.assertEqual(products, [])

    def test_follow_up_reuses_previous_product_request(self):
        products, show_products = find_products(
            "Cái nào rẻ nhất?",
            [{"role": "user", "content": "Tìm đèn decor bàn học"}],
        )

        self.assertTrue(show_products)
        self.assertEqual(products[0].id, self.cheap_lamp.id)

    def test_follow_up_for_more_options_excludes_already_shown_products(self):
        products, show_products = find_products(
            "Còn cái nào khác nữa không?",
            [
                {"role": "user", "content": "Tìm đèn decor bàn học"},
                {"role": "assistant", "content": "Mình có vài mẫu đèn phù hợp."},
            ],
            exclude_product_ids=[self.decor_lamp.id],
        )

        self.assertTrue(show_products)
        self.assertEqual([product.id for product in products], [self.cheap_lamp.id])

    def test_follow_up_for_more_products_uses_previous_topic(self):
        products, show_products = find_products(
            "Còn sản phẩm nào khác không?",
            [
                {"role": "user", "content": "Tìm đèn decor bàn học"},
                {"role": "assistant", "content": "Mình có vài mẫu đèn phù hợp."},
            ],
            exclude_product_ids=[self.decor_lamp.id],
        )

        self.assertTrue(show_products)
        self.assertEqual([product.id for product in products], [self.cheap_lamp.id])

    def test_search_does_not_repeat_all_previously_shown_options(self):
        products, show_products = find_products(
            "Còn mẫu đèn decor nào khác không?",
            [{"role": "user", "content": "Tìm đèn decor bàn học"}],
            exclude_product_ids=[self.decor_lamp.id, self.cheap_lamp.id],
        )

        self.assertFalse(show_products)
        self.assertEqual(products, [])

    def test_used_item_search_matches_resale_intent_even_without_keyword_in_title(self):
        used_desk = self.create_market_product(
            "Bàn học gỗ 1m2",
            350000,
            "Mặt bàn còn nguyên vẹn, không sứt mẻ",
            category="furniture",
        )
        self.create_market_product(
            "Tai nghe Bluetooth",
            120000,
            "Tai nghe đã qua sử dụng",
            category="audio",
        )

        products, show_products = find_products(
            "Các món đồ pass lại cũ giá rẻ"
        )

        self.assertTrue(show_products)
        self.assertEqual(products[0].price, 120000)
        self.assertTrue(all(isinstance(product, MarketProduct) for product in products))
        self.assertIn(used_desk, products)

    def test_resale_condition_follow_up_keeps_matching_shown_listing(self):
        intact_desk = self.create_market_product(
            "Bàn học gỗ 1m2",
            350000,
            "Mặt bàn còn nguyên vẹn, không sứt mẻ",
            category="furniture",
        )
        self.create_market_product(
            "Tai nghe Bluetooth",
            120000,
            "Tai nghe đã qua sử dụng",
            category="audio",
        )

        products, show_products = find_products(
            "Vậy có món nào còn nguyên không?",
            [{"role": "user", "content": "Các món đồ pass lại cũ giá rẻ"}],
            exclude_product_ids=[f"market:{intact_desk.id}"],
        )

        self.assertTrue(show_products)
        self.assertEqual(products, [intact_desk])

    def test_product_payload_uses_real_sale_data(self):
        self.decor_lamp.discount_percent = 20
        self.decor_lamp.save()

        payload = products_payload([self.decor_lamp])[0]

        self.assertEqual(payload["sale_price"], 120000)
        self.assertEqual(payload["discount_percent"], 20)

    @patch("AI.views.service.ask_ai", return_value="Mình tìm thấy đèn phù hợp.")
    def test_chat_endpoint_returns_ranked_products(self, ask_ai):
        response = self.client.post(
            reverse("chat_ai"),
            data='{"message":"Đèn decor dưới 100k","history":[]}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "Mình tìm thấy đèn phù hợp.")
        self.assertEqual(len(response.json()["products"]), 1)
        ask_ai.assert_called_once()

    def test_chat_endpoint_rejects_malformed_json(self):
        response = self.client.post(
            reverse("chat_ai"),
            data="{",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)

    @patch("AI.views.service.ask_ai", return_value="   ")
    def test_chat_endpoint_never_returns_an_empty_reply(self, ask_ai):
        response = self.client.post(
            reverse("chat_ai"),
            data='{"message":"Xin chào","history":[]}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["reply"].strip())
        self.assertEqual(response.json()["products"], [])
        ask_ai.assert_called_once()
