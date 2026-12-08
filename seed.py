"""Initialize UC Home Help worksheets in a spreadsheet shared with the service account."""
from uuid import UUID, uuid5

from db import (DEMO_COUNTS, DEMO_ID, SHEET_HEADERS, SHEETS_WRITE_LOCK, cached_rows,
                is_demo, open_spreadsheet, timestamp, uncached_rows)


def seed_sheet(spreadsheet):
    with SHEETS_WRITE_LOCK:
        worksheets = {w.title: w for w in spreadsheet.worksheets()}
        if set(worksheets) == {"Sheet1"} and not worksheets["Sheet1"].get_all_values():
            first = worksheets.pop("Sheet1")
            first.update_title("societies")
            worksheets["societies"] = first
        for name, headers in SHEET_HEADERS.items():
            if name not in worksheets:
                worksheets[name] = spreadsheet.add_worksheet(name, rows=1000, cols=len(headers))
            worksheet = worksheets[name]
            existing = worksheet.row_values(1)
            if not existing:
                worksheet.update(range_name="A1", values=[list(headers)], value_input_option="RAW")
            elif existing != list(headers):
                raise ValueError(f"Unexpected columns in the {name} worksheet")
        societies, vouches = worksheets["societies"], worksheets["vouches"]
        demo = next((r for r in uncached_rows(societies) if r["id"] == DEMO_ID or
                     (r["name"].casefold() == "demo residency" and r["pincode"] == "560102")), None)
        if demo is None:
            demo_id = DEMO_ID
            societies.append_row([demo_id, "Demo Residency", "560102", "HSR Layout, Bengaluru",
                                  True, timestamp()], value_input_option="RAW")
            cached_rows.clear(spreadsheet.id, "societies", societies)
        elif is_demo(demo):
            demo_id = demo["id"]
        else:
            return {name: worksheets[name] for name in SHEET_HEADERS}
        existing = {r["category_key"] for r in uncached_rows(vouches)
                    if r["society_id"] == demo_id and r["source"] == "sample"}
        new_rows = [[str(uuid5(UUID(DEMO_ID), category)), demo_id, category, "sample",
                     f"sample-{category}", timestamp(), count]
                    for category, count in DEMO_COUNTS.items() if category not in existing]
        if new_rows:
            vouches.append_rows(new_rows, value_input_option="RAW")
            cached_rows.clear(spreadsheet.id, "vouches", vouches)
        return {name: worksheets[name] for name in SHEET_HEADERS}


if __name__ == "__main__":
    import streamlit as st

    seed_sheet(open_spreadsheet(st.secrets["SHEET_ID"], dict(st.secrets["gcp_service_account"])))
    print("Worksheets and demo data are ready.")
