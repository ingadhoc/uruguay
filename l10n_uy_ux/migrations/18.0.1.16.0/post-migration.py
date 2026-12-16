import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Flag the CFEs left in error by a connection failure before connection_error existed, so the cron and the
    "Update DGI Status" button can query them again instead of leaving them stuck.

    Only invoices that already got their CFE number: the send went through and what failed was a later status
    query. If the send itself was cut, the number, XML and PDF were never stored and a recovered state would not
    bring them back, so those keep the previous behavior."""
    cr.execute(
        r"""
        UPDATE l10n_uy_edi_document doc
           SET connection_error = TRUE
          FROM account_move move
         WHERE move.l10n_uy_edi_document_id = doc.id
           AND move.state = 'posted'
           AND move.move_type IN ('out_invoice', 'out_refund')
           AND move.name NOT LIKE '* %'
           AND doc.state = 'error'
           AND doc.uuid IS NOT NULL
           AND doc.connection_error IS NOT TRUE
           AND doc.message ~ 'Uruware: \w*(ConnectionError|Timeout|HTTPError|SSLError|ProxyError)\('
        RETURNING doc.id
        """
    )
    doc_ids = [row[0] for row in cr.fetchall()]
    _logger.info("Flagged %s UY EDI documents with a connection error: %s", len(doc_ids), doc_ids)
