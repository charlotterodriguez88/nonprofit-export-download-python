from src.nonprofit_exports import CampaignReport, DonorReceipt, ExportRequest, choose_export, csv_bytes


def test_campaign_report_wins_when_a_request_contains_multiple_nonprofit_concepts():
    request = ExportRequest(
        export_name="monthly",
        receipts=(DonorReceipt("Asha", 2500, "2026-10-01"),),
        campaigns=(CampaignReport("Food drive", 4, 10000),),
    )

    assert choose_export(request) == "campaign-report"
    assert csv_bytes(request).decode() == "campaign,donors,amount_cents\nFood drive,4,10000\n"
