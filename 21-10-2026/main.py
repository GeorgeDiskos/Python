class account:
    
    def __init__(self,balance,owner):
        self.__balance = balance
        self.__owner = owner
            
    def getBalance(self):
        return self.__balance

    def getOwner(self):
        return self.__owner

    def setBalance(self, value):
        self.__balance = value

    def setOwner(self, value):
        self.__owner = value

    def Withdraw(self,value):
        if self.__balance >= value:
            print(f"the new balnce is {self.__balance - value}")
            self.__balance -= value
        else:
            print(f"not enought balance")

    def Deposit(self,value):
        self.__balance += value
        print(f"new balance:{self.__balance}")


if __name__ == "__main__":

    account1 = account(130,"george")

    account1.Withdraw(10)
    account1.Deposit(50)

   

      