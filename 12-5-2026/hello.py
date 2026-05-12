#?????? ????? - ????? ?????? - Parent Class
class Car:
    #Encapsulation - ??????????
    def __init__(self,Brand,Model,Year):
        self.__Brand = Brand #Private
        self.__Model = Model #Private
        self.__Year = Year #Private
        #self._Color = Color  #Protected
        # self.Color = Color  #Public

    def getBrand(self):
        return self.__Brand

    def getModel(self):
        return self.__Model

    def setYear(self,Year):
        if 1885 < Year < 2026:
            self.__Year = Year
        else:
            print("Invalid Year")

    def getYear(self):
        return self.__Year

    def info(self):
        print(self.__Brand,self.__Model,self.__Year)

#???????? ????? - ????? ????? - Child class
class Plain(Car):
    def __init__(self,Brand,Model,Year,CC,HP,Gas):
        super().__init__(Brand,Model,Year)
        self.__CC = CC
        self.__HP = HP
        self.__Gas = Gas

    def setCC(self,CC):
        if 500 < CC < 8000:
            self.__CC = CC
        else:
            print("Invalid CC")

    def getCC(self):
        return self.__CC

    def getHP(self):
        return self.__HP

    def setGas(self,Gas):
        if Gas=="Petrol" or Gas=="Diesel":
            self.__Gas = Gas
        else:
            print("Invalid Gas")

    def getGas(self):
        return self.__Gas

    def info(self):
        print(self.getBrand(),self.getModel(),self.getYear(),self.__CC,self.__HP,self.__Gas)


c1 = Plain("BMW","325is",1995,2500,300,"???????")
c1.info
() 