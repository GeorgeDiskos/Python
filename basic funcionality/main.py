class Book:
    def __init__(self, title, author, year, isbn, category):
        self.title = title
        self.author = author
        self.year = year
        self.isbn = isbn
        self.category = category

    def __str__(self):
        return f"Τίτλος: {self.title}, Συγγραφέας: {self.author}, Έτος: {self.year}, ISBN: {self.isbn}, Κατηγορία: {self.category}"


class Library:
    def __init__(self):
        self.books = []
        self.is_available = []  # True: ελεύθερο, False: δανεισμένο

    def add_book(self, book):
        self.books.append(book)
        self.is_available.append(True)

    def delete_book(self, isbn):
        for i, book in enumerate(self.books):
            if str(book.isbn) == str(isbn):
                del self.books[i]
                del self.is_available[i]
                print("Το βιβλίο διαγράφηκε.")
                return
        print("Δεν βρέθηκε βιβλίο με αυτό το ISBN.")

    def edit_book(self, isbn):
        for i, book in enumerate(self.books):
            if str(book.isbn) == str(isbn):
                print("Τρέχοντα στοιχεία βιβλίου:")
                print(book)
                print("Τι θέλεις να επεξεργαστείς;")
                print("1. Τίτλος")
                print("2. Συγγραφέας")
                print("3. Έτος")
                print("4. ISBN")
                print("5. Κατηγορία")
                choice = input("Επιλογή (1-5): ")
                if choice == "1":
                    book.title = input("Νέος τίτλος: ")
                elif choice == "2":
                    book.author = input("Νέος συγγραφέας: ")
                elif choice == "3":
                    book.year = input("Νέο έτος: ")
                elif choice == "4":
                    new_isbn = input("Νέο ISBN: ")
                    book.isbn = new_isbn
                elif choice == "5":
                    book.category = input("Νέα κατηγορία: ")
                else:
                    print("Μη έγκυρη επιλογή.")
                print("Η επεξεργασία ολοκληρώθηκε.")
                return
        print("Δεν βρέθηκε βιβλίο με αυτό το ISBN.")

    def print_books(self):
        for i, book in enumerate(self.books):
            status = "Ελεύθερο" if self.is_available[i] else "Δανεισμένο"
            print(f"{i+1}. {book} - Κατάσταση: {status}")

    def find_book_by_isbn(self, isbn):
        for i, book in enumerate(self.books):
            if str(book.isbn) == str(isbn):
                status = "Ελεύθερο" if self.is_available[i] else "Δανεισμένο"
                print(f"{book}\nΚατάσταση: {status}")
                return
        print("Δεν βρέθηκε βιβλίο με αυτό το ISBN.")


# Έτοιμη λίστα βιβλίων με ISBN από το 1 σε αύξουσα σειρά
library = Library()
library.add_book(Book("Ο Μικρός Πρίγκιπας", "Αντουάν ντε Σαιντ-Εξυπερύ", 1943, 1, "Λογοτεχνία"))
library.add_book(Book("1984", "Τζορτζ Όργουελ", 1949, 2, "Επιστημονική Φαντασία"))
library.add_book(Book("Η Αλίκη στη Χώρα των Θαυμάτων", "Λιούις Κάρολ", 1865, 3, "Παιδικό"))
library.add_book(Book("Ο Χάρι Πότερ και η Φιλοσοφική Λίθος", "Τζ. Κ. Ρόουλινγκ", 1997, 4, "Φαντασίας"))
library.add_book(Book("Το Ημερολόγιο της Άννας Φρανκ", "Άννα Φρανκ", 1947, 5, "Ιστορικό"))
library.add_book(Book("Ο Γέρος και η Θάλασσα", "Έρνεστ Χέμινγουεϊ", 1952, 6, "Λογοτεχνία"))
library.add_book(Book("Το Όνομα του Ρόδου", "Ουμπέρτο Έκο", 1980, 7, "Μυστηρίου"))
library.add_book(Book("Ο Άρχοντας των Δαχτυλιδιών", "Τζ. Ρ. Ρ. Τόλκιν", 1954, 8, "Φαντασίας"))
library.add_book(Book("Ο Δον Κιχώτης", "Μιγκέλ ντε Θερβάντες", 1605, 9, "Κλασικό"))
library.add_book(Book("Η Μεταμόρφωση", "Φραντς Κάφκα", 1915, 10, "Λογοτεχνία"))

isbn_input = input("Δώσε ISBN βιβλίου (1-10): ")
library.find_book_by_isbn(isbn_input)

def menu():
    while True:
        print("\n--- ΜΕΝΟΥ ΒΙΒΛΙΟΘΗΚΗΣ ---")
        print("1. Προσθήκη βιβλίου")
        print("2. Διαγραφή βιβλίου")
        print("3. Επεξεργασία βιβλίου")
        print("4. Εμφάνιση όλων των βιβλίων")
        print("5. Αναζήτηση βιβλίου με ISBN")
        print("0. Έξοδος")
        choice = input("Επιλογή: ")

        if choice == "1":
            title = input("Τίτλος: ")
            author = input("Συγγραφέας: ")
            year = input("Έτος: ")
            isbn = input("ISBN: ")
            category = input("Κατηγορία: ")
            library.add_book(Book(title, author, year, isbn, category))
            print("Το βιβλίο προστέθηκε.")
        elif choice == "2":
            isbn = input("Δώσε ISBN βιβλίου για διαγραφή: ")
            library.delete_book(isbn)
        elif choice == "3":
            isbn = input("Δώσε ISBN βιβλίου για επεξεργασία: ")
            library.edit_book(isbn)
        elif choice == "4":
            library.print_books()
        elif choice == "5":
            isbn = input("Δώσε ISBN βιβλίου για αναζήτηση: ")
            library.find_book_by_isbn(isbn)
        elif choice == "0":
            print("Έξοδος από το πρόγραμμα.")
            break
        else:
            print("Μη έγκυρη επιλογή.")

menu()