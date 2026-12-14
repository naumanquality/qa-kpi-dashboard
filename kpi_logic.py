"""
Pure business logic: grading rules, reporting month calculation,
and the hardcoded master department roster.
"""

# ---------- Grading scale ----------
GRADES = {
    3: {
        "label": "Excellent",
        "color": "#27ae60",
        "color_name": "Green",
        "perf": "≥ 95%",
        "action": "Sustain current practices",
    },
    2: {
        "label": "Good",
        "color": "#f1c40f",
        "color_name": "Yellow",
        "perf": "90% – 94.9%",
        "action": "Monitor trends and make minor adjustments to reach Green",
    },
    1: {
        "label": "Satisfactory",
        "color": "#e67e22",
        "color_name": "Amber",
        "perf": "80% – 89.9%",
        "action": "Investigate causes and implement targeted improvements",
    },
    0: {
        "label": "Unsatisfactory",
        "color": "#e74c3c",
        "color_name": "Red",
        "perf": "< 80%",
        "action": "Department initiates a formal CPA plan, reviewed by the Comdt/CO",
    },
}

PENDING_COLOR = "#7f8c8d"
MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def grade_for_date(d):
    """
    Grade purely by day-of-month of the submission date.
    Accepts datetime.date or ISO string 'YYYY-MM-DD'.

    1st–4th  → score 3
    5th–7th  → score 2
    8th–9th  → score 1
    10th or later → score 0
    """
    if isinstance(d, str):
        day = int(d.split("-")[2])
    else:
        day = d.day

    if 1 <= day <= 4:
        score = 3
    elif 5 <= day <= 7:
        score = 2
    elif 8 <= day <= 9:
        score = 1
    else:
        score = 0

    g = GRADES[score]
    return {
        "score": score,
        "label": g["label"],
        "color": g["color"],
        "band":  g["perf"],
        "action": g["action"],
    }


def reporting_month(d):
    """
    Data submitted in a month reports the PREVIOUS month's KPIs.
    Example: submission in Nov 2026 → reporting month Oct 2026.
    Returns (year, month).
    """
    year, month = d.year, d.month - 1
    if month == 0:
        month = 12
        year -= 1
    return year, month


def pill_class(color: str) -> str:
    """For yellow grade, use black text; otherwise white."""
    return "y" if color == "#f1c40f" else ""


# ---------- Hardcoded master roster (49 departments) ----------
HARDCODED_ROSTER = {
    "Eye": ["Brig Masood Alam Shah"],
    "Gastro/Endo": ["Brig Rafi ud Din"],
    "Matron Office": ["Brig Zahida Bukhari"],
    "Plastic Surgery": ["Brig Abdul Majid"],
    "Breast Surgery": ["Brig Jalil Malik"],
    "Rehab Medicine": ["Col Uzma Akhlaque"],
    "SMO Gynae & Paeds": ["Col Rozina Khalique"],
    "Anes": ["Col Ameer Yasser Zaid"],
    "SMO A & E": ["Col Shazia Saeed"],
    "MO/IC Med Store": ["Col Ayesha Waqas"],
    "SMO OT Complex": ["Lt Col Amanullah"],
    "Staff Surg Male": ["Col Sheikh Habib ur Rehman"],
    "SMO OPD": ["Col Hassan Aziz"],
    "SMO Offrs Tower": ["Lt Col Beenish Arbab"],
    "Pathology": ["Lt Col Misbah"],
    "Adm Offr (P&A)": ["Lt Col Arshad Gull"],
    "Trg Offr": ["Lt Col Sobia Zafar"],
    "GSO-II Paramedics": ["Maj Sarah Riaz"],
    "Gynae": ["Lt Col Uzma Guk"],
    "Dermatology": ["Lt Col Tehseen Naveed"],
    "Spine Surgery": ["Lt Col Shahzad Inam"],
    "Staff Surg Female": ["Lt Col Mujahida Bukhari"],
    "Med Ops": ["Lt Col Saiful Hassan"],
    "Stat Offr": ["Lt Col Fizza Binte Ismail"],
    "MO/IC EM Eqpt": ["Lt Col Javeria Jahangir"],
    "CSO": ["Lt Col Muhammad Hussain"],
    
    "Gen Surg": ["Maj Babar Salar / Maj Aizaz"],
    "Coy Comd (Mil)": ["Maj Adnan Yousafzai"],
    "Radiology": ["Maj Ammara"],
    "Pain Mgmt Clinic": ["Maj Rashid Hanif"],
    "Vascular": ["Maj Ghazanfar"],
    "Ortho": ["Maj Asad Bilal Mir"],
    "Neuro Surgery": ["Maj Muhammad Usman"],
    "Coy Comd (Civ)": ["Lt Col Adnan"],
    "Emer Medicine": ["Maj Umer Niazi"],
    "CCM": ["Maj Sanam Kashif"],
    "GSO-HMS": ["Maj Meher un Nisa"],
    "MTO": ["Maj Sohail Arshad"],
    "Messing Offr": ["Maj Asad Ali"],
    "Bio Med Offr": ["Capt Afshan Khan"],
    "ENT": ["Maj Anoosha Zafar"],
    "Thoracic Surgery": ["Maj Adnan"],
    "SMO Sldr Tower": ["Maj Azra"],
    "Surg OPD": ["Maj Ali"],
    "SMO Rad Onc": ["Maj Kashif Ali Sarwar"],
    "Paeds / Neonatology": ["Capt Amir Majeed"],
    "Nutrition": ["Dr Musrat Bhatti"],
    "CSSD": ["Col Ameer Yasser Zaid"],
}


def build_roster(departments):
    """
    Merge hardcoded roster with DB overrides.
    `departments` = list of Department model instances.
    Returns dict: { dept_name: [officer_name, ...] }
    """
    roster = {k: list(v) for k, v in HARDCODED_ROSTER.items()}
    for d in departments:
        if (d.status or "").upper() == "DELETED":
            roster.pop(d.name, None)
        elif d.officer:
            roster[d.name] = [d.officer]
    return roster