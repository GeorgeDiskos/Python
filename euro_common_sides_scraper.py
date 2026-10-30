"""
Κατεβάζει όλα τα σχέδια της εθνικής όψης των κερμάτων των 5, 2 και 1 λεπτού, από όλες τις χώρες,
από τις σελίδες της ΕΚΤ, π.χ.:
https://www.ecb.europa.eu/euro/coins/5cents/html/index.en.html

Κάθε αξία αποθηκεύεται σε δικό της φάκελο:
    euro_coins_images/5cent/   euro_coins_images/2cent/   euro_coins_images/1cent/

Χώρες με περισσότερες από μία σειρές κερμάτων (π.χ. Βέλγιο, Ισπανία, Μονακό, Βατικανό)
κατεβαίνουν με όλα τους τα σχέδια.

Εγκατάσταση:
    pip install requests beautifulsoup4

Χρήση:
    python euro_common_sides_scraper.py                 # 5, 2 και 1 λεπτό (COIN_VALUES)
    python euro_common_sides_scraper.py 10 20 50        # όποιες αξίες σε λεπτά δοθούν (1, 2, 5, 10, 20, 50)
"""

import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup

COIN_VALUES = [5, 2, 1]  # οι αξίες σε λεπτά που κατεβαίνουν αν δεν δοθούν στη γραμμή εντολών
VALID_VALUES = (1, 2, 5, 10, 20, 50)

OUTPUT_DIR = "euro_coins_images"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) euro-coins-scraper/1.0"}
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif")

# Φάκελοι/λέξεις που ΔΕΝ είναι εθνικές όψεις (κοινή όψη, σημαίες, εικονίδια, φόντο κ.λπ.)
EXCLUDE_PATTERNS = re.compile(r"(common|flag|icon|logo|favicon|coin_bg)", re.IGNORECASE)

DELAY_SECONDS = 0.2  # μικρή παύση ανάμεσα στα αιτήματα, για να μη φορτώνουμε τον server
MAX_ATTEMPTS = 4     # προσπάθειες ανά εικόνα (ο server της ΕΚΤ κόβει πού και πού τη σύνδεση)
RETRY_WAIT_SECONDS = 2  # αναμονή πριν από κάθε νέα προσπάθεια (διπλασιάζεται κάθε φορά)


def page_url_for(cents):
    # η ΕΚΤ γράφει "1cent" για το 1 λεπτό και "Ncents" για τα υπόλοιπα
    return f"https://www.ecb.europa.eu/euro/coins/{cents}cent{'' if cents == 1 else 's'}/html/index.en.html"


def denomination_re(cents):
    # π.χ. "5cent" / "5cents" / "5_cent" / "5-cent", αλλά όχι "50cent" ή "15cent"
    return re.compile(rf"(?<!\d){cents}[_-]?cents?", re.IGNORECASE)


def fetch_page(session, url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.text


def is_coin_image(url, value_re):
    path = urlparse(url).path
    filename = os.path.basename(path)
    return (
        path.lower().endswith(IMAGE_EXTENSIONS)
        and value_re.search(filename) is not None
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


def find_coin_images(html, base_url, value_re):
    """Επιστρέφει λίστα από (URL εικόνας, τίτλος κέρματος), χωρίς διπλότυπα, με τη σειρά της σελίδας."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for img in soup.find_all("img"):
        src = best_image_url(img)
        if not src:
            continue
        absolute = urljoin(base_url, src.strip())
        if is_coin_image(absolute, value_re) and absolute not in found:
            found[absolute] = find_coin_title(img)
    return list(found.items())


def make_filename(url, title, cents, value_re, used_names):
    """
    Καθαρό, μοναδικό όνομα αρχείου από τον τίτλο + τη σειρά/έτος του URL, π.χ.
    Belgium_5cent_2008.jpg -> Belgium_5cent_2008.jpg, Vatican_5cent_SedeVacante.jpg -> Vatican_City_5cent_SedeVacante.jpg
    """
    stem, ext = os.path.splitext(unquote(os.path.basename(urlparse(url).path)))
    ext = ext.lower() if ext.lower() in IMAGE_EXTENSIONS else ".jpg"

    if title:
        # ό,τι μένει από το όνομα του URL εκτός από τη χώρα και την αξία (π.χ. έτος ή "SedeVacante")
        title_words = {w.lower() for w in re.findall(r"\w+", title)}
        extras = [
            part for part in re.split(r"[_\-\s]+", value_re.sub(" ", stem))
            if part and part.lower() not in title_words and part.lower() != title.replace(" ", "").lower()
        ]
        stem = "_".join([title, f"{cents}cent", *extras])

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


def download_denomination(session, cents):
    """Κατεβάζει όλα τα σχέδια μίας αξίας στον φάκελο euro_coins_images/<αξία>cent. Επιστρέφει τα αρχεία που απέτυχαν."""
    page_url = page_url_for(cents)
    value_re = denomination_re(cents)
    output_dir = os.path.join(OUTPUT_DIR, f"{cents}cent")
    os.makedirs(output_dir, exist_ok=True)

    print(f"\n===== {cents} λεπτ{'ό' if cents == 1 else 'ά'} =====")
    print(f"Fetching page {page_url} ...")
    try:
        html = fetch_page(session, page_url)
    except requests.RequestException as e:
        print(f"[ERROR] Δεν ήταν δυνατή η λήψη της σελίδας: {e}")
        return [f"σελίδα {cents} λεπτών"]

    coins = find_coin_images(html, page_url, value_re)
    total = len(coins)
    countries = len({title for _, title in coins})
    print(f"Βρέθηκαν {total} σχέδια από {countries} χώρες.\n")
    if not total:
        print("Δεν βρέθηκαν εικόνες. Ίσως η σελίδα έχει άλλη δομή ή φορτώνει το "
              "περιεχόμενο με JavaScript (τότε χρειάζεται Playwright/Selenium).")
        return []

    # μισοτελειωμένα αρχεία από προηγούμενη εκτέλεση που διακόπηκε
    for leftover in os.listdir(output_dir):
        if leftover.endswith(".part"):
            os.remove(os.path.join(output_dir, leftover))
            print(f"Διαγράφηκε το μισοτελειωμένο αρχείο {leftover}")

    used_names = set()
    downloaded = skipped = 0
    failed_files = []

    for index, (url, title) in enumerate(coins, start=1):
        filename = make_filename(url, title, cents, value_re, used_names)
        path = os.path.join(output_dir, filename)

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

    print(f"\nΚατέβηκαν: {downloaded}, παραλείφθηκαν: {skipped}, αποτυχίες: {len(failed_files)}")
    print(f"Φάκελος: {os.path.abspath(output_dir)}")
    return failed_files


def main():
    try:
        values = [int(arg) for arg in sys.argv[1:]] or COIN_VALUES
    except ValueError:
        print(f"Δώσε αξίες σε λεπτά, π.χ.: python {os.path.basename(__file__)} 5 2 1")
        sys.exit(1)
    invalid = [v for v in values if v not in VALID_VALUES]
    if invalid:
        print(f"[ERROR] Μη έγκυρες αξίες: {invalid}. Επιτρέπονται: {', '.join(map(str, VALID_VALUES))}")
        sys.exit(1)

    session = requests.Session()
    session.headers.update(HEADERS)

    all_failed = []
    for cents in values:
        all_failed += download_denomination(session, cents)

    print("\n===== Τέλος! =====")
    if all_failed:
        print(f"Δεν κατέβηκαν: {', '.join(all_failed)}")
        print("Τρέξε ξανά το script για να κατεβούν μόνο αυτά που λείπουν.")
    else:
        print("Όλες οι εικόνες κατέβηκαν επιτυχώς.")


if __name__ == "__main__":
    main()
