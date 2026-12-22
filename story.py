"""The words on the Discover page. Every claim names its source; see docs/research.md for what was read."""

SOURCES = {
    "Sahapedia": "https://www.sahapedia.org/significance-of-kolam-tamil-culture",
    "Laine 2013": "https://journals.openedition.org/anthrovision/607",
    "Nagarajan 2018": "https://global.oup.com/academic/product/feeding-a-thousand-souls-9780190858070",
    "Sangeet Natak Akademi": "https://sangeetnatak.gov.in/sections/ICH",
    "Gopalan 2024": "https://arxiv.org/abs/2304.14134",
    "Ascher 2002": "https://doi.org/10.1511/2002.13.56",
}


def cite(*names):
    return " ".join(f"[[{name}]({SOURCES[name]})]" for name in names)


WHY = f"""
- **To welcome.** Many families see a kolam at the door as a sign of good fortune, and believe it keeps harm out. {cite("Sahapedia")}
- **To give.** Ants, birds and insects eat the rice flour. The scholar Vijaya Nagarajan calls this "feeding a thousand souls". {cite("Nagarajan 2018")}
- **To mark the day.** Fridays and festivals get bigger kolams. In a house of mourning there is none. {cite("Laine 2013", "Sahapedia")}
- **To enjoy it.** In the month of Margazhi, from mid-December to mid-January, streets fill with kolams and neighborhoods hold contests, up to the harvest festival Pongal. {cite("Laine 2013")}
"""

WHO = f"""
Mostly women, in homes across Tamil Nadu and Puducherry and wherever Tamil families live. Girls start in a notebook and with small
kolams in the afternoon, beside a mother, an aunt or a neighbor. {cite("Laine 2013")}

Jain and Roman Catholic families draw kolams too, on special days. {cite("Sahapedia")} So do men: two brothers in Chennai,
Ravishankar and Surya VM, began in 2020 and [encourage others](https://thebetterindia.com/263547/). **Anyone may learn it.**

Do young people draw less? We looked for a survey and found none. Meenakshi, who draws dot kolams in Chennai,
[says](https://www.dtnext.in/news/chennai/bringing-back-chikku-kolams-by-conveying-social-messages) the many curves are difficult, so people choose simpler kolams or rangoli. That is one voice, not a number.

The practitioner Gayathri Ramachandran [writes](https://www.dailygood.org/story/2737/kolam-ritual-art-that-feeds-a-thousand-souls-every-day-gayathri-ramachandran/) that the line shows your mood: smooth on a calm day,
with kinks when your thoughts are elsewhere. Nobody's kolam looks quite like another's, just like handwriting.
"""

CHANGED = f"""
- **How old is it?** Nobody knows exactly. A 13th-century inscription mentions temple floors decorated with kolam, and the word
  is used for a floor drawing in a 16th-century text. Be careful with claims of "5,000 years". {cite("Sahapedia")}
- **What is it drawn with?** Rice flour is the ideal. Today many use stone or chalk powder, which costs less but feeds no one.
  There are also rollers, stencils, paint and stickers. {cite("Sahapedia", "Laine 2013")}
- **When?** Before dawn, and in some homes again before dusk. Jobs, school and flats with no doorstep leave less time and less floor. {cite("Laine 2013")}
"""

PATTERN = f"""
The dots are the **pulli**. In a **sikku kolam** the line loops around them, and Tamil tradition gives it three rules: {cite("Sahapedia")}

1. Every line closes: it comes back to where it began.
2. Every dot is inside a loop.
3. Two lines may cross, but never run on top of each other.

Often the whole kolam is **one** unbroken line, which takes planning and is a matter of pride. On a square grid of dots, a kolam can look the same
after a half turn or a quarter turn, and never after a third or a fifth of a turn. {cite("Gopalan 2024")} That is why this app does not offer 5-fold dot kolams.
Other kolams have no dots, or are filled with color. This app can make and read only the dot kind.
"""

REGIONS = f"""
| Name | Where |
|---|---|
| Kolam | Tamil Nadu, Puducherry, parts of Kerala |
| Pookalam (flowers) | Kerala |
| Muggu | Andhra Pradesh, Telangana |
| Rangoli, Rangole | Karnataka, Maharashtra |
| Alpana | West Bengal |
| Jhoti, Chita | Odisha |
| Mandana | Rajasthan |
| Sathiya | Gujarat |
| Chowkpurna | Uttar Pradesh |
| Aipan | Uttarakhand, Himachal Pradesh |

These are arts of their own, with their own materials and rules, and not local names for kolam. {cite("Sahapedia")}

India's national list of intangible cultural heritage, kept by the Sangeet Natak Akademi, includes kolam. {cite("Sangeet Natak Akademi")} It is not on UNESCO's list.
"""

WORDS = """
| Say | Tamil | It means |
|---|---|---|
| KOH-lum | கோலம் | the drawing; also "form" or "beauty" |
| PUL-lee | புள்ளி | a dot |
| SIK-koo | சிக்கு | tangle, knot: the line that loops around the dots |
| MAA-KOH-lum | மாக்கோலம் | kolam drawn with wet rice paste |
| VAA-sal | வாசல் | the doorway |
| KAA-vee | காவி | red earth, for the border |
| MAAR-ga-zhi | மார்கழி | the kolam month, mid-December to mid-January |
"""

TAMIL = """
#### கோலம்
கோலம் என்பது வீட்டு வாசலில் அரிசி மாவால் தரையில் வரையப்படும் ஓவியம். சூரிய உதயத்திற்கு முன் தரையைச் சுத்தம் செய்து, முதலில் புள்ளிகளை வைக்கிறார்கள்.
பிறகு ஒரே கோடு எல்லாப் புள்ளிகளையும் சுற்றி வந்து, தொடங்கிய இடத்திலேயே முடிகிறது. எறும்புகளும் பறவைகளும் அரிசி மாவை உண்கின்றன.
மாலைக்குள் கோலம் மறைந்துவிடும். அடுத்த நாள் காலை ஒரு புதிய கோலம் பிறக்கிறது.
"""

HINDI = """
#### कोलम
कोलम घर के दरवाज़े पर, ज़मीन पर, चावल के आटे से बनाया जाने वाला चित्र है। सूरज निकलने से पहले ज़मीन साफ़ की जाती है और पहले बिंदु रखे जाते हैं।
फिर एक ही रेखा सभी बिंदुओं के चारों ओर घूमकर वहीं लौट आती है, जहाँ से वह शुरू हुई थी। चींटियाँ और पक्षी चावल का आटा खाते हैं।
शाम तक कोलम मिट जाता है। अगली सुबह एक नया कोलम बनता है।
"""

QUIZ = [
    ("What is a kolam ideally drawn with?", ["Colored sand", "Rice flour", "Flower petals"], "Rice flour", "Ants and birds eat it, so the day begins with a gift."),
    ("What comes first in a dot kolam?", ["The line", "The border", "The dots"], "The dots", "They are called pulli. The line loops around them."),
    ("What happens to it by evening?", ["It is mostly gone", "It is painted over", "It is framed"], "It is mostly gone", "Feet, wind and ants carry it away, and the next morning there is a new one."),
]
