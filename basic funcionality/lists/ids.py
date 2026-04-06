customer_ids = [101, 102, 105, 101, 108, 105, 120, 102, 110]

unique_ids = []


for id in customer_ids:
  if id not in unique_ids:
        unique_ids.append(id)
        

unique_ids.sort()


for ids in unique_ids:
    print(ids)