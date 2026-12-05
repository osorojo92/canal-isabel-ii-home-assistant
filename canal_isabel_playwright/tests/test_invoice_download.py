import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock

from playwright.sync_api import Error as PlaywrightError

from invoice_download import INVOICE_PAGE, download_invoice_csv, invoice_export_url

URL = INVOICE_PAGE + "?p_p_id=test&p_p_lifecycle=2&p_p_resource_id=%2FlistadoFacturasConsumo%2Fexport&_test_fileFormat=CSV"
CSV = b"FACTURA,FECHA,IMPORTE,CONSUMO\nTEST-1,01/01/2026,20,10\n"


class InvoiceDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.destination = Path(self.temp.name) / "candidate.csv"
        self.page = MagicMock()
        self.page.url = INVOICE_PAGE
        self.links = self.page.locator.return_value
        self.response = self.page.context.request.get.return_value
        self.response.status = 200
        self.response.headers = {"content-type": "text/csv"}
        self.response.body.return_value = CSV
        self.download = self.page.expect_download.return_value.__enter__.return_value.value
        self.download.save_as.side_effect = lambda name: Path(name).write_bytes(CSV)

    def set_links(self, specifications):
        items = []
        for url, visible in specifications:
            link = Mock()
            link.get_attribute.return_value = url
            link.is_visible.return_value = visible
            items.append(link)
        self.links.count.return_value = len(items)
        self.links.nth.side_effect = lambda index: items[index]
        return items

    def test_visible_link_preferred_over_hidden_last(self):
        visible, hidden = self.set_links([(URL, True), (URL, False)])
        download_invoice_csv(self.page, self.destination)
        visible.click.assert_called_once()
        hidden.click.assert_not_called()
        self.page.context.request.get.assert_not_called()
        self.assertEqual(self.destination.read_bytes(), CSV)

    def test_hidden_link_uses_authenticated_request(self):
        hidden, = self.set_links([(URL, False)])
        download_invoice_csv(self.page, self.destination)
        hidden.click.assert_not_called()
        self.page.context.request.get.assert_called_once()
        args, kwargs = self.page.context.request.get.call_args
        self.assertEqual(args, (URL,))
        self.assertEqual(kwargs["max_redirects"], 0)
        self.assertEqual(kwargs["headers"]["Referer"], INVOICE_PAGE)
        self.assertEqual(self.destination.read_bytes(), CSV)
        self.response.dispose.assert_called_once()

    def test_failed_visible_click_uses_second_visible_link(self):
        first, second = self.set_links([(URL, True), (URL, True)])
        first.click.side_effect = PlaywrightError("timeout")
        download_invoice_csv(self.page, self.destination)
        second.click.assert_called_once()
        self.page.context.request.get.assert_not_called()

    def test_failed_visible_click_falls_back(self):
        visible, = self.set_links([(URL, True)])
        visible.click.side_effect = PlaywrightError("timeout")
        download_invoice_csv(self.page, self.destination)
        self.page.context.request.get.assert_called_once()

    def test_redirect_is_rejected(self):
        self.set_links([(URL, False)])
        self.response.status = 302
        with self.assertRaises(RuntimeError):
            download_invoice_csv(self.page, self.destination)
        self.assertFalse(self.destination.exists())
        self.response.dispose.assert_called_once()

    def test_html_is_rejected(self):
        self.set_links([(URL, False)])
        self.response.headers = {"content-type": "text/html;charset=UTF-8"}
        with self.assertRaises(ValueError):
            download_invoice_csv(self.page, self.destination)
        self.assertFalse(self.destination.exists())

    def test_empty_response_is_rejected(self):
        self.set_links([(URL, False)])
        self.response.body.return_value = b""
        with self.assertRaises(ValueError):
            download_invoice_csv(self.page, self.destination)
        self.assertFalse(self.destination.exists())

    def test_ambiguous_hidden_urls_rejected(self):
        self.set_links([(URL, False), (URL.replace("p_p_id=test", "p_p_id=other"), False)])
        with self.assertRaises(RuntimeError):
            download_invoice_csv(self.page, self.destination)
        self.page.context.request.get.assert_not_called()

    def test_ambiguous_visible_urls_rejected(self):
        self.set_links([(URL, True), (URL.replace("p_p_id=test", "p_p_id=other"), True)])
        with self.assertRaises(RuntimeError):
            download_invoice_csv(self.page, self.destination)
        self.page.context.request.get.assert_not_called()

    def test_login_page_no_request(self):
        self.page.url = INVOICE_PAGE.replace("facturas-y-consumo", "login")
        with self.assertRaises(RuntimeError):
            download_invoice_csv(self.page, self.destination)
        self.page.context.request.get.assert_not_called()

    def test_url_validation(self):
        self.assertEqual(invoice_export_url(URL, INVOICE_PAGE), URL)
        relative = URL.removeprefix("https://oficinavirtual.canaldeisabelsegunda.es")
        self.assertEqual(invoice_export_url(relative, INVOICE_PAGE), URL)
        for url in (None, "https://example.org/export",
                    URL.replace("https:", "http:"),
                    URL.replace("listadoFacturasConsumo", "Telelecturas"),
                    URL.replace("fileFormat=CSV", "fileFormat=XML"),
                    URL + "&_other_fileFormat=CSV",
                    URL.replace("facturas-y-consumo", "consumo")):
            with self.subTest(url=url):
                self.assertIsNone(invoice_export_url(url, INVOICE_PAGE))


if __name__ == "__main__":
    unittest.main()
