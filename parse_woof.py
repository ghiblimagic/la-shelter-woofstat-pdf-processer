import pdfplumber
import json
import re

SHELTERS = [
    "East Valley",
    "Harbor",
    "North Central",
    "Chesterfield Square",
    "West LA",
    "West Valley"
]

SHELTER_ADDRESSES = {
    "East Valley": "14409 Vanowen St, Van Nuys, CA 91405",
    "Harbor": "957 N Gaffey St, San Pedro, CA 90731",
    "North Central": "3201 Lacy St, Los Angeles, CA 90031",
    "Chesterfield Square": "1850 W 60th St, Los Angeles, CA 90047",
    "West LA": "11361 W Pico Blvd, Los Angeles, CA 90064",
    "West Valley": "20655 Plummer St, Chatsworth, CA 91311"
}


def extract_number(pattern, text):
    match = re.search(pattern, text)
    if match:
        return int(match.group(1).replace(',', ''))
    return 0


  
# Why text extraction failed:

# The PDF has a two-column layout — cats on the bottom left, kittens and dogs on the bottom right side by side. When pdfplumber extracts text it reads left to right, top to bottom, which causes the two columns to get jumbled together into one stream of text. So "Cats Died in Care 2... Kittens Died in Care 1... Dogs Died in Care 2" all runs together in unpredictable ways making regex unreliable.

# Why table extraction works:

# pdfplumber detects the actual table borders drawn in the PDF and extracts each table as a separate structured grid. Those three non-live outcome tables each have their own visible borders so pdfplumber correctly isolates them as Table 9, 10, and 11.

# Why the earlier table attempt failed:

# The first table approach was trying to detect tables by searching for keywords like "Euthanasia" inside the table content — but the tables only contain raw numbers with no labels (the labels like "Died in Care" are outside the table borders as row headers). So the keyword search found nothing.

# Why the final approach works:

# We stopped trying to find tables by content and instead used their position — they're always the last 3 tables on the page. Combined with knowing the row order is always Died in Care → Euthanasia → Missing, we just grab the first number from each row.

# but this means if the layout changes, this approach would break 


# ---------------- NON-LIVE TABLE EXTRACTION ----------------
def extract_nonlive_from_pages(pages):
    def parse_nonlive_table(table):
        if not table or len(table) < 3:
            return {"diedInCare": 0, "euthanasia": 0, "missing": 0}

        def first_num(row):
            for cell in row:
                try:
                    return int(str(cell).replace(',', '').strip())
                except:
                    continue
            return 0

        return {
            "diedInCare": first_num(table[0]),
            "euthanasia": first_num(table[1]),
            "missing": first_num(table[2])
        }

    first_page = pages[0]
    tables = first_page.extract_tables()

    if len(tables) < 3:
        return {
            "cats": parse_nonlive_table(None),
            "kittens": parse_nonlive_table(None),
            "dogs": parse_nonlive_table(None)
        }

    kittens = parse_nonlive_table(tables[-3])
    cats = parse_nonlive_table(tables[-2])
    dogs = parse_nonlive_table(tables[-1])

    return {"cats": cats, "kittens": kittens, "dogs": dogs}

# ---------------- LIVE TABLE EXTRACTION ----------------
def extract_live_from_pages(pages):
    def parse_live_table(table):
        if not table or len(table) < 5:
            return {
                "adoptions": 0,
                "bestFriends": 0,
                "newHope": 0,
                "redeemed": 0,
                "released": 0
            }

        def first_num(row):
            for cell in row:
                try:
                    return int(str(cell).replace(',', '').strip())
                except:
                    continue
            return 0

        return {
            "adoptions": first_num(table[0]),
            "bestFriends": first_num(table[1]),
            "newHope": first_num(table[2]),
            "redeemed": first_num(table[3]),
            "released": first_num(table[4])
        }

    first_page = pages[0]
    tables = first_page.extract_tables()

    if len(tables) < 6:
        return {
            "cats": parse_live_table(None),
            "kittens": parse_live_table(None),
            "dogs": parse_live_table(None)
        }

    # Based on layout order
    cats = parse_live_table(tables[3])
    kittens = parse_live_table(tables[4])
    dogs = parse_live_table(tables[7])

    return {
        "cats": cats,
        "kittens": kittens,
        "dogs": dogs
    }

# ---------------- DEBUG ----------------
def debug_tables(pdf_path):
    with pdfplumber.open(pdf_path) as pdf:
        # Just look at page 4 and 5 (East Valley)
        for i in [3, 4]:
            page = pdf.pages[i]
            tables = page.extract_tables()
            print(f"\n=== PAGE {i+1} ({len(tables)} tables) ===")
            for j, table in enumerate(tables):
                if table:
                    print(f"  Table {j}:")
                    for row in table[:5]:  # first 5 rows only
                        print(f"    {row}")

if __name__ == "__main__":
    debug_tables("WoofStat 2026-01 Jan.pdf")



# ---------------- TEXT PARSING (INTAKE + SAVE RATE ONLY) ----------------

def parse_shelter_text(text):
    # Live intake
    cats = extract_number(r'Cats\s+(\d[\d,]*)\s+\d', text)
    kittens = extract_number(r'Kittens\s+(\d[\d,]*)\s+\d', text)
    dogs = extract_number(r'Dogs\s+(\d[\d,]*)\s+\d', text)

    # Saved animals
    saved_section = re.search(r'Live Intake Minus Non Live Outcomes(.*?)Save Rate', text, re.DOTALL)
    if saved_section:
        section = saved_section.group(1)
        cats_saved = extract_number(r'Cats\s+(\d[\d,]*)', section)
        kittens_saved = extract_number(r'Kittens\s+(\d[\d,]*)', section)
        dogs_saved = extract_number(r'Dogs\s+(\d[\d,]*)', section)
    else:
        cats_saved = kittens_saved = dogs_saved = 0

    # Save rate
    save_rate = None
    save_match = re.search(r'Save Rate.*?Totals\s+([\d.]+)%', text, re.DOTALL)
    if save_match:
       save_rate = float(save_match.group(1))
     
    return (cats, kittens, dogs, cats_saved, kittens_saved, dogs_saved, save_rate)

# ---------------- MAIN PARSER ----------------

def parse_pdf(pdf_path):
    results = []

    with pdfplumber.open(pdf_path) as pdf:
        pages = pdf.pages
        
        # Group pages by shelter
        shelter_page_groups = {}  # shelter_name -> list of pages
        shelter_texts = {}        # shelter_name -> combined text
        current_shelter = None

        for page in pages:
            text = page.extract_text()
            if not text:
                continue

            matched_shelter = None
            for shelter in SHELTERS:
                if shelter in text and "DRAFT" in text:
                    matched_shelter = shelter
                    break

            if matched_shelter and matched_shelter != current_shelter:
                current_shelter = matched_shelter
                shelter_page_groups[current_shelter] = []
                shelter_texts[current_shelter] = ""

            if current_shelter:
                shelter_page_groups[current_shelter].append(page)
                shelter_texts[current_shelter] += "\n" + text

        # Process each shelter
        for shelter_name in SHELTERS:
            if shelter_name not in shelter_texts:
                continue

            text = shelter_texts[shelter_name]
            pages = shelter_page_groups[shelter_name]

            (cats, kittens, dogs,
             cats_saved, kittens_saved, dogs_saved,
             save_rate) = parse_shelter_text(text)

            nonlive = extract_nonlive_from_pages(pages)
            live = extract_live_from_pages(pages)

            results.append({
                "name": shelter_name + " Shelter",
                "address": SHELTER_ADDRESSES[shelter_name],
                "cats": cats,
                "kittens": kittens,
                "dogs": dogs,
                "total": cats + kittens + dogs,
                "catsSaved": cats_saved,
                "kittensSaved": kittens_saved,
                "dogsSaved": dogs_saved,
                "saveRate": save_rate,
                
                "liveOutcomes": {
                    "cats": live["cats"],
                    "kittens": live["kittens"],
                    "dogs": live["dogs"],
                    "totals": {
                        "adoptions": live["cats"]["adoptions"] + live["kittens"]["adoptions"] + live["dogs"]["adoptions"],
                        "bestFriends": live["cats"]["bestFriends"] + live["kittens"]["bestFriends"] + live["dogs"]["bestFriends"],
                        "newHope": live["cats"]["newHope"] + live["kittens"]["newHope"] + live["dogs"]["newHope"],
                        "redeemed": live["cats"]["redeemed"] + live["kittens"]["redeemed"] + live["dogs"]["redeemed"],
                        "released": live["cats"]["released"] + live["kittens"]["released"] + live["dogs"]["released"]
                    }
                },

                "nonLiveOutcomes": {
                    "cats": nonlive["cats"],
                    "kittens": nonlive["kittens"],
                    "dogs": nonlive["dogs"],
                    "totals": {
                        "euthanasia": nonlive["cats"]["euthanasia"] + nonlive["kittens"]["euthanasia"] + nonlive["dogs"]["euthanasia"],
                        "diedInCare": nonlive["cats"]["diedInCare"] + nonlive["kittens"]["diedInCare"] + nonlive["dogs"]["diedInCare"],
                        "missing": nonlive["cats"]["missing"] + nonlive["kittens"]["missing"] + nonlive["dogs"]["missing"]
                    }
                }
            })

    return results

# ---------------- RUN ----------------

if __name__ == "__main__":
    data = parse_pdf("WoofStat 2026-01 Jan.pdf")

    with open("shelters.json", "w") as f:
        json.dump(data, f, indent=2)

    print("Done! Extracted data for", len(data), "shelters")

    for s in data:
        nl = s["nonLiveOutcomes"]
        print(f"{s['name']}: cats euth={nl['cats']['euthanasia']}, kittens euth={nl['kittens']['euthanasia']}, dogs euth={nl['dogs']['euthanasia']}, total={nl['totals']['euthanasia']}")