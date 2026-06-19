import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, date

st.set_page_config(
    page_title="FEFO & Expiry Inventory Management",
    page_icon="📦",
    layout="wide"
)

TODAY = date.today()

st.title("📦 Finished Goods Expiry & FEFO Inventory Management Agent")

st.markdown("""
This application helps supply chain, warehouse, planning, and commercial teams:

- Monitor inventory expiry risk
- Enforce FEFO allocation
- Validate MRSL requirements
- Generate at-risk stock actions
- Create production planning signals
- Track waste and sustainability metrics
""")

# --------------------------------------------------
# SIDEBAR
# --------------------------------------------------

st.sidebar.header("Upload Inventory Data")

uploaded_file = st.sidebar.file_uploader(
    "Upload Inventory Excel/CSV",
    type=["xlsx", "csv"]
)

sample_columns = [
    "product",
    "lot",
    "quantity",
    "unit_cost",
    "manufacture_date",
    "bbe_date",
    "total_shelf_life_days",
    "avg_daily_sales_velocity",
    "warehouse"
]

st.sidebar.info(
"""
Required columns:

product
lot
quantity
unit_cost
manufacture_date
bbe_date
total_shelf_life_days
avg_daily_sales_velocity
warehouse
"""
)

# --------------------------------------------------
# LOAD DATA
# --------------------------------------------------

def load_data(file):

    if file.name.endswith(".csv"):
        df = pd.read_csv(file)
    else:
        df = pd.read_excel(file)

    return df


def classify_shelf_life(percent):

    if percent > 75:
        return "FRESH"

    elif percent > 50:
        return "GOOD"

    elif percent > 25:
        return "MONITOR"

    elif percent > 10:
        return "AT RISK"

    else:
        return "CRITICAL"


if uploaded_file:

    df = load_data(uploaded_file)

    df["bbe_date"] = pd.to_datetime(df["bbe_date"]).dt.date
    df["manufacture_date"] = pd.to_datetime(
        df["manufacture_date"]
    ).dt.date

    # -----------------------------------------
    # STEP 1 INVENTORY STATUS ASSESSMENT
    # -----------------------------------------

    df["RSL_days"] = (
        pd.to_datetime(df["bbe_date"]) -
        pd.Timestamp(TODAY)
    ).dt.days

    df["Shelf_Life_Remaining_%"] = (
        df["RSL_days"] /
        df["total_shelf_life_days"]
    ) * 100

    df["Status"] = df["Shelf_Life_Remaining_%"].apply(
        classify_shelf_life
    )

    df["Days_Cover"] = (
        df["quantity"] /
        df["avg_daily_sales_velocity"]
    ).replace(np.inf, 0)

    df["Risk_Flag"] = np.where(
        df["Days_Cover"] > df["RSL_days"],
        "EXCESS STOCK AT RISK OF EXPIRY",
        "OK"
    )

    df["Excess_Qty"] = np.where(
        df["Risk_Flag"] ==
        "EXCESS STOCK AT RISK OF EXPIRY",
        df["quantity"] -
        (
            df["avg_daily_sales_velocity"]
            * df["RSL_days"]
        ),
        0
    )

    df["Excess_Value"] = (
        df["Excess_Qty"] *
        df["unit_cost"]
    )

    df["Quarantine"] = np.where(
        df["RSL_days"] < 0,
        "QUARANTINE",
        ""
    )

    st.header("STEP 1 — Inventory Health Dashboard")

    c1, c2, c3, c4, c5 = st.columns(5)

    c1.metric(
        "Fresh",
        len(df[df["Status"] == "FRESH"])
    )

    c2.metric(
        "Good",
        len(df[df["Status"] == "GOOD"])
    )

    c3.metric(
        "Monitor",
        len(df[df["Status"] == "MONITOR"])
    )

    c4.metric(
        "At Risk",
        len(df[df["Status"] == "AT RISK"])
    )

    c5.metric(
        "Critical",
        len(df[df["Status"] == "CRITICAL"])
    )

    summary = (
        df.groupby("Status")
        .agg(
            Lots=("lot", "count"),
            Quantity=("quantity", "sum"),
            Value=("Excess_Value", "sum")
        )
        .reset_index()
    )

    st.dataframe(summary, use_container_width=True)

    st.subheader("Detailed Inventory")

    st.dataframe(df, use_container_width=True)

    # -----------------------------------------
    # STEP 2 FEFO PICK LIST
    # -----------------------------------------

    st.header("STEP 2 — FEFO Pick List Generator")

    products = sorted(df["product"].unique())

    selected_product = st.selectbox(
        "Product",
        products
    )

    order_qty = st.number_input(
        "Order Quantity",
        min_value=1,
        value=100
    )

    delivery_date = st.date_input(
        "Delivery Date",
        value=TODAY
    )

    mrsl = st.number_input(
        "Customer MRSL Requirement (Days)",
        min_value=0,
        value=30
    )

    if st.button("Generate FEFO Allocation"):

        lots = df[
            df["product"] ==
            selected_product
        ].copy()

        lots["RSL_at_delivery"] = (
            pd.to_datetime(lots["bbe_date"]) -
            pd.Timestamp(delivery_date)
        ).dt.days

        compliant = lots[
            lots["RSL_at_delivery"] >= mrsl
        ].sort_values("bbe_date")

        if compliant.empty:

            st.error(
                f"""
No stock available meeting MRSL of
{mrsl} days for delivery on
{delivery_date}
"""
            )

        else:

            remaining = order_qty
            allocation = []

            for _, row in compliant.iterrows():

                if remaining <= 0:
                    break

                pick_qty = min(
                    row["quantity"],
                    remaining
                )

                allocation.append(
                    {
                        "Lot": row["lot"],
                        "BBE": row["bbe_date"],
                        "Pick_Qty": pick_qty,
                        "RSL_at_Delivery":
                        row["RSL_at_delivery"]
                    }
                )

                remaining -= pick_qty

            allocation_df = pd.DataFrame(allocation)

            st.success("FEFO Allocation Generated")

            st.dataframe(
                allocation_df,
                use_container_width=True
            )

            if remaining > 0:

                st.warning(
                    f"Shortfall: {remaining}"
                )

    # -----------------------------------------
    # STEP 3 AT RISK STOCK ACTION PLAN
    # -----------------------------------------

    st.header("STEP 3 — At-Risk Stock Action Plan")

    risk_df = df[
        df["Status"].isin(
            ["AT RISK", "CRITICAL"]
        )
    ].copy()

    actions = []

    for _, row in risk_df.iterrows():

        rsl = row["RSL_days"]

        if rsl > 30:

            action = "PROMOTIONAL MARKDOWN"

        elif rsl > 14:

            action = "DEPOT TRANSFER"

        elif rsl > 7:

            action = "DONATION"

        else:

            action = "WRITE-OFF"

        actions.append(action)

    risk_df["Recommended_Action"] = actions

    st.dataframe(
        risk_df[
            [
                "product",
                "lot",
                "quantity",
                "RSL_days",
                "Excess_Value",
                "Recommended_Action"
            ]
        ],
        use_container_width=True
    )

    # -----------------------------------------
    # STEP 4 PRODUCTION SIGNALS
    # -----------------------------------------

    st.header("STEP 4 — Production Planning Signals")

    prod = (
        df.groupby("product")
        .agg(
            Stock=("quantity", "sum"),
            Velocity=(
                "avg_daily_sales_velocity",
                "sum"
            )
        )
        .reset_index()
    )

    prod["Days_Cover"] = (
        prod["Stock"] /
        prod["Velocity"]
    )

    over = prod[
        prod["Days_Cover"] > 28
    ]

    under = prod[
        prod["Days_Cover"] < 7
    ]

    st.subheader(
        "Over Production Warning"
    )

    st.dataframe(
        over,
        use_container_width=True
    )

    st.subheader(
        "Under Production Warning"
    )

    st.dataframe(
        under,
        use_container_width=True
    )

    # -----------------------------------------
    # STEP 5 WASTE REPORTING
    # -----------------------------------------

    st.header("STEP 5 — Waste Reporting")

    write_off = risk_df[
        risk_df["Recommended_Action"]
        == "WRITE-OFF"
    ]

    total_writeoff_qty = (
        write_off["quantity"].sum()
    )

    total_writeoff_value = (
        write_off["Excess_Value"].sum()
    )

    w1, w2 = st.columns(2)

    w1.metric(
        "Write-Off Quantity",
        f"{total_writeoff_qty:,.0f}"
    )

    w2.metric(
        "Write-Off Value",
        f"${total_writeoff_value:,.2f}"
    )

    st.subheader(
        "Waste & Sustainability Summary"
    )

    sustainability = pd.DataFrame(
        {
            "Metric": [
                "Donated Cases",
                "Redistributed Cases",
                "Write-Off Cases"
            ],
            "Value": [
                risk_df[
                    risk_df[
                        "Recommended_Action"
                    ] == "DONATION"
                ]["quantity"].sum(),
                risk_df[
                    risk_df[
                        "Recommended_Action"
                    ] == "DEPOT TRANSFER"
                ]["quantity"].sum(),
                total_writeoff_qty
            ]
        }
    )

    st.dataframe(
        sustainability,
        use_container_width=True
    )

else:

    st.info(
        "Upload inventory file to begin analysis."
    )