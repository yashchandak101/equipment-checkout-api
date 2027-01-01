"""India's states and territories, and the codes that GST numbers start with."""

from django.db import models


class State(models.TextChoices):
    JAMMU_AND_KASHMIR = "JK", "Jammu and Kashmir"
    HIMACHAL_PRADESH = "HP", "Himachal Pradesh"
    PUNJAB = "PB", "Punjab"
    CHANDIGARH = "CH", "Chandigarh"
    UTTARAKHAND = "UK", "Uttarakhand"
    HARYANA = "HR", "Haryana"
    DELHI = "DL", "Delhi"
    RAJASTHAN = "RJ", "Rajasthan"
    UTTAR_PRADESH = "UP", "Uttar Pradesh"
    BIHAR = "BR", "Bihar"
    SIKKIM = "SK", "Sikkim"
    ARUNACHAL_PRADESH = "AR", "Arunachal Pradesh"
    NAGALAND = "NL", "Nagaland"
    MANIPUR = "MN", "Manipur"
    MIZORAM = "MZ", "Mizoram"
    TRIPURA = "TR", "Tripura"
    MEGHALAYA = "ML", "Meghalaya"
    ASSAM = "AS", "Assam"
    WEST_BENGAL = "WB", "West Bengal"
    JHARKHAND = "JH", "Jharkhand"
    ODISHA = "OD", "Odisha"
    CHHATTISGARH = "CG", "Chhattisgarh"
    MADHYA_PRADESH = "MP", "Madhya Pradesh"
    GUJARAT = "GJ", "Gujarat"
    DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU = "DH", "Dadra and Nagar Haveli and Daman and Diu"
    MAHARASHTRA = "MH", "Maharashtra"
    KARNATAKA = "KA", "Karnataka"
    GOA = "GA", "Goa"
    LAKSHADWEEP = "LD", "Lakshadweep"
    KERALA = "KL", "Kerala"
    TAMIL_NADU = "TN", "Tamil Nadu"
    PUDUCHERRY = "PY", "Puducherry"
    ANDAMAN_AND_NICOBAR_ISLANDS = "AN", "Andaman and Nicobar Islands"
    TELANGANA = "TS", "Telangana"
    ANDHRA_PRADESH = "AP", "Andhra Pradesh"
    LADAKH = "LA", "Ladakh"


GST_CODES = {
    State.JAMMU_AND_KASHMIR: "01",
    State.HIMACHAL_PRADESH: "02",
    State.PUNJAB: "03",
    State.CHANDIGARH: "04",
    State.UTTARAKHAND: "05",
    State.HARYANA: "06",
    State.DELHI: "07",
    State.RAJASTHAN: "08",
    State.UTTAR_PRADESH: "09",
    State.BIHAR: "10",
    State.SIKKIM: "11",
    State.ARUNACHAL_PRADESH: "12",
    State.NAGALAND: "13",
    State.MANIPUR: "14",
    State.MIZORAM: "15",
    State.TRIPURA: "16",
    State.MEGHALAYA: "17",
    State.ASSAM: "18",
    State.WEST_BENGAL: "19",
    State.JHARKHAND: "20",
    State.ODISHA: "21",
    State.CHHATTISGARH: "22",
    State.MADHYA_PRADESH: "23",
    State.GUJARAT: "24",
    State.DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU: "26",
    State.MAHARASHTRA: "27",
    State.KARNATAKA: "29",
    State.GOA: "30",
    State.LAKSHADWEEP: "31",
    State.KERALA: "32",
    State.TAMIL_NADU: "33",
    State.PUDUCHERRY: "34",
    State.ANDAMAN_AND_NICOBAR_ISLANDS: "35",
    State.TELANGANA: "36",
    State.ANDHRA_PRADESH: "37",
    State.LADAKH: "38",
}


def place_of_supply(state: str) -> str:
    """Such as "23-Madhya Pradesh", as the government writes it."""
    found = State(state)
    return f"{GST_CODES[found]}-{found.label}"
