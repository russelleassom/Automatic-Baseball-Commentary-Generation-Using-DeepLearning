"""Nationality context from birth country. This is where a player was born, NOT race or ethnicity.

Mirrors the 'born outside the U.S.' split MLB reports (Puerto Rico and other territories count as outside the 50 states)."""

REGIONS = {
    "United States": ["USA"],
    "Canada": ["Canada"],
    "Latin America & Caribbean": [
        "Venezuela", "Dominican Republic", "Cuba", "Puerto Rico", "Mexico", "Panama", "Colombia", "Nicaragua",
        "Honduras", "Peru", "Bahamas", "Aruba", "Curacao", "Brazil", "Costa Rica", "Ecuador", "Guatemala", "Haiti",
        "Jamaica", "Trinidad and Tobago", "Virgin Islands", "Argentina", "Chile", "Bolivia", "El Salvador",
        "Cayman Islands", "Bermuda"],
    "Asia": ["Japan", "Republic of Korea", "South Korea", "Taiwan", "China", "Philippines", "Vietnam", "India",
             "Thailand", "Singapore"],
    "Europe": ["Germany", "Italy", "Slovakia", "United Kingdom", "Netherlands", "Lithuania", "Spain", "France",
               "Ireland", "Czech Republic", "Sweden", "Austria", "Russia", "Greece", "Belgium", "Poland"],
    "Oceania": ["Australia", "New Zealand", "Guam"],
    "Africa": ["South Africa", "Nigeria", "Ghana", "Kenya", "Egypt"],
}
_LOOKUP = {c: r for r, cs in REGIONS.items() for c in cs}


def nationality_group(country):
    """Region name for a birth country; 'Unknown' if missing, 'Other' if not in the table (add it to REGIONS)."""
    if country is None or str(country).strip() in ("", "nan", "None"):
        return "Unknown"
    return _LOOKUP.get(str(country).strip(), "Other")


def born_outside_us(country):
    """True for any birth country other than USA (Puerto Rico included, as in MLB's own count); None if unknown."""
    if nationality_group(country) == "Unknown":
        return None
    return str(country).strip() != "USA"
