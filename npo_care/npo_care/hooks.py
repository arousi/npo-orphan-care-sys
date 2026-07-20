app_name = "npo_care"
app_title = "NPO Care"
app_publisher = "SWE Pioneers"
app_description = "Orphan & family care management (successor of the Kahatayn ODS workbook + mini_db app)"
app_email = "sanad.arousi@gmail.com"
app_license = "Internal NPO use"

# Seeded on `bench migrate` from npo_care/fixtures/*.json
fixtures = [
    {"dt": "Role", "filters": [["role_name", "in",
        ["NPO Manager", "NPO Staff", "NPO Volunteer"]]]},
    {"dt": "Custom Field", "filters": [["dt", "=", "Contact"]]},
    {"dt": "City"},
]
