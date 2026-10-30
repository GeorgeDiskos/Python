"""
Κατεβάζει όλα τα σχέδια της εθνικής όψης των κερμάτων των 50 λεπτών, από όλες τις χώρες,
από τη σελίδα της ΕΚΤ:
https://www.ecb.europa.eu/euro/coins/50cents/html/index.en.html

Χώρες με περισσότερες από μία σειρές κερμάτων (π.χ. Βέλγιο, Ισπανία, Μονακό, Βατικανό)
κατεβαίνουν με όλα τους τα σχέδια.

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

DEFAULT_URL = "https://www.ecb.europa.eu/euro/coins/50cents/html/index.en.html"
OUTPUT_DIR = "euro_coins_images"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) euro-coins-scraper/1.0"}
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")

# Κρατάμε ΜΟΝΟ αρχεία που στο όνομά τους λένε "50cent" / "50cents" / "50_cent" / "50-cent"
DENOMINATION_RE = re.compile(r"(?<!\d)50[_-]?cents?", re.IGNORECASE)
DENOMINATION_LABEL = "50cent"

# Φάκελοι/λέξεις που ΔΕΝ είναι εθνικές όψεις (κοινή όψη, σημαίες, εικονίδια, φόντο κ.λπ.)
EXCLUDE_PATTERNS = re.compile(r"(common|flag|icon|logo|favicon|coin_bg)", re.IGNORECASE)

DELAY_SECONDS = 0.2  # μικρή παύση ανάμεσα στα αιτήματα, για να μη φορτώνουμε τον server
MAX_ATTEMPTS = 4     # προσπάθειες ανά εικόνα (ο server της ΕΚΤ κόβει πού και πού τη σύνδεση)
RETRY_WAIT_SECONDS = 2  # αναμονή πριν από κάθε νέα προσπάθεια (διπλασιάζεται κάθε φορά)


def fetch_page(session, url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.text


def is_coin_image(url):
    path = urlparse(url).path
    filename = os.path.basename(path)
    return (
        path.lower().endswith(IMAGE_EXTENSIONS)
        and DENOMINATION_RE.search(filename) is not None
        and not EXCLUDE_PATTERNS.search(filename)
    )


def best_image_url(img):
    """Η μεγαλύτερη διαθέσιμη εκδοχή της εικόνας: link σε εικόνα > srcset > data-src > src."""
    link = img.find_parent("a")
    if link and link.get("href", "").lower().endswith(IMAGE_EXTENSIONS):
        return link["href"]
    if img.get("srcset"):
        # το τελευταίο στοιχείο του srcset είναι συνήθως το μεγαλύτερο
        return img["srcset"].split(",")[-1].strip().split(" ")[0]
    return img.get("data-src") or img.get("src")


def find_coin_title(img):
    """Ο τίτλος του κέρματος: το <h3> του ίδιου 'box' (στην ΕΚΤ είναι το όνομα της χώρας)."""
    box = img.find_parent("div", class_="box")
    heading = box.find(["h2", "h3", "h4"]) if box else None
    if heading:
        return heading.get_text(strip=True)
    return img.get("alt", "").strip()


def find_coin_images(html, base_url):
    """Επιστρέφει λίστα από (URL εικόνας, τίτλος κέρματος), χωρίς διπλότυπα, με τη σειρά της σελίδας."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for img in soup.find_all("img"):
        src = best_image_url(img)
        if not src:
            continue
        absolute = urljoin(base_url, src.strip())
        if is_coin_image(absolute) and absolute not in found:
            found[absolute] = find_coin_title(img)
    return list(found.items())


def make_filename(url, title, used_names):
    """
    Καθαρό, μοναδικό όνομα αρχείου από τον τίτλο + τη σειρά/έτος του URL, π.χ.
    Belgium_50cent_2008.jpg -> Belgium_50cent_2008.jpg, Vatican_50cent_SedeVacante.jpg -> Vatican_City_50cent_SedeVacante.jpg
    """
    stem, ext = os.path.splitext(unquote(os.path.basename(urlparse(url).path)))
    ext = ext.lower() if ext.lower() in IMAGE_EXTENSIONS else ".jpg"

    if title:
        # ό,τι μένει από το όνομα του URL εκτός από τη χώρα και την αξία (π.χ. έτος ή "SedeVacante")
        title_words = {w.lower() for w in re.findall(r"\w+", title)}
        extras = [
            part for part in re.split(r"[_\-\s]+", DENOMINATION_RE.sub(" ", stem))
            if part and part.lower() not in title_words and part.lower() != title.replace(" ", "").lower()
        ]
        stem = "_".join([title, DENOMINATION_LABEL, *extras])

    stem = re.sub(r"[^\w\-]+", "_", stem).strip("_") or "coin"

    filename = f"{stem}{ext}"
    counter = 2
    while filename.lower() in used_names:
        filename = f"{stem}_{counter}{ext}"
        counter += 1
    used_names.add(filename.lower())
    return filename


class IncompleteDownload(Exception):
    pass


def download_image(session, url, path):
    """Κατεβάζει μία εικόνα σε προσωρινό αρχείο .part και τη μετονομάζει μόνο αν κατέβηκε ολόκληρη."""
    tmp_path = path + ".part"
    try:
        with session.get(url, timeout=30, stream=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                raise ValueError(f"δεν είναι εικόνα (Content-Type: {content_type or 'άγνωστο'})")

            written = 0
            with open(tmp_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
                    written += len(chunk)

            expected = response.headers.get("Content-Length")
            if expected and expected.isdigit() and written != int(expected):
                raise IncompleteDownload(f"κατέβηκαν {written} από {expected} bytes")

        os.replace(tmp_path, path)
    finally:
        # δεν αφήνουμε μισοτελειωμένα αρχεία .part στον φάκελο
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def is_retryable(error):
    """Αξίζει νέα προσπάθεια για κομμένες συνδέσεις/timeouts/5xx, όχι για 404 ή μη-εικόνες."""
    if isinstance(error, requests.HTTPError):
        return error.response is not None and error.response.status_code >= 500
    return isinstance(error, (requests.RequestException, IncompleteDownload))


def download_with_retries(session, url, path):
    wait = RETRY_WAIT_SECONDS
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            download_image(session, url, path)
            return
        except Exception as e:
            if attempt == MAX_ATTEMPTS or not is_retryable(e):
                raise
            print(f"    [RETRY {attempt}/{MAX_ATTEMPTS - 1}] {e} - νέα προσπάθεια σε {wait} δευτ.")
            time.sleep(wait)
            wait *= 2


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
    countries = len({title for _, title in coins})
    print(f"Βρέθηκαν {total} σχέδια κερμάτων 50 λεπτών από {countries} χώρες.\n")
    if not total:
        print("Δεν βρέθηκαν εικόνες 50 λεπτών. Ίσως η σελίδα έχει άλλη δομή ή φορτώνει το "
              "περιεχόμενο με JavaScript (τότε χρειάζεται Playwright/Selenium).")
        return

    # μισοτελειωμένα αρχεία από προηγούμενη εκτέλεση που διακόπηκε
    for leftover in os.listdir(OUTPUT_DIR):
        if leftover.endswith(".part"):
            os.remove(os.path.join(OUTPUT_DIR, leftover))
            print(f"Διαγράφηκε το μισοτελειωμένο αρχείο {leftover}")

    used_names = set()
    downloaded = skipped = 0
    failed_files = []

    for index, (url, title) in enumerate(coins, start=1):
        filename = make_filename(url, title, used_names)
        path = os.path.join(OUTPUT_DIR, filename)

        if os.path.exists(path) and os.path.getsize(path) > 0:
            print(f"[{index}/{total}] Skipping {filename} (υπάρχει ήδη)")
            skipped += 1
            continue

        print(f"[{index}/{total}] Downloading {filename}...")
        try:
            download_with_retries(session, url, path)
            downloaded += 1
        except (requests.RequestException, IncompleteDownload, ValueError, OSError) as e:
            print(f"    [ERROR] {url}: {e}")
            failed_files.append(filename)
        time.sleep(DELAY_SECONDS)

    print(f"\nΤέλος! Κατέβηκαν: {downloaded}, παραλείφθηκαν: {skipped}, αποτυχίες: {len(failed_files)}")
    if failed_files:
        print(f"Δεν κατέβηκαν: {', '.join(failed_files)}")
        print("Τρέξε ξανά το script για να κατεβούν μόνο αυτά που λείπουν.")
    print(f"Οι εικόνες βρίσκονται στον φάκελο: {os.path.abspath(OUTPUT_DIR)}")


if __name__ == "__main__":
    main()
