import requests



try:
    city = requests.get("https://geocoding-api.open-meteo.com/v1/search",params={"name":"παρίσι","count":1,"language":"el"},timeout=1)


    data = city.json()
    print(data["results"][0]["name"])
    print(data["results"][0]["population"])
except requests.exceptions.HTTPError as error:
    print("HTTP Error",error.response.status_code)
except requests.exceptions.Timeout:
    print("timeout")
except:
    print("error")

print("end of api")

