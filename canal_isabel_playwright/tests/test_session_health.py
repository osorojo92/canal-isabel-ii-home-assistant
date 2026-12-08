import unittest
from unittest.mock import Mock

from auto_login import is_canal_url, is_private_url, page_requires_login


class SessionHealthTests(unittest.TestCase):
    def test_private_url_exact_origin(self):
        self.assertTrue(is_private_url("https://oficinavirtual.canaldeisabelsegunda.es/group/ovir/consumo"))
        for url in ("https://other.example/group/ovir/consumo",
                    "https://oficinavirtual.canaldeisabelsegunda.es.evil.example/group/ovir/consumo",
                    "https://oficinavirtual.canaldeisabelsegunda.es/login",
                    "https://oficinavirtual.canaldeisabelsegunda.es/group/ovir/login",
                    "http://oficinavirtual.canaldeisabelsegunda.es/group/ovir/consumo"):
            with self.subTest(url=url):
                self.assertFalse(is_private_url(url))

    def test_login_redirect(self):
        page = Mock(url="https://oficinavirtual.canaldeisabelsegunda.es/login")
        self.assertTrue(page_requires_login(page))

    def test_other_origin_no_credentials(self):
        page = Mock(url="https://other.example/login")
        self.assertFalse(page_requires_login(page))
        page.locator.assert_not_called()

    def test_unknown_page_is_not_login(self):
        page = Mock(url="https://oficinavirtual.canaldeisabelsegunda.es/error")
        page.locator.return_value.count.return_value = 0
        self.assertFalse(page_requires_login(page))

    def test_visible_password_is_login(self):
        page = Mock(url="https://oficinavirtual.canaldeisabelsegunda.es/")
        field = page.locator.return_value
        field.count.return_value = 1
        field.nth.return_value.is_visible.return_value = True
        self.assertTrue(page_requires_login(page))

    def test_hidden_password_not_login(self):
        page = Mock(url="https://oficinavirtual.canaldeisabelsegunda.es/")
        field = page.locator.return_value
        field.count.return_value = 1
        field.nth.return_value.is_visible.return_value = False
        self.assertFalse(page_requires_login(page))


if __name__ == "__main__":
    unittest.main()
