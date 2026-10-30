"""
Κατεβάζει τις εικόνες της κοινής (ευρωπαϊκής) όψης των κερμάτων του ευρώ, δηλαδή την πλευρά με τον
αριθμό της αξίας, για όλες τις αξίες από 2 € μέχρι και 1 λεπτό, από τη σελίδα της ΕΚΤ:
https://www.ecb.europa.eu/euro/coins/common/html/index.en.html

Για τα 10 λεπτά έως 2 € υπάρχουν δύο σχέδια: το αρχικό ("old", 1999-2006) και το νέο ("new", από το 2007,
με τον χάρτη ολόκληρης της Ευρώπης). Κατεβαίνουν και τα δύο.

Εγκατάσταση:
    pip install requests beautifulsoup4

Χρήση:
    python euro_common_sides_scraper.py                 # προεπιλεγμένη σελίδα
    python euro_common_sides_scraper.py <URL>           # άλλη σελίδα με παρόμοια δομή
"""

import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup

DEFAULT_URL = "https://www.ecb.europa.eu/euro/coins/common/html/index.en.html"
OUTPUT_DIR = "euro_coins_images"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) euro-coins-scraper/1.0"}
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")

# Αξίες από τη μεγαλύτερη στη μικρότερη, σε λεπτά
DENOMINATIONS = {
    200: "2euro", 100: "1euro", 50: "50cent", 20: "20cent",
    10: "10cent", 5: "5cent", 2: "2cent", 1: "1cent",
}

# π.χ. "common_2euro_800", "newcommon_50cent_800", "1-euro", "20_cents"
VALUE_WITH_UNIT_RE = re.compile(r"(?<!\d)(1|2|5|10|20|50)[_\- ]?(euro|eur|cents?|ct)(?![a-z])", re.IGNORECASE)
# π.χ. "10common", "new10common" (αριθμός χωρίς μονάδα, κολλητά στη λέξη "common")
VALUE_NEXT_TO_COMMON_RE = re.compile(r"(?<!\d)(1|2|5|10|20|50)[_\-]?common|common[_\-]?(1|2|5|10|20|50)(?!\d)", re.IGNORECASE)
NEW_DESIGN_RE = re.compile(r"new", re.IGNORECASE)

DELAY_SECONDS = 0.2  # μικρή παύση ανάμεσα στα αιτήματα, για να μη φορτώνουμε τον server


def fetch_page(session, url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.text


def parse_denomination(filename):
    """Επιστρέφει την αξία σε λεπτά (π.χ. 200 για 2 €) ή None αν το αρχείο δεν είναι κοινή όψη κέρματος."""
    stem = os.path.splitext(filename)[0]
    if "common" not in stem.lower():
        return None

    match = VALUE_WITH_UNIT_RE.search(stem)
    if match:
        value = int(match.group(1))
        return value * 100 if match.group(2).lower().startswith("eur") else value

    match = VALUE_NEXT_TO_COMMON_RE.search(stem)
    if match:
        value = int(match.group(1) or match.group(2))
        # χωρίς μονάδα: 10/20/50 είναι σίγουρα λεπτά, το 1/2/5 είναι αμφίσημο, οπότε το αφήνουμε
        if value >= 10:
            return value
    return None


def best_image_url(img):
    """Η μεγαλύτερη διαθέσιμη εκδοχή της εικόνας: link σε εικόνα > srcset > data-src > src."""
    link = img.find_parent("a")
    if link and link.get("href", "").lower().endswith(IMAGE_EXTENSIONS):
        return link["href"]
    if img.get("srcset"):
        # το τελευταίο στοιχείο του srcset είναι συνήθως το μεγαλύτερο
        return img["srcset"].split(",")[-1].strip().split(" ")[0]
    return img.get("data-src") or img.get("src")


def find_coin_images(html, base_url):
    """
    Επιστρέφει λίστα από (URL, αξία σε λεπτά, νέο σχέδιο;), χωρίς διπλότυπα,
    ταξινομημένη από τα 2 € προς το 1 λεπτό (το παλιό σχέδιο πριν από το νέο).
    """
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for img in soup.find_all("img"):
        src = best_image_url(img)
        if not src:
            continue
        absolute = urljoin(base_url, src.strip())
        filename = unquote(os.path.basename(urlparse(absolute).path))
        if not filename.lower().endswith(IMAGE_EXTENSIONS) or absolute in found:
            continue
        value = parse_denomination(filename)
        if value is not None:
            found[absolute] = (value, bool(NEW_DESIGN_RE.search(filename)))

    coins = [(url, value, is_new) for url, (value, is_new) in found.items()]
    coins.sort(key=lambda coin: (-coin[1], coin[2]))
    return coins


def make_filename(url, value, is_new, has_two_designs, used_names):
    """Καθαρό, μοναδικό όνομα, π.χ. 2euro_common_new.jpg, 10cent_common_old.jpg, 1cent_common.jpg."""
    ext = os.path.splitext(urlparse(url).path)[1].lower()
    ext = ext if ext in IMAGE_EXTENSIONS else ".jpg"

    stem = f"{DENOMINATIONS[value]}_common"
    if has_two_designs:
        stem += "_new" if is_new else "_old"

    filename = f"{stem}{ext}"
    counter = 2
    while filename.lower() in used_names:
        filename = f"{stem}_{counter}{ext}"
        counter += 1
    used_names.add(filename.lower())
    return filename


def download_image(session, url, path):
    response = session.get(url, timeout=30, stream=True)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "")
    if not content_type.startswith("image/"):
        raise ValueError(f"δεν είναι εικόνα (Content-Type: {content_type or 'άγνωστο'})")

    tmp_path = path + ".part"
    with open(tmp_path, "wb") as f:
        for chunk in response.iter_content(chunk_size=8192):
            f.write(chunk)
    os.replace(tmp_path, path)


def main():
    page_url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    session = requests.Session()
    session.headers.update(HEADERS)

    print(f"Fetching page {page_url} ...")
    try:
        html = fetch_page(session, page_url)
    except requests.RequestException as e:
        print(f"[ERROR] Δεν ήταν δυνατή η λήψη της σελίδας: {e}")
        sys.exit(1)

    coins = find_coin_images(html, page_url)
    total = len(coins)
    print(f"Βρέθηκαν {total} εικόνες κοινής όψης.\n")
    if not total:
        print("Δεν βρέθηκαν εικόνες. Ίσως η σελίδα έχει άλλη δομή ή φορτώνει το περιεχόμενο με "
              "JavaScript (τότε χρειάζεται Playwright/Selenium).")
        return

    missing = [DENOMINATIONS[v] for v in DENOMINATIONS if v not in {value for _, value, _ in coins}]
    if missing:
        print(f"[WARNING] Δεν βρέθηκαν εικόνες για: {', '.join(missing)}\n")

    # αξίες με παλιό ΚΑΙ νέο σχέδιο, για να μπει "_old"/"_new" στο όνομα
    designs = {}
    for _, value, is_new in coins:
        designs.setdefault(value, set()).add(is_new)

    used_names = set()
    downloaded = skipped = failed = 0

    for index, (url, value, is_new) in enumerate(coins, start=1):
        filename = make_filename(url, value, is_new, len(designs[value]) > 1, used_names)
        path = os.path.join(OUTPUT_DIR, filename)

        if os.path.exists(path) and os.path.getsize(path) > 0:
            print(f"[{index}/{total}] Skipping {filename} (υπάρχει ήδη)")
            skipped += 1
            continue

        print(f"[{index}/{total}] Downloading {filename}...")
        try:
            download_image(session, url, path)
            downloaded += 1
        except (requests.RequestException, ValueError, OSError) as e:
            print(f"    [ERROR] {url}: {e}")
            failed += 1
        time.sleep(DELAY_SECONDS)

    print(f"\nΤέλος! Κατέβηκαν: {downloaded}, παραλείφθηκαν: {skipped}, αποτυχίες: {failed}")
    print(f"Οι εικόνες βρίσκονται στον φάκελο: {os.path.abspath(OUTPUT_DIR)}")


if __name__ == "__main__":
    main()
