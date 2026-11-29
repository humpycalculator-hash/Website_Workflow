"""Humpy Calculator promo bot - Step 1 for ALL calculators (one file).

For every calculator on humpycalculator.com this writes, into promo_bot/output/<slug>/:
  content.json       machine-readable pack
  content.md         human-readable pack (posts, hooks, hashtags, FAQ ideas)
  video_script.json  slide-by-slide script used by make_video.py
and, for the whole run:
  output/calendar.csv   one post per row, categories mixed, ready to schedule
  output/summary.md     counts + a list of things to double-check on your site
  output/_index.json    order of calculators (make_video.py reads this)

Rules this bot follows
  * The MATH in every example is computed here in Python, never by an AI,
    so numbers shown in posts and videos are always correct.
  * AI (Gemini) is optional. With no key, built-in templates are used.
    If the AI fails or breaks a rule, that calculator falls back to templates.
  * The bot never posts anything. You review and post yourself.

Usage
  python generate_all_content.py                      # all 53 calculators
  python generate_all_content.py --scope physics      # one category
  python generate_all_content.py --scope single --calculator gpa
  python generate_all_content.py --ai off             # force templates
"""
import argparse
import csv
import json
import math
import os
import re
import sys
import time
from collections import OrderedDict, deque
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
SITE = "https://humpycalculator.com"
BRAND = "Humpy Calculator"

# ----------------------------------------------------------------- categories
CATEGORIES = OrderedDict([
    ("math", {
        "label": "Math", "url": f"{SITE}/calculators/math/",
        "hashtags": ["#Math", "#StudyTips", "#Homework", "#StudentLife", "#MathHelp"],
        "angle": "Checking homework? The free {name} shows the working, not just the answer.",
        "disclaimer": ""}),
    ("physics", {
        "label": "Physics", "url": f"{SITE}/calculators/physics/",
        "hashtags": ["#Physics", "#StudyTips", "#STEM", "#PhysicsHelp", "#StudentLife"],
        "angle": "Studying physics? The free {name} shows the formula, the substitution and the answer.",
        "disclaimer": ""}),
    ("chemistry", {
        "label": "Chemistry", "url": f"{SITE}/calculators/chemistry/",
        "hashtags": ["#Chemistry", "#StudyTips", "#STEM", "#ChemHelp", "#StudentLife"],
        "angle": "Lab prep or homework? The free {name} shows every step of the working.",
        "disclaimer": ""}),
    ("finance", {
        "label": "Finance", "url": f"{SITE}/calculators/finance/",
        "hashtags": ["#Finance", "#MoneyTips", "#PersonalFinance", "#Budgeting", "#Savings"],
        "angle": "Comparing options? The free {name} shows how the figure is reached.",
        "disclaimer": " Estimates only, not financial advice."}),
    ("health", {
        "label": "Health", "url": f"{SITE}/calculators/health/",
        "hashtags": ["#Health", "#Wellness", "#HealthTips", "#Fitness", "#Nutrition"],
        "angle": "Curious about the numbers? The free {name} shows the formula behind the estimate.",
        "disclaimer": " General estimate, not medical advice."}),
    ("conversion", {
        "label": "Unit Converters", "url": f"{SITE}/calculators/conversion/",
        "hashtags": ["#UnitConversion", "#Converter", "#StudyTips", "#DIY", "#Travel"],
        "angle": "Need a quick conversion? The free {name} shows the factor it used.",
        "disclaimer": ""}),
])

# --------------------------------------------------------------- number tools
def q(x, dp=2):
    return Decimal(str(x)).quantize(Decimal(1).scaleb(-dp), rounding=ROUND_HALF_UP)


def num(x, dp=2, strip=True, commas=True):
    """Round half up. strip=True drops trailing zeros (3.50 -> 3.5)."""
    s = f"{q(x, dp):,}" if commas else str(q(x, dp))
    if strip and "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def fx(x, dp=2):
    """Fixed decimals, no commas (3.6 -> 3.60)."""
    return num(x, dp, strip=False, commas=False)


def money(x):
    return num(x, 2, strip=False)


SUP = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


def sci(x, sig=4):
    exp = int(math.floor(math.log10(abs(x))))
    mant = x / 10 ** exp
    return f"{num(mant, sig - 1)} × 10{str(exp).translate(SUP)}"


def D(x):
    return Decimal(str(x))


# --------------------------------------------------------------- the registry
CALCS = []


def calc(slug, name, category, question, formula, verify=""):
    """Register a calculator. The function returns (inputs, steps, answer)."""
    def deco(fn):
        CALCS.append(dict(slug=slug, name=name, category=category,
                          question=question, formula=formula,
                          verify=verify, fn=fn))
        return fn
    return deco


# ------------------------------------------------------------------- MATH (11)
@calc("percentage", "Percentage Calculator", "math",
      "How do you find a percentage of a number?",
      "Result = (percentage ÷ 100) × value")
def _():
    p, v = 15, 200
    r = p / 100 * v
    return ([f"Percentage: {p}%", f"Of value: {v}"],
            [f"({p} ÷ 100) × {v}", f"= {num(r)}"],
            f"{p}% of {v} is {num(r)}")


@calc("square-root", "Square Root Calculator", "math",
      "What is the square root of a number?",
      "√x is the number that, multiplied by itself, gives x")
def _():
    x = 144
    r = math.sqrt(x)
    return ([f"Number: {x}"],
            [f"{num(r, 4)} × {num(r, 4)} = {x}"],
            f"√{x} = {num(r, 4)}")


@calc("exponent", "Exponent Calculator", "math",
      "How do you work out a number to the power of another number?",
      "x^n = x multiplied by itself n times")
def _():
    b, n = 2, 10
    return ([f"Base: {b}", f"Exponent: {n}"],
            [f"{b} multiplied by itself {n} times", f"= {num(b ** n, 0)}"],
            f"{b}^{n} = {num(b ** n, 0)}")


@calc("log", "Logarithm Calculator", "math",
      "What does a logarithm actually tell you?",
      "log base b of x = y means b to the power y equals x",
      verify="Example uses base 10 and number 1000. Check your Log tool has "
             "matching input labels.")
def _():
    b, x = 10, 1000
    y = round(math.log(x, b), 10)
    return ([f"Base: {b}", f"Number: {x}"],
            [f"Ask: {b} to what power gives {x}?", f"{b}^{num(y, 0)} = {x}"],
            f"log base {b} of {x} = {num(y, 0)}")


@calc("fraction-simplifier", "Fraction Simplifier", "math",
      "How do you simplify a fraction?",
      "Divide the top and bottom by their greatest common divisor")
def _():
    a, b = 18, 24
    g = math.gcd(a, b)
    return ([f"Fraction: {a}/{b}"],
            [f"Greatest common divisor of {a} and {b} = {g}",
             f"{a} ÷ {g} = {a // g}", f"{b} ÷ {g} = {b // g}"],
            f"{a}/{b} = {a // g}/{b // g}")


@calc("gpa", "GPA Calculator", "math",
      "How is your GPA calculated?",
      "GPA = total quality points ÷ total credit hours")
def _():
    rows = [(3, "A", D("4.0")), (4, "B", D("3.0"))]
    pts = sum(Decimal(c) * g for c, _, g in rows)
    cr = sum(c for c, _, _ in rows)
    gpa = pts / cr
    return ([f"Course {i}: {c} credit hours, grade {gr} ({g})"
             for i, (c, gr, g) in enumerate(rows, 1)],
            ["Quality points: 3 × 4.0 + 4 × 3.0 = " + num(pts, 0),
             f"Credit hours: 3 + 4 = {cr}",
             f"GPA = {num(pts, 0)} ÷ {cr}"],
            f"GPA ≈ {fx(gpa)}")


@calc("sgpa", "SGPA Calculator", "math",
      "What is SGPA and how do you work it out?",
      "SGPA = total quality points in a semester ÷ total credit hours in it",
      verify="Example enters four courses. Check how your SGPA tool takes input.")
def _():
    rows = [(4, "A", D("4.0")), (3, "B+", D("3.3")),
            (3, "A-", D("3.7")), (2, "B", D("3.0"))]
    pts = sum(Decimal(c) * g for c, _, g in rows)
    cr = sum(c for c, _, _ in rows)
    return ([f"{c} credit hours, grade {gr} ({g})" for c, gr, g in rows],
            [f"Quality points = {num(pts, 1)}", f"Credit hours = {cr}",
             f"SGPA = {num(pts, 1)} ÷ {cr}"],
            f"SGPA ≈ {fx(pts / cr)}")


@calc("cgpa", "CGPA Calculator", "math",
      "How do you calculate your CGPA across semesters?",
      "CGPA = sum of (SGPA × credit hours) ÷ total credit hours",
      verify="Example uses SGPA + credit hours per semester. Check your CGPA "
             "tool takes the same kind of input.")
def _():
    sems = [(D("3.40"), 15), (D("3.60"), 16), (D("3.80"), 14)]
    pts = sum(s * c for s, c in sems)
    cr = sum(c for _, c in sems)
    return ([f"Semester {i}: SGPA {s}, {c} credit hours"
             for i, (s, c) in enumerate(sems, 1)],
            [f"Total points = {num(pts, 1)}", f"Total credit hours = {cr}",
             f"CGPA = {num(pts, 1)} ÷ {cr}"],
            f"CGPA ≈ {fx(pts / cr)}")


@calc("average", "Average (Mean) Calculator", "math",
      "How do you find the average of a list of numbers?",
      "Average = sum of the numbers ÷ how many numbers there are")
def _():
    v = [4, 8, 15, 16, 23]
    s = sum(v)
    return ([f"Numbers: {', '.join(map(str, v))}"],
            [f"Sum: {' + '.join(map(str, v))} = {s}", f"Count: {len(v)}",
             f"{s} ÷ {len(v)}"],
            f"Average = {num(s / len(v))}")


@calc("area-perimeter", "Area and Perimeter Calculator", "math",
      "How do you find the area and perimeter of a rectangle?",
      "Area = length × width, Perimeter = 2 × (length + width)",
      verify="Example uses a rectangle. Confirm your tool offers rectangle.")
def _():
    l, w = 8, 5
    return ([f"Shape: rectangle", f"Length: {l}", f"Width: {w}"],
            [f"Area = {l} × {w} = {l * w}",
             f"Perimeter = 2 × ({l} + {w}) = {2 * (l + w)}"],
            f"Area {l * w}, perimeter {2 * (l + w)}")


@calc("algebra-solver", "Algebra Equation Solver", "math",
      "How do you solve a simple equation like 3x + 5 = 20?",
      "x = (c − b) ÷ a, for ax + b = c")
def _():
    a, b, c = 3, 5, 20
    x = (c - b) / a
    return ([f"Equation: {a}x + {b} = {c}"],
            [f"x = ({c} − {b}) ÷ {a}", f"x = {c - b} ÷ {a}"],
            f"x = {num(x)}")


# --------------------------------------------------------------- PHYSICS (17)
@calc("speed", "Speed Calculator", "physics",
      "How do you calculate average speed?",
      "v = d ÷ t")
def _():
    d, t = 150, 2
    kmh = d / t
    return ([f"Distance: {d} km", f"Time: {t} hours"],
            [f"v = {d} ÷ {t} = {num(kmh)} km/h",
             f"{num(kmh)} km/h ÷ 3.6 = {num(kmh / 3.6)} m/s"],
            f"Average speed = {num(kmh / 3.6)} m/s ({num(kmh)} km/h)")


@calc("force", "Force Calculator", "physics",
      "How do you calculate force?",
      "F = m × a")
def _():
    m, a = 10, 3
    return ([f"Mass: {m} kg", f"Acceleration: {a} m/s²"],
            [f"F = {m} × {a}"], f"F = {num(m * a)} N")


@calc("kinetic-energy", "Kinetic Energy Calculator", "physics",
      "How much energy does a moving object have?",
      "KE = ½ × m × v²")
def _():
    m, v = 2, 3
    return ([f"Mass: {m} kg", f"Speed: {v} m/s"],
            [f"KE = ½ × {m} × {v}²", f"KE = ½ × {m} × {v * v}"],
            f"KE = {num(0.5 * m * v * v)} J")


@calc("potential-energy", "Potential Energy Calculator", "physics",
      "How do you calculate gravitational potential energy?",
      "PE = m × g × h")
def _():
    m, h, g = 5, 10, 9.80665
    return ([f"Mass: {m} kg", f"Height: {h} m", f"g: {g} m/s²"],
            [f"PE = {m} × {g} × {h}"],
            f"PE = {num(m * g * h)} J")


@calc("work-done", "Work Done Calculator", "physics",
      "How do you calculate work done by a force?",
      "W = F × d × cos(θ)")
def _():
    f, d, th = 50, 10, 60
    w = f * d * math.cos(math.radians(th))
    return ([f"Force: {f} N", f"Distance: {d} m", f"Angle: {th}°"],
            [f"W = {f} × {d} × cos({th}°)", f"W = {f} × {d} × 0.5"],
            f"W = {num(w)} J")


@calc("acceleration", "Acceleration Calculator", "physics",
      "How do you calculate acceleration?",
      "a = (v − u) ÷ t")
def _():
    u, v, t = 0, 20, 5
    return ([f"Start speed u: {u} m/s", f"End speed v: {v} m/s",
             f"Time: {t} s"],
            [f"a = ({v} − {u}) ÷ {t}"],
            f"a = {num((v - u) / t)} m/s²")


@calc("momentum", "Momentum Calculator", "physics",
      "How do you calculate momentum?",
      "p = m × v")
def _():
    m, v = 1500, 20
    return ([f"Mass: {m} kg", f"Speed: {v} m/s"],
            [f"p = {m} × {v}"], f"p = {num(m * v, 0)} kg·m/s")


@calc("density", "Density Calculator", "physics",
      "How do you calculate density?",
      "ρ = m ÷ V")
def _():
    m, v = 600, 0.75
    return ([f"Mass: {m} kg", f"Volume: {v} m³"],
            [f"ρ = {m} ÷ {v}"], f"ρ = {num(m / v)} kg/m³")


@calc("pressure", "Pressure Calculator", "physics",
      "How do you calculate pressure?",
      "P = F ÷ A")
def _():
    f, a = 500, 2
    return ([f"Force: {f} N", f"Area: {a} m²"],
            [f"P = {f} ÷ {a}"], f"P = {num(f / a)} Pa")


@calc("mechanical-power", "Mechanical Power Calculator", "physics",
      "How do you calculate power from work and time?",
      "P = W ÷ t")
def _():
    w, t = 1200, 8
    return ([f"Work: {w} J", f"Time: {t} s"],
            [f"P = {w} ÷ {t}"], f"P = {num(w / t)} W")


@calc("ohms-law", "Ohm's Law Calculator", "physics",
      "How do you use Ohm's law?",
      "V = I × R")
def _():
    i, r = 2, 6
    return ([f"Current: {i} A", f"Resistance: {r} Ω", "Voltage: leave blank"],
            [f"V = {i} × {r}"], f"V = {num(i * r)} V")


@calc("electrical-power", "Electrical Power Calculator", "physics",
      "How do you calculate electrical power in watts?",
      "P = V × I",
      verify="Example uses P = V × I. Confirm your tool uses the same inputs.")
def _():
    v, i = 12, 2
    return ([f"Voltage: {v} V", f"Current: {i} A"],
            [f"P = {v} × {i}"], f"P = {num(v * i)} W")


@calc("frequency", "Frequency Calculator", "physics",
      "How do you find frequency from the time period?",
      "f = 1 ÷ T",
      verify="Example uses f = 1 ÷ T. Confirm your Frequency tool's formula.")
def _():
    t = 0.02
    return ([f"Time period T: {t} s"],
            [f"f = 1 ÷ {t}"], f"f = {num(1 / t)} Hz")


@calc("wave-speed", "Wave Speed Calculator", "physics",
      "How do you calculate the speed of a wave?",
      "v = f × λ")
def _():
    f, lam = 50, 6.8
    return ([f"Frequency: {f} Hz", f"Wavelength: {lam} m"],
            [f"v = {f} × {lam}"], f"v = {num(f * lam)} m/s")


@calc("gravitational-force", "Gravitational Force Calculator", "physics",
      "How strong is the gravity between two objects?",
      "F = G × m₁ × m₂ ÷ r²",
      verify="Uses G = 6.6743 × 10⁻¹¹. If your tool uses 6.674, the last "
             "digit may differ.")
def _():
    g, m1, m2, r = 6.6743e-11, 1000, 1000, 10
    f = g * m1 * m2 / r ** 2
    return ([f"Mass 1: {m1} kg", f"Mass 2: {m2} kg", f"Distance: {r} m"],
            [f"F = G × {m1} × {m2} ÷ {r}²", "G = 6.6743 × 10⁻¹¹"],
            f"F = {sci(f)} N")


@calc("free-fall", "Free Fall Calculator", "physics",
      "How fast does an object fall after a few seconds?",
      "v = g × t and h = ½ × g × t²")
def _():
    g, t = 9.80665, 3
    return ([f"Fall time: {t} s", f"g: {g} m/s²"],
            [f"v = {g} × {t} = {num(g * t)} m/s",
             f"h = ½ × {g} × {t}² = {num(0.5 * g * t * t)} m"],
            f"After {t} s: speed {num(g * t)} m/s, fallen {num(0.5 * g * t * t)} m")


@calc("projectile-motion", "Projectile Motion Calculator", "physics",
      "How far does a launched object travel?",
      "Range = v² × sin(2θ) ÷ g")
def _():
    v, th, g = 20, 30, 9.80665
    rng = v ** 2 * math.sin(math.radians(2 * th)) / g
    tf = 2 * v * math.sin(math.radians(th)) / g
    hmax = (v * math.sin(math.radians(th))) ** 2 / (2 * g)
    return ([f"Launch speed: {v} m/s", f"Angle: {th}°"],
            [f"Range = {v}² × sin({2 * th}°) ÷ {g}",
             f"Flight time = {num(tf)} s", f"Max height = {num(hmax)} m"],
            f"Range = {num(rng)} m")


# ------------------------------------------------------------- CHEMISTRY (4)
@calc("molar-mass", "Molar Mass Calculator", "chemistry",
      "How do you find the molar mass of a compound?",
      "Molar mass = sum of (number of atoms × atomic mass)")
def _():
    h, o = 1.008, 15.999
    return (["Formula: H2O"],
            [f"H: 2 × {h} = {num(2 * h, 3)}", f"O: 1 × {o} = {o}",
             f"Total = {num(2 * h + o, 3)}"],
            f"{num(2 * h + o, 3)} g/mol")


@calc("molarity", "Molarity Calculator", "chemistry",
      "How do you calculate molarity?",
      "M = moles of solute ÷ litres of solution")
def _():
    n, v = 0.5, 2
    return ([f"Moles of solute: {n} mol", f"Volume: {v} L"],
            [f"M = {n} ÷ {v}"], f"M = {num(n / v)} mol/L")


@calc("ph", "pH Calculator", "chemistry",
      "How do you work out pH from hydrogen-ion concentration?",
      "pH = −log10([H⁺])")
def _():
    h = 0.001
    return ([f"Hydrogen-ion concentration: {h} mol/L"],
            [f"pH = −log10({h})"], f"pH = {num(-math.log10(h), 2)}")


@calc("ideal-gas-law", "Ideal Gas Law Calculator", "chemistry",
      "How much space does one mole of gas take up?",
      "PV = nRT")
def _():
    n, t, p, R = 1, 273.15, 101325, 8.314462618
    v = n * R * t / p
    return ([f"Moles: {n}", f"Temperature: {t} K", "Pressure: 1 atm"],
            ["V = nRT ÷ P", f"V = {n} × {R} × {t} ÷ {p}",
             f"V = {num(v, 5)} m³"],
            f"V ≈ {num(v * 1000)} litres")


# --------------------------------------------------------------- FINANCE (8)
def emi_calc(p, annual, n):
    r = annual / 12 / 100
    return p * r * (1 + r) ** n / ((1 + r) ** n - 1)


@calc("emi", "Loan EMI Calculator", "finance",
      "How is a loan EMI calculated?",
      "EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1)")
def _():
    p, rate, n = 500000, 12, 36
    e = emi_calc(p, rate, n)
    return ([f"Loan: Rs {num(p, 0)}", f"Rate: {rate}% a year",
             f"Tenure: {n} months"],
            [f"Monthly rate r = {rate} ÷ 12 ÷ 100 = {num(rate / 1200, 4)}",
             f"EMI = Rs {money(e)}"],
            f"Monthly EMI Rs {money(e)}, total payable Rs {money(e * n)}")


@calc("mortgage", "Mortgage Calculator", "finance",
      "How do you estimate a monthly mortgage payment?",
      "Payment = P × r × (1 + r)^n ÷ ((1 + r)^n − 1)",
      verify="Mortgage tenure is in years on your site. Confirm no extra "
             "fields (down payment, tax) change the example.")
def _():
    p, rate, yrs = 2000000, 8, 20
    e = emi_calc(p, rate, yrs * 12)
    return ([f"Loan: Rs {num(p, 0)}", f"Rate: {rate}% a year",
             f"Tenure: {yrs} years"],
            [f"Months n = {yrs} × 12 = {yrs * 12}",
             f"Payment = Rs {money(e)} a month"],
            f"Monthly payment Rs {money(e)}, total paid Rs {money(e * yrs * 12)}")


@calc("compound-interest", "Compound Interest Calculator", "finance",
      "How does compound interest grow your money?",
      "A = P × (1 + r ÷ m)^(m × t)")
def _():
    p, rate, m, t = 100000, 10, 12, 5
    a = p * (1 + rate / 100 / m) ** (m * t)
    return ([f"Principal: Rs {num(p, 0)}",
             f"Rate: {rate}% a year, compounded monthly", f"Time: {t} years"],
            [f"A = {num(p, 0)} × (1 + {rate / 100} ÷ {m})^({m} × {t})",
             f"Interest earned = Rs {money(a - p)}"],
            f"Final amount Rs {money(a)}")


@calc("sales-tax", "Sales Tax Calculator", "finance",
      "How do you add sales tax to a price?",
      "Tax = price × rate ÷ 100, Total = price + tax")
def _():
    p, r = 2000, 10
    t = p * r / 100
    return ([f"Price: Rs {num(p, 0)}", f"Tax rate: {r}%"],
            [f"Tax = {num(p, 0)} × {r} ÷ 100 = Rs {num(t, 0)}"],
            f"Total Rs {num(p + t, 0)}")


@calc("vat", "VAT Calculator", "finance",
      "How do you add VAT to a price?",
      "VAT = net price × rate ÷ 100, Total = net price + VAT")
def _():
    p, r = 1000, 15
    v = p * r / 100
    return ([f"Price without VAT: Rs {num(p, 0)}", f"VAT rate: {r}%"],
            [f"VAT = {num(p, 0)} × {r} ÷ 100 = Rs {num(v, 0)}"],
            f"Total with VAT Rs {num(p + v, 0)}")


@calc("discount", "Discount Calculator", "finance",
      "How do you work out the price after a discount?",
      "You save = price × discount ÷ 100, You pay = price − savings")
def _():
    p, d = 4000, 25
    s = p * d / 100
    return ([f"Price: Rs {num(p, 0)}", f"Discount: {d}%"],
            [f"You save = {num(p, 0)} × {d} ÷ 100 = Rs {num(s, 0)}"],
            f"You pay Rs {num(p - s, 0)}, you save Rs {num(s, 0)}")


@calc("margin", "Profit Margin Calculator", "finance",
      "What is the difference between margin and markup?",
      "Margin = (selling price − cost) ÷ selling price × 100")
def _():
    c, s = 600, 800
    pr = s - c
    return ([f"Cost: {c}", f"Selling price: {s}"],
            [f"Profit = {s} − {c} = {pr}",
             f"Margin = {pr} ÷ {s} × 100",
             f"Markup = {pr} ÷ {c} × 100"],
            f"Margin {num(pr / s * 100)}%, markup {num(pr / c * 100)}%")


@calc("salary-to-hourly", "Salary to Hourly Calculator", "finance",
      "How do you turn a yearly salary into an hourly rate?",
      "Hourly pay = yearly salary ÷ (hours per week × 52)",
      verify="Example assumes 40 hours a week and 52 weeks. Confirm your "
             "tool's assumptions and input fields.")
def _():
    s, h = 104000, 40
    hrs = h * 52
    return ([f"Yearly salary: {num(s, 0)}", f"Hours per week: {h}"],
            [f"Hours a year = {h} × 52 = {num(hrs, 0)}",
             f"Hourly = {num(s, 0)} ÷ {num(hrs, 0)}"],
            f"Hourly pay = {money(s / hrs)}")


# ---------------------------------------------------------------- HEALTH (6)
@calc("bmi", "BMI Calculator", "health",
      "How is BMI calculated?",
      "BMI = weight (kg) ÷ height (m)²")
def _():
    w, h = 70, 175
    return ([f"Weight: {w} kg", f"Height: {h} cm"],
            [f"BMI = {w} ÷ {h / 100}²"], f"BMI = {num(w / (h / 100) ** 2)}")


@calc("bmr", "BMR Calculator", "health",
      "What is BMR and how is it estimated?",
      "Mifflin-St Jeor (man): 10 × kg + 6.25 × cm − 5 × age + 5")
def _():
    w, h, a = 70, 175, 25
    b = 10 * w + 6.25 * h - 5 * a + 5
    return ([f"Man, {a} years", f"Weight: {w} kg", f"Height: {h} cm"],
            [f"10 × {w} + 6.25 × {h} − 5 × {a} + 5"],
            f"BMR about {num(b, 0)} kcal/day")


@calc("calorie-needs", "Calorie Needs Calculator", "health",
      "How many calories does your body use in a day?",
      "Daily calories = BMR × activity factor")
def _():
    b = 10 * 70 + 6.25 * 175 - 5 * 25 + 5
    return (["Same person as the BMR example",
             "Light activity (× 1.375)"],
            [f"{num(b, 2)} × 1.375"],
            f"About {num(b * 1.375, 0)} kcal/day")


@calc("body-fat", "Body Fat Calculator", "health",
      "How can you estimate body fat percentage?",
      "US Navy method: uses waist, neck and height",
      verify="Uses the metric US Navy constants for men. Compare the result "
             "with your tool.")
def _():
    waist, neck, h = 85, 38, 175
    bf = 86.010 * math.log10(waist - neck) - 70.041 * math.log10(h) + 36.76
    return (["Man", f"Waist: {waist} cm", f"Neck: {neck} cm",
             f"Height: {h} cm"],
            ["Uses the logarithm formula of the US Navy method"],
            f"About {num(bf, 1)}% body fat")


@calc("ideal-weight", "Ideal Weight Calculator", "health",
      "What is a reference weight for your height?",
      "Devine formula (man): 50 kg + 2.3 kg per inch over 5 feet",
      verify="Uses the Devine formula. Confirm which formula your tool "
             "uses, and edit the formula text in generate_all_content.py if different.")
def _():
    h_in = 175 / 2.54
    wt = 50 + 2.3 * (h_in - 60)
    return (["Man", "Height: 175 cm"],
            [f"Height in inches = {num(h_in, 1)}",
             f"50 + 2.3 × ({num(h_in, 1)} − 60)"],
            f"About {num(wt, 1)} kg")


@calc("water-intake", "Water Intake Calculator", "health",
      "How much water might you need in a day?",
      "Litres = 0.033 × kg + 0.35 per 30 minutes of activity")
def _():
    w, act = 70, 60
    base, extra = 0.033 * w, 0.35 * act / 30
    return ([f"Weight: {w} kg", f"Activity: {act} minutes"],
            [f"0.033 × {w} = {num(base)}", f"0.35 × ({act} ÷ 30) = {num(extra)}"],
            f"About {num(base + extra)} litres a day")


# ------------------------------------------------------------ CONVERSION (7)
@calc("length", "Length Converter", "conversion",
      "How many miles is 5 kilometres?",
      "miles = kilometres ÷ 1.609344")
def _():
    km = 5
    return ([f"Length: {km} kilometres"],
            [f"{km} ÷ 1.609344"], f"{km} km = {num(km / 1.609344, 4)} miles")


@calc("weight", "Weight Converter", "conversion",
      "How many pounds is 70 kilograms?",
      "pounds = kilograms × 2.2046226")
def _():
    kg = 70
    return ([f"Weight: {kg} kilograms"],
            [f"{kg} × 2.2046226"],
            f"{kg} kg = {num(kg * 2.2046226218, 4)} pounds")


@calc("temperature", "Temperature Converter", "conversion",
      "How do you convert Celsius to Fahrenheit?",
      "°F = °C × 9/5 + 32")
def _():
    c = 37
    return ([f"Temperature: {c} °C"],
            [f"{c} × 9/5 + 32"], f"{c} °C = {num(c * 9 / 5 + 32, 1)} °F")


@calc("currency", "Currency Converter", "conversion",
      "How do you convert currency with your own exchange rate?",
      "Result = amount × the rate you enter")
def _():
    a, r = 100, 280
    return ([f"Amount: {a} USD", f"Rate you enter: {r} PKR per 1 USD"],
            [f"{a} × {r}"], f"{a} USD = {num(a * r, 0)} PKR")


@calc("volume", "Volume Converter", "conversion",
      "How many US gallons is 5 litres?",
      "US gallons = litres ÷ 3.785411784")
def _():
    l = 5
    return ([f"Volume: {l} litres"],
            [f"{l} ÷ 3.785411784"],
            f"{l} L = {num(l / 3.785411784, 4)} US gallons")


@calc("data-storage", "Data Storage Converter", "conversion",
      "How many megabytes are in a gigabyte?",
      "1 GB = 1,000 MB (decimal system)")
def _():
    gb = 2.5
    return ([f"Size: {gb} GB"],
            [f"{gb} × 1,000"], f"{gb} GB = {num(gb * 1000, 0)} MB")


@calc("area", "Area Converter", "conversion",
      "How many square metres are in an acre?",
      "square metres = acres × 4,046.8564")
def _():
    return (["Area: 1 acre"],
            ["1 × 4,046.8564"], f"1 acre = {num(4046.8564224)} m²")


# ---------------------------------------------------------- text generation
def tracking_url(base, slug):
    sep = "&" if "?" in base else "?"
    return base + sep + urlencode({"utm_source": "facebook",
                                   "utm_medium": "social",
                                   "utm_campaign": "promo_bot",
                                   "utm_content": slug})


def hashtag(name):
    return "#" + re.sub(r"[^A-Za-z0-9]", "", name.title())


# ------------------------------------------------------------- style guide
STYLE_FILE = ROOT / "style_guide.json"
DEFAULT_STYLE = {
    "language": "English", "tone": "like a helpful teacher", "post_lines": "3 to 4",
    "brand_hashtag": "#HumpyCalculator", "focus_first": [],
    "banned_words": ["best", "number one", "#1", "millions", "guarantee",
                     "trusted by", "100% accurate"],
    "extra_rules": [], "good_examples": [], "bad_examples": [],
}


def load_style():
    style = dict(DEFAULT_STYLE)
    if STYLE_FILE.exists():
        try:
            style.update(json.loads(STYLE_FILE.read_text(encoding="utf-8")))
        except Exception as e:
            print(f"[warn] could not read style_guide.json ({e}); using defaults",
                  file=sys.stderr)
    return style


STYLE = load_style()
BANNED = re.compile("|".join(r"(?<!\w)" + re.escape(w) + r"(?!\w)"
                             for w in STYLE["banned_words"]) or r"(?!x)x", re.I)


def tip_for(c):
    return TIPS[c["category"]][sum(map(ord, c["slug"])) % 3]


def template_content(c, cat, inputs, steps, answer, link):
    """Teacher-style posts, 3 to 4 short lines each (no AI needed)."""
    name, d = c["name"], cat["disclaimer"].strip()
    ex = "; ".join(inputs[:3])
    angle = cat["angle"].format(name=name)
    blocks = [
        [f"Quick lesson: {c['question']}",
         f"The formula: {c['formula']}.",
         f"Example: {answer}.",
         f"Try your own numbers on the free {name} and see every step: {link}"],
        ["Let's work one out together.",
         f"Given: {ex}.",
         f"Result: {answer}.",
         f"Now try your own values on the free {name}: {link}"],
        [angle]
        + ([] if d else [f"Tip: {tip_for(c)}"])
        + [f"Open the {name} on {BRAND}: {link}"],
        ["Formula to remember:",
         f"{c['formula']}.",
         f"Plug in your own values with the free {name}.",
         f"Every answer shows the working: {link}"],
        [f"Question for students: {c['question']}",
         f"Hint: start with {c['formula']}.",
         f"Work it out, then check your answer on the free {name}: {link}"],
    ]
    posts = ["\n".join(b + ([d] if d else [])) for b in blocks]
    hooks = [c["question"],
             f"Here is how the {name} works in under a minute.",
             f"Stop guessing. See every step of the {name}."]
    return posts, hooks


def style_rules_text():
    st = STYLE
    parts = [f"Language: {st['language']}.", f"Tone: {st['tone']}.",
             f"Each post is {st['post_lines']} short lines, separated by line breaks."]
    if st.get("extra_rules"):
        parts.append("Extra rules: " + "; ".join(st["extra_rules"]) + ".")
    if st.get("good_examples"):
        parts.append("Posts the owner LIKES (copy the style, not the words):\n"
                     + "\n---\n".join(st["good_examples"][:6]))
    if st.get("bad_examples"):
        parts.append("Posts the owner DISLIKES (avoid this style):\n"
                     + "\n---\n".join(st["bad_examples"][:4]))
    return "\n".join(parts)


def ai_content(c, cat, inputs, steps, answer, link):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    import requests
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    banned = ", ".join(f"'{w}'" for w in STYLE["banned_words"])
    prompt = f"""Write social media copy for a free website called {BRAND}.
Calculator: {c['name']} ({cat['label']}). Audience: students and everyday users.
Link to include in every post: {link}
Facts (already computed - do NOT change any number):
formula: {c['formula']}
example inputs: {inputs}
working: {steps}
answer: {answer}

STYLE GUIDE
{style_rules_text()}

Return ONLY JSON: {{"posts": [5 different posts, each a single string with \\n line breaks and the link],
"hooks": [3 spoken hooks, max 12 words each]}}.
Rules: no fake statistics. Never use these words: {banned}.
Do not promise features beyond: a formula and a step-by-step solution.
{('Finish each post with this line: ' + cat['disclaimer'].strip()) if cat['disclaimer'] else ''}"""
    try:
        r = requests.post(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "generationConfig": {"responseMimeType": "application/json",
                                       "temperature": 0.9}},
            timeout=60)
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        data = json.loads(text)
        posts, hooks = data["posts"], data["hooks"]
        if len(posts) < 5 or len(hooks) < 3:
            raise ValueError("too few items")
        for p in posts[:5]:
            n_lines = len([ln for ln in p.splitlines() if ln.strip()])
            if link not in p:
                raise ValueError("post is missing the link")
            if not 3 <= n_lines <= 6:
                raise ValueError(f"post has {n_lines} lines")
            if BANNED.search(p):
                raise ValueError("banned wording")
        if any(BANNED.search(h) for h in hooks):
            raise ValueError("banned wording in hook")
        return posts[:5], hooks[:3]
    except Exception as e:
        print(f"[warn] AI failed for {c['slug']} ({e}); using templates",
              file=sys.stderr)
        return None


TIPS = {
    "math": ["Estimate first. A rough answer helps you spot mistakes.",
             "Write the formula down before you start. It keeps your working neat.",
             "Check your answer by working backwards when you can."],
    "physics": ["Check your units before you calculate. Mixing units is the most common mistake.",
                "Draw a quick sketch. It makes the numbers easier to place.",
                "Ask yourself if the answer makes sense in real life."],
    "chemistry": ["Check units and significant figures against your teacher's rules.",
                  "Write formulas carefully. Capital letters matter.",
                  "Write the units at every step of your working."],
    "finance": ["These are estimates. Confirm important figures with your lender or an official source.",
                "Compare a few options before you decide.",
                "Fees and taxes can change the final number."],
    "health": ["These are general estimates, not medical advice. Talk to a doctor for personal advice.",
               "Treat the numbers as a starting point, not a rule.",
               "Your own body can differ from population averages."],
    "conversion": ["Check the units twice. Mixing them is the most common mistake.",
                   "Round only at the end, so small errors do not add up.",
                   "Write the unit next to every number."],
}

# ----------------------------------------------------------- video script
UNITS = {"N": "newtons", "J": "joules", "W": "watts", "Pa": "pascals",
         "Hz": "hertz", "V": "volts", "A": "amperes", "kg": "kilograms",
         "km": "kilometres", "m": "metres", "s": "seconds", "L": "litres",
         "kcal": "kilocalories", "MB": "megabytes", "GB": "gigabytes",
         "mol": "moles", "K": "kelvin"}


def speakable(text):
    t = text
    t = t.replace("m/s²", "metres per second squared").replace("m/s", "metres per second")
    t = t.replace("km/h", "kilometres per hour").replace("g/mol", "grams per mole")
    t = t.replace("mol/L", "moles per litre").replace("kg/m³", "kilograms per cubic metre")
    t = t.replace("kg·m/s", "kilogram metres per second").replace("kcal/day", "kilocalories a day")
    t = re.sub(r"× 10([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)",
               lambda m: " times ten to the power of " + m.group(1).translate(
                   str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")).replace("-", "minus "), t)
    for k, v in {"×": " times ", "÷": " divided by ", "²": " squared ",
                 "³": " cubed ", "≈": " is about ", "√": "square root of ",
                 "−": " minus ", "^": " to the power of ", "½": "one half ",
                 "°C": " degrees Celsius", "°F": " degrees Fahrenheit",
                 "°": " degrees", "Ω": " ohms", "%": " percent",
                 "ρ": "rho ", "λ": "lambda ", "θ": "theta ", "m₁": "m one",
                 "m₂": "m two", "H⁺": "hydrogen ions", "·": ", ",
                 "log10": "log base 10 of", "=": " equals ",
                 "Rs ": "rupees ", "(": ", ", ")": ", "}.items():
        t = t.replace(k, v)
    t = re.sub(r"(\d+)/(\d+)", r"\1 over \2", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*([.,])", r"\1", t)
    t = re.sub(r"(?<=\d)\s?(kcal|kg|km|MB|GB|mol|Pa|Hz|N|J|W|V|A|m|s|L|K)\b",
               lambda m: " " + UNITS[m.group(1)], t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def break_line(text, maxc=30):
    """Split a long line at an operator near the middle (outside brackets)."""
    if len(text) <= maxc:
        return [text]
    ops = (" ÷ ", " × ", " + ", " − ")
    found, depth = [], 0
    for i, ch in enumerate(text):
        depth += (ch == "(") - (ch == ")")
        if any(text.startswith(op, i) for op in ops):
            found.append((depth, abs(i - len(text) / 2), i))
    if not found:
        return [text]
    _, _, i = min(found)  # prefer top level, then closest to the middle
    return break_line(text[:i], maxc) + break_line(text[i + 1:], maxc)


def formula_lines(f):
    pieces = re.split(r",\s|\sand\s", f)
    # only split into several formulas when every piece is itself a formula
    parts = pieces if len(pieces) > 1 and all(" = " in x for x in pieces) else [f]
    lines = []
    for part in parts:
        part = part.strip()
        if len(part) > 30 and part.count(" = ") == 1:
            lhs, rhs = part.split(" = ")
            lines += [lhs + " ="] + break_line(rhs)
        else:
            lines += break_line(part)
    return lines


def _beat(style, lines, say):
    return {"style": style, "lines": lines, "say": say}


def _scene(kind, title, beats):
    return {"kind": kind, "title": title, "beats": beats}


def build_video_script(c, inputs, steps, answer, hook):
    """Version 2 script: a SHORT and a LONG animated explainer.

    Each scene has beats. A beat shows one block on screen and says one line,
    so what you see and what you hear always appear together.
    """
    name = c["name"]
    tip = tip_for(c)
    ans_lines = [a.strip() for a in answer.split(", ")]
    cta_lines = [f"Free {name}", "Formula and every step", "humpycalculator.com"]

    hook_scene = _scene("hook", name, [_beat("hook", [hook], hook)])
    formula_scene = _scene("formula", "The formula", [
        _beat("formula", formula_lines(c["formula"]),
              "The formula. " + speakable(c["formula"]) + ".")])
    inputs_say = "Say we have. " + ". ".join(speakable(i) for i in inputs) + "."
    answer_beat = _beat("answer", ans_lines, "The answer. " + speakable(answer) + ".")

    short = [
        hook_scene,
        formula_scene,
        _scene("example", "Example", [_beat("input", inputs, "Here is an example."), answer_beat]),
        _scene("cta", "Try it free", [_beat("cta", cta_lines, f"Try it free on {BRAND}.")]),
    ]

    if len(inputs) <= 3:
        input_beats = [_beat("input", [ln],
                             ("Say we have. " if i == 0 else "") + speakable(ln) + ".")
                       for i, ln in enumerate(inputs)]
    else:
        input_beats = [_beat("input", inputs, inputs_say)]
    step_beats = [_beat("step", [st], speakable(st) + ".") for st in steps[:4]]
    long = [
        hook_scene,
        formula_scene,
        _scene("example", "Example", input_beats),
        _scene("working", "The working", step_beats),
        _scene("answer", "The answer", [answer_beat]),
        _scene("tip", "Quick tip", [_beat("tip", [tip], tip)]),
        _scene("cta", "Try it free", [_beat("cta", cta_lines,
               f"Try the free {name} on {BRAND}. Every answer shows the formula and the steps.")]),
    ]
    return {"title": name, "category": c["category"], "voice": "en-US-AriaNeural",
            "rate": "-4%", "versions": {"short": short, "long": long}}


# ------------------------------------------------------------------ writing
def write_calc(c, mode_pref):
    cat = CATEGORIES[c["category"]]
    inputs, steps, answer = c["fn"]()
    link = tracking_url(cat["url"], c["slug"])

    result = None
    if mode_pref != "off":
        result = ai_content(c, cat, inputs, steps, answer, link)
        if result:
            time.sleep(4.5)  # stay inside free-tier rate limits
    mode = "ai" if result else "template"
    posts, hooks = result or template_content(c, cat, inputs, steps, answer, link)

    tags = cat["hashtags"] + [hashtag(c["name"])] + ([STYLE["brand_hashtag"]] if STYLE.get("brand_hashtag") else [])
    faqs = [
        {"q": f"How do I use the {c['name']}?",
         "a": f"Open the {cat['label']} calculators, select {c['name'].replace(' Calculator', '')} "
              "in the operation menu, enter your values and press Calculate Result."},
        {"q": f"What formula does the {c['name']} use?", "a": c["formula"] + "."},
    ]
    folder = OUT / c["slug"]
    folder.mkdir(parents=True, exist_ok=True)
    pack = {"slug": c["slug"], "name": c["name"], "category": c["category"],
            "mode": mode, "tracked_link": link, "formula": c["formula"],
            "example": {"inputs": inputs, "steps": steps, "answer": answer},
            "posts": posts, "hooks": hooks, "hashtags": tags, "faqs": faqs}
    (folder / "content.json").write_text(json.dumps(pack, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    md = [f"# {c['name']} promo pack", "", f"Tracked link: {link}", "",
          f"Formula: {c['formula']}", "", "## Worked example (computed by code)", ""]
    md += [f"- {i}" for i in inputs]
    md += [""] + [f"- {s}" for s in steps] + ["", f"**{answer}**", "",
                                              "## Facebook posts", ""]
    md += [f"{n}. {p}\n" for n, p in enumerate(posts, 1)]
    md += ["## Hashtags", "", " ".join(tags), "", "## Video hooks", ""]
    md += [f"- {h}" for h in hooks]
    md += ["", "## FAQ ideas", ""]
    md += [f"**{f['q']}**  \n{f['a']}\n" for f in faqs]
    (folder / "content.md").write_text("\n".join(md), encoding="utf-8")
    (folder / "video_script.json").write_text(
        json.dumps(build_video_script(c, inputs, steps, answer, hooks[0]),
                   indent=2, ensure_ascii=False), encoding="utf-8")
    return pack


def interleave(packs):
    """Focus calculators first, then mix categories so neighbours differ."""
    focus = [p for slug in STYLE.get("focus_first", []) for p in packs if p["slug"] == slug]
    rest = [p for p in packs if p not in focus]
    queues = OrderedDict()
    for p in rest:
        queues.setdefault(p["category"], deque()).append(p)
    out = []
    while queues:
        for k in list(queues):
            out.append(queues[k].popleft())
            if not queues[k]:
                del queues[k]
    return focus + out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", default="all",
                    help="all, a category (math, physics, ...), or single")
    ap.add_argument("--calculator", default="", help="slug when --scope single")
    ap.add_argument("--ai", default="auto", choices=["auto", "off"])
    args = ap.parse_args()

    if args.scope == "single":
        chosen = [c for c in CALCS if c["slug"] == args.calculator]
        if not chosen:
            sys.exit("Unknown calculator. Valid slugs: "
                     + ", ".join(c["slug"] for c in CALCS))
    elif args.scope == "all":
        chosen = CALCS
    elif args.scope in CATEGORIES:
        chosen = [c for c in CALCS if c["category"] == args.scope]
    else:
        sys.exit(f"Unknown scope '{args.scope}'. Use all, single, or: "
                 + ", ".join(CATEGORIES))

    OUT.mkdir(parents=True, exist_ok=True)
    packs = []
    for c in chosen:
        packs.append(write_calc(c, args.ai))
        print(f"[ok] {c['category']:<10} {c['slug']}")

    ordered = interleave(packs)
    (OUT / "_index.json").write_text(json.dumps([p["slug"] for p in ordered]),
                                     encoding="utf-8")
    with open(OUT / "calendar.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["day", "calculator", "category", "post", "hashtags", "video_hook"])
        day = 1
        for round_no in range(5):
            for p in ordered:
                w.writerow([day, p["name"], p["category"], p["posts"][round_no],
                            " ".join(p["hashtags"]), p["hooks"][round_no % len(p["hooks"])]])
                day += 1

    per_cat = OrderedDict()
    for p in packs:
        per_cat[p["category"]] = per_cat.get(p["category"], 0) + 1
    lines = ["# Run summary", "",
             f"Calculators covered: {len(packs)}",
             f"Posts written: {len(packs) * 5} (see calendar.csv)", ""]
    lines += [f"- {k}: {v}" for k, v in per_cat.items()]
    lines += ["", "## Double-check on your site (assumptions I made)", ""]
    todo = [c for c in chosen if c["verify"]]
    lines += [f"- **{c['name']}**: {c['verify']}" for c in todo] or ["- nothing"]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"[done] {len(packs)} calculators, {len(packs) * 5} posts")


if __name__ == "__main__":
    main()
