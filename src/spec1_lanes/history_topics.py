# @domain:   intelligence
# @module:   lanes_history_topics
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""The history lane's topics: what each one means and how it is searched and tagged.

Matthew's first list (2026-12-23). Each topic has a label, the search used for
Google News and the Internet Archive, and the words that tag any history
article with it. Labels are the operator's working definitions; change them
here. A topic is a subject to research, not a finding: a tag means the article
names it, nothing more.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Topic:
    key: str
    label: str
    news_query: str            # Google News search, always paired with Portland or Oregon
    archive_query: str         # Internet Archive title/subject words
    tag_terms: str             # regex; an article naming any of these gets the topic

    def matches(self, text: str) -> bool:
        return re.search(self.tag_terms, text, re.I) is not None


TOPICS: tuple[Topic, ...] = (
    Topic("lewis_clark", "Lewis and Clark", '"Lewis and Clark" Oregon history', "Lewis Clark expedition Columbia",
          r"\bLewis and Clark\b|\bCorps of Discovery\b"),
    Topic("coin_toss", "The 1845 coin toss that named Portland", 'Portland "coin toss" Lovejoy Pettygrove',
          "Lovejoy Pettygrove Portland", r"\bcoin toss\b|\bPortland Penny\b|\bPettygrove\b|\bLovejoy\b"),
    Topic("pioneers", "First pioneers and the Oregon Trail", '"Oregon Trail" pioneers Portland history',
          "Oregon Trail pioneers", r"\bOregon Trail\b|\bpioneers?\b|\bDonation Land\b|\bsettlers?\b"),
    Topic("early_industry", "Early industry, shipping and shipbuilding", 'Portland history shipbuilding OR "Kaiser shipyards"',
          "Portland shipbuilding Kaiser", r"\bshipbuild|\bshipyards?\b|\bKaiser\b|\bwaterfront\b|\bport of Portland\b"),
    Topic("gold_rush", "Gold rushes", 'Oregon "gold rush" history', "Oregon gold rush mining",
          r"\bgold rush\b|\bgold (?:mining|miners?|fields?)\b"),
    Topic("boom", "Economic boom and the railroads", 'Portland history railroad boom 1880s OR 1910s',
          "Portland railroad history", r"\brailroads?\b|\bboom\b|\bUnion Station\b"),
    Topic("worlds_fair", "1905 Lewis and Clark Exposition (World's Fair)", '"Lewis and Clark Exposition" 1905 Portland',
          "Lewis and Clark Centennial Exposition", r"\bLewis and Clark (?:Centennial )?Exposition\b|\bWorld'?s Fair\b|\b1905 Exposition\b"),
    Topic("crash", "The 1929 crash and the Depression", 'Portland "Great Depression" history', "Portland Depression 1930s",
          r"\bGreat Depression\b|\b1929 crash\b|\bstock market crash\b|\bHoovervilles?\b|\bWPA\b"),
    Topic("flood_rebuild", "The Vanport flood and the rebuild", 'Vanport flood 1948 Portland', "Vanport flood",
          r"\bVanport\b|\bflood(?:s|ed|ing)?\b"),
    Topic("bridges", "Bridges", 'Portland bridges history', "Portland bridges Willamette",
          r"\bbridges?\b"),
    Topic("lumber", "Lumber, timber and mills", 'Oregon lumber timber mills history', "Oregon lumber logging",
          r"\blumber\b|\btimber\b|\blogging\b|\bsawmills?\b|\bmills?\b"),
    Topic("dams", "Dams on the Columbia", 'Bonneville Dam OR "Columbia River dams" history', "Bonneville Dam Columbia River",
          r"\bdams?\b|\bBonneville\b|\bGrand Coulee\b|\bCelilo\b"),
    Topic("noir", "Portland noir: the vice and corruption era", 'Portland 1950s vice corruption history', "Portland vice crime 1950s",
          r"\bvice\b|\bcorruption\b|\bspeakeas(?:y|ies)\b|\bShanghai tunnels\b|\bbootleg"),
    Topic("prohibition_olcc", "Prohibition and the OLCC", 'Oregon Prohibition OR "Liquor Control Commission" history',
          "Oregon prohibition liquor", r"\bProhibition\b|\bOLCC\b|\bLiquor Control\b|\bKnox (?:Act|law)\b|\brum.?runn"),
    Topic("education", "Schools and colleges", 'Portland schools history', "Portland schools history",
          r"\bschools?\b|\bcollege\b|\buniversity\b|\bReed College\b|\bPortland State\b"),
    Topic("churches", "Churches and faith", 'Portland churches history', "Portland churches",
          r"\bchurch(?:es)?\b|\bcathedral\b|\bsynagogue\b|\btemple\b|\bcongregation\b"),
    Topic("medical", "Hospitals and medicine", 'Portland hospital history OHSU OR "Good Samaritan"', "Portland hospitals medical",
          r"\bhospitals?\b|\bmedical\b|\bOHSU\b|\bphysicians?\b|\bepidemic\b"),
    Topic("politics", "City politics", 'Portland city politics history mayor', "Portland politics mayor",
          r"\bmayor\b|\bcity council\b|\bcommissioners?\b|\belection\b|\bcharter\b"),
    Topic("crime", "Crime history", 'Portland crime history', "Portland crime",
          r"\bcrimes?\b|\bmurders?\b|\bgangs?\b|\btrial\b|\bheist\b"),
    Topic("punk", "Punk and the music scene", 'Portland punk history', "Portland punk music",
          r"\bpunk\b|\bWipers\b|\bSatyricon\b|\bmusic scene\b"),
    Topic("liberal", "Portland's turn progressive", 'Portland progressive politics history', "Portland progressive",
          r"\bprogressive\b|\bliberal\b|\bGoldschmidt\b|\bMcCall\b|\bland.use\b"),
    Topic("blazers", "Trail Blazers", '"Trail Blazers" history 1977', "Portland Trail Blazers",
          r"\bTrail ?Blazers\b|\bBlazermania\b|\bBill Walton\b"),
    Topic("hidden_bigots", "Hidden bigotry: exclusion laws, the Klan, redlining", 'Oregon "exclusion laws" OR Klan OR redlining Portland history',
          "Oregon Ku Klux Klan exclusion", r"\bexclusion laws?\b|\bKu Klux Klan\b|\bKKK\b|\bKlan\b|\bredlin|\bsundown town|\bsegregat"),
    Topic("west_hills", "West Hills", '"West Hills" Portland history Pittock', "Pittock Mansion West Hills",
          r"\bWest Hills\b|\bPittock\b|\bForest Park\b|\bWashington Park\b|\bCouncil Crest\b"),
    Topic("gus_van_sant", "Gus Van Sant and Portland film", '"Gus Van Sant" Portland', "Gus Van Sant",
          r"\bVan Sant\b|\bDrugstore Cowboy\b|\bMy Own Private Idaho\b|\bMala Noche\b"),
    Topic("chinese_restaurants", "Chinatown and Chinese restaurants", 'Portland Chinatown history restaurants', "Portland Chinatown",
          r"\bChinatown\b|\bChinese\b"),
    Topic("thai_restaurants", "Thai restaurants", 'Portland Thai restaurants history', "Portland Thai",
          r"\bThai\b"),
    Topic("pearl_district", "Pearl District", '"Pearl District" Portland history', "Pearl District Portland",
          r"\bPearl District\b|\bthe Pearl\b|\bNorthwest Industrial\b|\brailyards?\b"),
    Topic("jade_district", "Jade District", '"Jade District" Portland', "Jade District Portland",
          r"\bJade District\b|\b82nd Avenue\b"),
    Topic("refugees", "Refugee and immigrant communities", 'Portland refugees immigrants history', "Portland immigrants",
          r"\brefugees?\b|\bimmigrants?\b|\bresettle"),
    Topic("gentrification", "Gentrification and displacement", 'Portland gentrification history', "Portland gentrification",
          r"\bgentrif|\bdisplace|\burban renewal\b"),
    Topic("black_portland", "Black Portland: Albina, Vanport and displacement", 'Black Portland history Albina',
          "Albina Portland Black history",
          r"\bAlbina\b|\bBlack (?:Portland|Oregonians?|community|history|residents?)\b"
          r"|\bAfrican American\b|\bWilliams Avenue\b"),
)

BY_KEY = {t.key: t for t in TOPICS}


def topics_for(text: str) -> list[str]:
    """Every topic whose words the text names, in list order."""
    return [t.key for t in TOPICS if t.matches(text)]
