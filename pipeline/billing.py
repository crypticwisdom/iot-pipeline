import pandas as pd


def compute_hourly_billing(hourly_aggs: pd.DataFrame, rate_card_df: pd.DataFrame) -> pd.DataFrame:
    """
    Derive the billing table from hourly_aggregates.
    One row per (site_id, hour_utc, device_type).
    amount = total_delivered_units × unit_price from rate card.
    """
    print("Computing hourly billing...")

    # Step 1: Group hourly_aggregates by (site_id, hour_utc, device_type)
    # and sum up delivered_units across all devices in that group
    #
    # Example: site-01, 10:00, type_a might have dev-001 and dev-002
    # We add their delivered_units together to get total for that group
    billing = (
        hourly_aggs
        .groupby(["site_id", "hour_utc", "device_type"])
        .agg(
            total_delivered_units=("delivered_units", "sum")
        )
        .reset_index()
    )

    # Step 2: Join with rate card to get unit_price and currency
    # how="left" means keep all billing rows, just add price info alongside
    # This is like a VLOOKUP in Excel — match device_type to get its price
    billing = billing.merge(
        rate_card_df[["device_type", "unit_price", "currency"]],
        on="device_type",
        how="left"
    )

    # Step 3: Calculate amount
    # amount = total_delivered_units × unit_price
    # Note: amount can be negative if total_delivered_units is negative
    # Deliberately NOT clipped: negative net delivery is a real credit, not an error
    billing["amount"] = (
        billing["total_delivered_units"] * billing["unit_price"]
    )

    # Step 4: Drop unit_price column — not part of the billing table's schema
    billing = billing.drop(columns=["unit_price"])

    # Step 5: Apply canonical sort order: (site_id, hour_utc, device_type)
    billing = billing.sort_values(
        by=["site_id", "hour_utc", "device_type"]
    ).reset_index(drop=True)

    print(f"  hourly_billing rows: {len(billing)}")
    return billing
