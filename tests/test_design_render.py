import io
import unittest

from PIL import Image

from bot.design import render_heading, render_profile


class PremiumCardRenderTests(unittest.TestCase):
    def test_heading_is_telegram_banner_size_and_supports_cyrillic(self):
        payload = render_heading("НОВЫЙ ОРДЕР", "TWOROG / ТОРГОВАЯ ПЛОЩАДКА")
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.size, (1080, 560))
            self.assertEqual(image.format, "PNG")

    def test_heading_handles_a_long_two_line_russian_title(self):
        payload = render_heading("ПОДТВЕРЖДЕНИЕ И ЗАВЕРШЕНИЕ СДЕЛКИ")
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.size, (1080, 560))
            self.assertEqual(image.mode, "RGB")

    def test_profile_is_4_by_5_and_handles_missing_activity_values(self):
        payload = render_profile(
            user_id=123456,
            name="Тестовый участник",
            username="tworog_user",
            rank="Проверенный продавец",
            orders=128,
            turnover=125000,
            best=45000,
            days=None,
            frame_days=None,
            avatar=None,
            next_name="Профессионал",
            progress=0.65,
            currency="RUB",
            fmt=lambda value: f"{value:,} ₽".replace(",", " "),
        )
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.size, (1080, 1350))
            self.assertEqual(image.format, "PNG")


if __name__ == "__main__":
    unittest.main()
