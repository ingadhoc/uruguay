from odoo import Command
from odoo.addons.l10n_uy_edi.tests.common import TestUyEdi
from odoo.tests.common import tagged


@tagged("-at_install", "post_install", "post_install_l10n", "l10n_uy_edi_stock")
class TestUyEdiStock(TestUyEdi):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_uy.l10n_uy_edi_ucfe_env = "demo"
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_uy.id)], limit=1)
        cls.contact = cls.env["res.partner"].create(
            {"name": "Pablo Contact", "parent_id": cls.partner_local.id, "type": "contact"}
        )
        cls.delivery_address = cls.env["res.partner"].create(
            {
                "name": "Depósito Norte",
                "parent_id": cls.partner_local.id,
                "type": "delivery",
                "street": "Ruta 5 km 30",
                "city": "Canelones",
            }
        )

    def _create_delivery(self, partner, product_name):
        product = self.env["product.product"].create({"name": product_name, "is_storable": True})
        picking = self.env["stock.picking"].create(
            {
                "partner_id": partner.id,
                "picking_type_id": self.warehouse.out_type_id.id,
                "location_id": self.warehouse.lot_stock_id.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
                "move_ids": [
                    Command.create(
                        {
                            "name": product.name,
                            "product_id": product.id,
                            "product_uom_qty": 1,
                            "location_id": self.warehouse.lot_stock_id.id,
                            "location_dest_id": self.env.ref("stock.stock_location_customers").id,
                        }
                    )
                ],
            }
        )
        picking.action_confirm()
        picking.move_ids.quantity = 1
        picking.move_ids.picked = True
        picking.button_validate()
        return picking

    def test_receptor_is_commercial_partner(self):
        """A delivery to a contact of a company reports the company as receiver, and the delivery address only
        when the contact is a delivery address."""
        picking = self._create_delivery(self.contact, "Short product")
        receptor = picking._l10n_uy_stock_cfe_A_receptor()
        self.assertEqual(receptor["RznSocRecep"], self.partner_local.name)
        self.assertEqual(receptor["DocRecep"], self.partner_local.vat)
        self.assertEqual(receptor["CiudadRecep"], self.partner_local.city)
        self.assertIsNone(receptor["LugarDestEnt"])

        picking = self._create_delivery(self.delivery_address, "Short product")
        receptor = picking._l10n_uy_stock_cfe_A_receptor()
        self.assertEqual(receptor["RznSocRecep"], self.partner_local.name)
        self.assertIn("Ruta 5 km 30", receptor["LugarDestEnt"])

        picking.l10n_uy_edi_place_of_delivery = "Puerta 3"
        self.assertEqual(picking._l10n_uy_stock_cfe_A_receptor()["LugarDestEnt"], "Puerta 3")

    def test_long_product_name(self):
        """NomItem keeps up to 80 chars without splitting a word, cutting also on non-breaking spaces, and the
        rest of the name goes to DscItem before the picking description."""
        name = "Rally Bar Huddle-GRAPHITE-USB-PLUGI-WW-9006-ARGENTINA/CHILE " + "OPEN BOX EXTENDED NAME"
        picking = self._create_delivery(self.partner_local, name)
        move_line = picking.move_line_ids
        move_line.product_id.default_code = "960-001509"
        move_line.invalidate_recordset(["display_name"])
        display_name = move_line.display_name
        self.assertGreater(len(display_name), 80)

        # A description equal to the product name, with or without its code, is not repeated in DscItem
        for default_description in (display_name, move_line.product_id.name):
            move_line.description_picking = default_description
            line = picking._l10n_uy_stock_cfe_B_details()[0]
            self.assertLessEqual(len(line["NomItem"]), 80)
            self.assertTrue(display_name.startswith(line["NomItem"]))
            rest = display_name[len(line["NomItem"]) :].strip()
            self.assertEqual(line["DscItem"], rest)

        move_line.description_picking = "Préstamo de equipo"
        line = picking._l10n_uy_stock_cfe_B_details()[0]
        self.assertEqual(line["DscItem"], rest + " - Préstamo de equipo")

        split = self.env["stock.picking"]._l10n_uy_edi_split_nom_item
        self.assertEqual(split("A" * 75 + " BBBBBBBBBB"), ("A" * 75, "BBBBBBBBBB"))
        self.assertEqual(split("A" * 90), ("A" * 80, "A" * 10))
        self.assertEqual(split(""), ("-", ""))
