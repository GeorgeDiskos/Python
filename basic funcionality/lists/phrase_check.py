banned_words = ["δωρεάν", "κέρδος", "στοίχημα", "virus"]
user_message = ["γεια", "σου", "έχεις", "δωρεάν", "κέρδος"]

found_spam = []

for word in user_message:
    if word in banned_words:
        found_spam.append(word)

if found_spam:
    print("danger")
else:
    print("Virus Free")