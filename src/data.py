"""
Structured static content for the site. Keeping copy and image references in
one module makes the pages easy to edit
"""

from __future__ import annotations

from src.config import get_settings

settings = get_settings()

# general contact info
CONTACT = {
    "phone": "0700 000 000",
    "phone_href": f"tel:{settings.phone_number}",
    "whatsapp": f"https://wa.me/{settings.username}",
    "email": f"{settings.email}",
    "email_href": f"mailto:{settings.email}",
    "hours_weekday": "Mon – Fri · 9:00am – 5:00pm",
    "hours_weekend": "Sat & Sun · 9:00am – 12:00pm",
    "location": "Nairobi, Kenya",
}

# categories map onto the compiled flash styles (success / danger / warning / info)
FLASH_STYLES = {
    "success": "success",
    "error": "danger",
    "warning": "warning",
    "info": "info",
}

FARMING_TIPS: tuple[str, ...] = (
    "Piglets need about 250 ml of colostrum in their first day. The first six hours matter most.",
    "A sow is due 114 days after service. Mark the date and prepare the farrowing pen a week early.",
    "Weigh pigs at the same time of day; gut fill can move a weight by a kilogram or more.",
    "Feed is most of your cost. Fixing spillage and overfeeding saves more than switching brands.",
    "A lactating sow drinks 20–35 litres a day. Check the drinker's flow, not just that it works.",
    "Standing still when you press her back is the clearest sign a sow is ready to breed.",
    "For gilts, breed on the second standing heat; they settle better and litter size improves.",
    "Offer creep feed from day seven so piglets learn to eat before weaning takes milk away.",
    "Piglets are born short of iron. Inject iron at three to five days if they cannot root in soil.",
    "If you clip teeth or dock tails, do it in the first three days while stress is lowest.",
    "Quarantine every new pig for at least 30 days; most herd disease walks in with a newcomer.",
    "Boots and hands move more disease than pigs do. Clean boots at the door before anything else.",
    "Pigs cannot sweat. Above 25 °C, add airflow, wet the floor and feed early or late.",
    "A boar above 25 °C loses libido and semen quality. Shade and cool him before blaming fertility.",
    "Score sows at weaning. A thin sow rebounds too slowly to breed on time; feed her back up.",
    "Rotate dewormer families each year; using one drug repeatedly selects resistant worms.",
    "Rats eat your feed and spread leptospirosis. Control rodents before adding another sow.",
    "Know your market's weight band; feeding pigs past it turns profit into expensive fat.",
    "Keep the sow that weans ten or more every time. One big litter is luck; five is a record.",
    "Record the poor litters too. Culling decisions need the failures, not only the successes.",
    "Never vaccinate sick, stressed or wormy pigs; the immune system has to answer the vaccine.",
    "Piglets shiver before they look cold. Keep the creep area at 28–32 °C in the first week.",
)
