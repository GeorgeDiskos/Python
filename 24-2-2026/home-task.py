#σπιτι να διαβαζω κΙ Ν προστηθεντε 2 αριθμοι ακεραιοι
#μια if οπου θα γινεται ελεγχος αν το αποτελεσμα ειναι πανω απο 5 και να εμφανιζεται καταλληλο μηνυμα


var1 = int(input("Give the First variable: "))
var2 = int(input("Give the second variable: "))

result = var1 + var2

if result > 5:
    print("Result",result,"is Greater than 5")
elif result < 5 :
    print("Result",result,"is smaller than 5")
else:
    print("Result is 5")

