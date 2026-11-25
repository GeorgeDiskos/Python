import os
import shutil
import sqlite3
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "grades.db")
FILES_DIR = os.path.join(BASE_DIR, "assignments")

COURSES = [
    "Προγραμματισμός",
    "Βάσεις Δεδομένων",
    "Μαθηματικά",
    "Δίκτυα Υπολογιστών",
    "Λειτουργικά Συστήματα",
]

def init_db():
    os.makedirs(FILES_DIR, exist_ok=True)
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS grades (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                student TEXT NOT NULL,
                course  TEXT NOT NULL,
                g1      REAL NOT NULL,
                g2      REAL NOT NULL,
                
                g3      REAL NOT NULL,
                UNIQUE(student, course)
            )""")
        con.execute("""
            CREATE TABLE IF NOT EXISTS assignments (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                student  TEXT NOT NULL,
                course   TEXT NOT NULL,
                filepath TEXT NOT NULL,
                UNIQUE(student, course)
            )""")

def save_grades(student, course, g1, g2, g3):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
            INSERT INTO grades (student, course, g1, g2, g3) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student, course) DO UPDATE SET g1=excluded.g1, g2=excluded.g2, g3=excluded.g3
        """, (student, course, g1, g2, g3))

def get_grades(student=None):
    with sqlite3.connect(DB_PATH) as con:
        if student:
            cur = con.execute(
                "SELECT student, course, g1, g2, g3 FROM grades WHERE student=? ORDER BY course",
                (student,))
        else:
            cur = con.execute(
                "SELECT student, course, g1, g2, g3 FROM grades ORDER BY student, course")
        return cur.fetchall()

def save_assignment(student, course, filepath):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
            INSERT INTO assignments (student, course, filepath) VALUES (?, ?, ?)
            ON CONFLICT(student, course) DO UPDATE SET filepath=excluded.filepath
        """, (student, course, filepath))

def get_assignment(student, course):
    with sqlite3.connect(DB_PATH) as con:
        row = con.execute(
            "SELECT filepath FROM assignments WHERE student=? AND course=?",
            (student, course)).fetchone()
        return row[0] if row else None

def average(g1, g2, g3):
    return round((g1 + g2 + g3) / 3, 2)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Διαχείριση Εργασιών & Βαθμολογιών")
        self.resizable(False, False)

        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="Όνομα φοιτητή:").pack(side="left")
        self.student_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.student_var, width=30).pack(side="left", padx=5)
        ttk.Button(top, text="Φόρτωση βαθμών", command=self.load_student).pack(side="left")

        grid = ttk.LabelFrame(self, text="Βαθμολογίες (0 - 10)", padding=10)
        grid.pack(fill="x", padx=10)
        headers = ["Μάθημα", "Βαθμός 1", "Βαθμός 2", "Βαθμός 3", "Μ.Ο.", "Αποτέλεσμα", "Εργασία (PDF)"]
        for c, h in enumerate(headers):
            ttk.Label(grid, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=c, padx=4, pady=4)

        self.entries = {}
        self.avg_lbls = {}
        self.res_lbls = {}
        for r, course in enumerate(COURSES, start=1):
            ttk.Label(grid, text=course).grid(row=r, column=0, sticky="w", padx=4)
            row_entries = []
            for c in range(3):
                e = ttk.Entry(grid, width=8, justify="center")
                e.grid(row=r, column=c + 1, padx=4, pady=2)
                row_entries.append(e)
            self.entries[course] = row_entries

            self.avg_lbls[course] = ttk.Label(grid, text="-", width=6, anchor="center")
            self.avg_lbls[course].grid(row=r, column=4)
            self.res_lbls[course] = tk.Label(grid, text="-", width=10)
            self.res_lbls[course].grid(row=r, column=5)

            files = ttk.Frame(grid)
            files.grid(row=r, column=6, padx=4)
            ttk.Button(files, text="Ανέβασμα",
                       command=lambda co=course: self.upload_pdf(co)).pack(side="left")
            ttk.Button(files, text="Άνοιγμα",
                       command=lambda co=course: self.open_pdf(co)).pack(side="left")

        btns = ttk.Frame(self, padding=10)
        btns.pack(fill="x")
        ttk.Button(btns, text="Αποθήκευση & Υπολογισμός Μ.Ο.",
                   command=self.save_and_calc).pack(side="left")
        ttk.Button(btns, text="Εμφάνιση όλων των βαθμολογιών",
                   command=self.show_all).pack(side="left", padx=5)
        ttk.Button(btns, text="Καθαρισμός", command=self.clear).pack(side="left")

    def get_student(self):
        name = self.student_var.get().strip()
        if not name:
            messagebox.showwarning("Προσοχή", "Συμπληρώστε το όνομα του φοιτητή.")
            return None
        return name

    def show_result(self, course, g1, g2, g3):
        avg = average(g1, g2, g3)
        self.avg_lbls[course].config(text=f"{avg:.2f}")
        if avg >= 5:
            self.res_lbls[course].config(text="ΕΠΙΤΥΧΙΑ", fg="green")
        else:
            self.res_lbls[course].config(text="ΑΠΟΤΥΧΙΑ", fg="red")
        return avg

    def save_and_calc(self):
        student = self.get_student()
        if not student:
            return

        data = {}
        for course, row in self.entries.items():
            values = []
            for e in row:
                txt = e.get().strip().replace(",", ".")
                try:
                    v = float(txt)
                except ValueError:
                    messagebox.showerror("Σφάλμα", f"Μη έγκυρος βαθμός στο μάθημα «{course}».")
                    e.focus()
                    return
                if not 0 <= v <= 10:
                    messagebox.showerror("Σφάλμα", f"Ο βαθμός πρέπει να είναι 0-10 («{course}»).")
                    e.focus()
                    return
                values.append(v)
            data[course] = values

        lines = []
        for course, (g1, g2, g3) in data.items():
            save_grades(student, course, g1, g2, g3)
            avg = self.show_result(course, g1, g2, g3)
            msg = "Επιτυχία ✔" if avg >= 5 else "Αποτυχία ✘"
            lines.append(f"{course}: Μ.Ο. {avg:.2f} - {msg}")

        messagebox.showinfo("Αποτελέσματα", f"Φοιτητής: {student}\n\n" + "\n".join(lines))

    def load_student(self):
        student = self.get_student()
        if not student:
            return
        rows = get_grades(student)
        if not rows:
            messagebox.showinfo("Πληροφορία", "Δεν βρέθηκαν βαθμολογίες για τον φοιτητή.")
            return
        self.clear(keep_name=True)
        for _, course, g1, g2, g3 in rows:
            if course in self.entries:
                for e, v in zip(self.entries[course], (g1, g2, g3)):
                    e.insert(0, f"{v:g}")
                self.show_result(course, g1, g2, g3)

    def clear(self, keep_name=False):
        if not keep_name:
            self.student_var.set("")
        for course in COURSES:
            for e in self.entries[course]:
                e.delete(0, "end")
            self.avg_lbls[course].config(text="-")
            self.res_lbls[course].config(text="-", fg="black")

    def show_all(self):
        win = tk.Toplevel(self)
        win.title("Όλες οι βαθμολογίες")
        cols = ("student", "course", "g1", "g2", "g3", "avg", "result")
        titles = ("Φοιτητής", "Μάθημα", "Β1", "Β2", "Β3", "Μ.Ο.", "Αποτέλεσμα")
        tree = ttk.Treeview(win, columns=cols, show="headings", height=15)
        for col, t in zip(cols, titles):
            tree.heading(col, text=t)
            tree.column(col, width=150 if col in ("student", "course") else 70, anchor="center")
        tree.tag_configure("pass", foreground="green")
        tree.tag_configure("fail", foreground="red")

        for student, course, g1, g2, g3 in get_grades():
            avg = average(g1, g2, g3)
            ok = avg >= 5
            tree.insert("", "end",
                        values=(student, course, f"{g1:g}", f"{g2:g}", f"{g3:g}",
                                f"{avg:.2f}", "Επιτυχία" if ok else "Αποτυχία"),
                        tags=("pass" if ok else "fail",))

        sb = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        sb.pack(side="left", fill="y", pady=10)

    def upload_pdf(self, course):
        student = self.get_student()
        if not student:
            return
        src = filedialog.askopenfilename(title=f"Επιλογή εργασίας - {course}",
                                         filetypes=[("PDF αρχεία", "*.pdf")])
        if not src:
            return
        if not src.lower().endswith(".pdf"):
            messagebox.showerror("Σφάλμα", "Επιτρέπονται μόνο αρχεία .pdf")
            return
        safe = "".join(ch if ch.isalnum() else "_" for ch in f"{student}_{course}")
        dest = os.path.join(FILES_DIR, safe + ".pdf")
        shutil.copyfile(src, dest)
        save_assignment(student, course, dest)
        messagebox.showinfo("Επιτυχία", f"Η εργασία αποθηκεύτηκε:\n{dest}")

    def open_pdf(self, course):
        student = self.get_student()
        if not student:
            return
        path = get_assignment(student, course)
        if not path or not os.path.exists(path):
            messagebox.showinfo("Πληροφορία", f"Δεν υπάρχει εργασία για «{course}».")
            return
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.run(["open", path])
        else:
            subprocess.run(["xdg-open", path])

if __name__ == "__main__":
    init_db()
    App().mainloop()
