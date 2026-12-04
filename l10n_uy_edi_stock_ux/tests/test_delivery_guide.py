from odoo import Command
from odoo.addons.l10n_uy_edi_stock.tests.common import TestUyEdiStock
from odoo.tests.common import tagged


@tagged("-at_install", "post_install", "post_install_l10n", "l10n_uy_ux")
class TestDeliveryGuideUx(TestUyEdiStock):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mocked_cfes_path = "l10n_uy_edi_stock_ux/tests/expected_cfes/"

    def test_15_delivery_guide_product_codes(self):
        # TODO 20.0: remove, it is native in Odoo from 20.0 (odoo/enterprise master, https://github.com/odoo/enterprise/pull/129215)
        """La referencia interna y el código de barras se informan en sus propios nodos <CodItem> y NomItem no
        incluye el prefijo de la referencia interna"""
        product = self.env["product.product"].create(
            {
                "name": "Coded delivery product",
                "default_code": "CODE123",
                "barcode": "7730912350032",
            }
        )
        picking = self._create_stock_picking(
            move_ids=[
                Command.create(
                    {
                        "product_id": product.id,
                        "product_uom_qty": 1.0,
                        "product_uom": product.uom_id.id,
                        "location_id": self.stock_location.id,
                        "location_dest_id": self.customer_location.id,
                    }
                )
            ]
        )
        self._validate_and_create_delivery_guide(picking)
        self._check_cfe(picking, "15_delivery_guide_product_codes")

    def test_16_delivery_guide_receptor_is_commercial_partner(self):
        """A delivery to a contact of a company reports the company as receiver, and the delivery address only
        when the contact is a delivery address."""
        contact = self.env["res.partner"].create(
            {"name": "Pablo Contact", "parent_id": self.partner_local.id, "type": "contact"}
        )
        delivery_address = self.env["res.partner"].create(
            {
                "name": "Depósito Norte",
                "parent_id": self.partner_local.id,
                "type": "delivery",
                "street": "Ruta 5 km 30",
                "city": "Canelones",
            }
        )
        receptor = self._create_stock_picking(partner_id=contact.id)._l10n_uy_stock_cfe_A_receptor()
        self.assertEqual(receptor["RznSocRecep"], self.partner_local.name)
        self.assertEqual(receptor["DocRecep"], self.partner_local.vat)
        self.assertEqual(receptor["CiudadRecep"], self.partner_local.city)
        self.assertIsNone(receptor["LugarDestEnt"])

        receptor = self._create_stock_picking(partner_id=delivery_address.id)._l10n_uy_stock_cfe_A_receptor()
        self.assertEqual(receptor["RznSocRecep"], self.partner_local.name)
        self.assertIn("Ruta 5 km 30", receptor["LugarDestEnt"])

    def test_17_delivery_guide_long_product_name(self):
        """NomItem keeps up to 80 chars without splitting a word, cutting also on non-breaking spaces, and the
        rest of the name goes to DscItem before the picking description."""
        name = "Rally Bar Huddle-GRAPHITE-USB-PLUGI-WW-9006-ARGENTINA/CHILE OPEN BOX EXTENDED NAME FOR TESTS"
        product = self.env["product.product"].create({"name": name, "default_code": "960-001509"})
        picking = self._create_stock_picking(
            move_ids=[
                Command.create(
                    {
                        "product_id": product.id,
                        "product_uom_qty": 1.0,
                        "product_uom": product.uom_id.id,
                        "location_id": self.stock_location.id,
                        "location_dest_id": self.customer_location.id,
                    }
                )
            ]
        )
        move_line = picking.move_line_ids
        self.assertGreater(len(name), 80)

        # A description equal to the product name, with or without its code, is not repeated in DscItem
        for default_description in (move_line.display_name, name):
            move_line.description_picking = default_description
            line = picking._l10n_uy_stock_cfe_B_details()[0]
            self.assertLessEqual(len(line["NomItem"]), 80)
            self.assertTrue(name.startswith(line["NomItem"]))
            rest = name[len(line["NomItem"]) :].strip()
            self.assertEqual(line["DscItem"], rest)

        move_line.description_picking = "Préstamo de equipo"
        line = picking._l10n_uy_stock_cfe_B_details()[0]
        self.assertEqual(line["DscItem"], rest + " - Préstamo de equipo")

        split = self.env["stock.picking"]._l10n_uy_edi_split_nom_item
        self.assertEqual(split("A" * 75 + " BBBBBBBBBB"), ("A" * 75, "BBBBBBBBBB"))
        self.assertEqual(split("A" * 90), ("A" * 80, "A" * 10))
        self.assertEqual(split(""), ("-", ""))
