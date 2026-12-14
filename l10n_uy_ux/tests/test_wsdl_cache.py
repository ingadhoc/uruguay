import unittest
from unittest.mock import patch

from odoo.addons.l10n_uy_edi.tests import common
from odoo.addons.l10n_uy_ux.models.l10n_uy_edi_document import FAST_UCFE_FLAG
from odoo.tests import tagged
from odoo.tools import file_open
from odoo.tools.zeep import Transport


@tagged("-at_install", "post_install", "post_install_l10n")
class TestWsdlCache(common.TestUyEdi):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            from odoo.addons.saas_client.feature_flag import flag  # noqa: F401
        except ImportError as error:
            raise unittest.SkipTest("saas_client.feature_flag is not available") from error
        cls.env["ir.config_parameter"].sudo().set_bool(f"saas_feature.{FAST_UCFE_FLAG}", True)
        cls.company_uy.write(
            {
                "l10n_uy_edi_ucfe_env": "testing",
                "l10n_uy_edi_ucfe_password": "password_xxx",
                "l10n_uy_edi_ucfe_commerce_code": "commerce_xxx",
                "l10n_uy_edi_ucfe_terminal_code": "terminal_xxx",
            }
        )
        cls.edi_doc = cls.env["l10n_uy_edi.document"]
        cls.url = cls.edi_doc._get_ws_url("inbox", cls.company_uy) + "?wsdl"
        with file_open("l10n_uy_ux/tests/data/ucfe_inbox.wsdl", "rb") as wsdl_file:
            cls.wsdl_content = wsdl_file.read()

    def setUp(self):
        super().setUp()
        # the zeep cache lives in the ORM cache, which is not rolled back between tests
        zeep_cache = self.company_uy._get_zeep_cache__()
        zeep_cache.clear()
        self.addCleanup(zeep_cache.clear)

    def _patch_wsdl_download(self, content):
        return patch.object(Transport, "_load_remote_data", autospec=True, return_value=content)

    def _patch_fields_get(self):
        company_model = type(self.company_uy)
        return patch.object(company_model, "fields_get", autospec=True, side_effect=company_model.fields_get)

    def test_wsdl_downloaded_once(self):
        """Only the first client downloads the WSDL, the next ones take it from the company cache"""
        with self._patch_wsdl_download(self.wsdl_content) as load_remote_data:
            self.edi_doc._ucfe_get_client(self.company_uy, self.url)
            self.edi_doc._ucfe_get_client(self.company_uy, self.url)

        self.assertEqual([call.args[1] for call in load_remote_data.call_args_list], [self.url])

    def test_invalid_imported_xsd_not_cached(self):
        """An invalid XSD imported by the WSDL is not kept in the cache either"""
        xsd_url = self.url.replace("?wsdl", "?xsd=xsd0")
        wsdl_content = self.wsdl_content.replace(
            b'<xs:schema elementFormDefault="qualified" targetNamespace="http://tempuri.org/">\n',
            b'<xs:schema elementFormDefault="qualified" targetNamespace="http://tempuri.org/">\n'
            b'      <xs:import namespace="http://tempuri.org/xsd0" schemaLocation="%s"/>\n' % xsd_url.encode(),
            1,
        )
        self.assertIn(xsd_url.encode(), wsdl_content)
        contents = {self.url: wsdl_content, xsd_url: b"Service under maintenance"}
        with (
            patch.object(Transport, "_load_remote_data", autospec=True, side_effect=lambda _self, url: contents[url]),
            self.assertRaises(Exception),
        ):
            self.edi_doc._ucfe_get_client(self.company_uy, self.url)

        self.assertFalse(self.company_uy._get_zeep_cache__())

    def test_invalid_wsdl_not_cached(self):
        """An invalid WSDL (e.g. a maintenance page with HTTP 200) is not kept in the cache"""
        with self._patch_wsdl_download(b"Service under maintenance"), self.assertRaises(Exception):
            self.edi_doc._ucfe_get_client(self.company_uy, self.url)

        self.assertNotIn(self.url, self.company_uy._get_zeep_cache__())

    def test_connection_check_skips_fields_get(self):
        """With complete UCFE data the check does not describe every company field, also when the terminal comes
        from the point of invoicing; with missing data it still reports what is missing"""
        with self._patch_fields_get() as fields_get:
            self.assertFalse(self.edi_doc._is_connection_info_incomplete(self.company_uy))
            fields_get.assert_not_called()

            self.company_uy.l10n_uy_edi_ucfe_terminal_code = False
            self.assertFalse(self.edi_doc._is_connection_info_incomplete(self.company_uy, terminal_code="pos_xxx"))
            fields_get.assert_not_called()

            self.assertTrue(self.edi_doc._is_connection_info_incomplete(self.company_uy))
            fields_get.assert_called()

    def test_flag_off_keeps_upstream_calls(self):
        """With the flag off, each call builds its own upstream client and the check describes every company
        field, as before"""
        self.env["ir.config_parameter"].sudo().set_bool(f"saas_feature.{FAST_UCFE_FLAG}", False)
        edi_model = type(self.edi_doc)
        with (
            patch("odoo.addons.l10n_uy_edi.models.l10n_uy_edi_document.Client") as upstream_client,
            patch.object(edi_model, "_ucfe_get_client", autospec=True) as get_client,
            patch.object(edi_model, "_process_response", autospec=True, return_value={}),
            self._patch_fields_get() as fields_get,
        ):
            self.edi_doc._ucfe_ws_call(self.company_uy, "inbox", "Invoke", {})
            self.edi_doc._ucfe_ws_call(self.company_uy, "inbox", "Invoke", {})

        self.assertEqual(upstream_client.call_count, 2)
        get_client.assert_not_called()
        fields_get.assert_called()
