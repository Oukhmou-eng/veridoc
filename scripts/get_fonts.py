"""Télécharge des polices libres (Google Fonts, licences OFL / Apache / UFL) dans data/fonts.

Le lecteur OCR apprend sur des lignes écrites dans ces polices (et celles déjà installées sur le système),
pour lire des factures qui n'utilisent pas Helvetica / Times / Courier.

    python scripts/get_fonts.py        # ≈ 60 Mo
"""

from __future__ import annotations

import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "fonts"
BASE = "https://raw.githubusercontent.com/google/fonts/main/"
FONTS = [
    "ofl/roboto/Roboto[wdth,wght].ttf",
    "ofl/roboto/Roboto-Italic[wdth,wght].ttf",
    "ofl/opensans/OpenSans[wdth,wght].ttf",
    "ofl/opensans/OpenSans-Italic[wdth,wght].ttf",
    "ofl/lato/Lato-Regular.ttf",
    "ofl/lato/Lato-Bold.ttf",
    "ofl/lato/Lato-Italic.ttf",
    "ofl/lato/Lato-BoldItalic.ttf",
    "ofl/lato/Lato-Light.ttf",
    "ofl/lato/Lato-Medium.ttf",
    "ofl/montserrat/Montserrat[wght].ttf",
    "ofl/montserrat/Montserrat-Italic[wght].ttf",
    "ofl/sourceserif4/SourceSerif4[opsz,wght].ttf",
    "ofl/sourceserif4/SourceSerif4-Italic[opsz,wght].ttf",
    "ofl/merriweather/Merriweather[opsz,wdth,wght].ttf",
    "ofl/merriweather/Merriweather-Italic[opsz,wdth,wght].ttf",
    "ofl/ebgaramond/EBGaramond[wght].ttf",
    "ofl/ebgaramond/EBGaramond-Italic[wght].ttf",
    "ofl/playfairdisplay/PlayfairDisplay[wght].ttf",
    "ofl/playfairdisplay/PlayfairDisplay-Italic[wght].ttf",
    "ofl/poppins/Poppins-Regular.ttf",
    "ofl/poppins/Poppins-Bold.ttf",
    "ofl/poppins/Poppins-Italic.ttf",
    "ofl/poppins/Poppins-BoldItalic.ttf",
    "ofl/poppins/Poppins-Light.ttf",
    "ofl/poppins/Poppins-Medium.ttf",
    "ofl/raleway/Raleway[wght].ttf",
    "ofl/raleway/Raleway-Italic[wght].ttf",
    "ofl/nunito/Nunito[wght].ttf",
    "ofl/nunito/Nunito-Italic[wght].ttf",
    "ofl/notosans/NotoSans[wdth,wght].ttf",
    "ofl/notosans/NotoSans-Italic[wdth,wght].ttf",
    "ofl/notoserif/NotoSerif[wdth,wght].ttf",
    "ofl/notoserif/NotoSerif-Italic[wdth,wght].ttf",
    "ofl/worksans/WorkSans[wght].ttf",
    "ofl/worksans/WorkSans-Italic[wght].ttf",
    "ofl/librebaskerville/LibreBaskerville[wght].ttf",
    "ofl/librebaskerville/LibreBaskerville-Italic[wght].ttf",
    "ofl/lora/Lora[wght].ttf",
    "ofl/lora/Lora-Italic[wght].ttf",
    "ofl/oswald/Oswald[wght].ttf",
    "ofl/robotocondensed/RobotoCondensed[wght].ttf",
    "ofl/robotocondensed/RobotoCondensed-Italic[wght].ttf",
    "ofl/robotomono/RobotoMono[wght].ttf",
    "ofl/robotomono/RobotoMono-Italic[wght].ttf",
    "ufl/ubuntu/Ubuntu-Regular.ttf",
    "ufl/ubuntu/Ubuntu-Bold.ttf",
    "ufl/ubuntu/Ubuntu-Italic.ttf",
    "ufl/ubuntu/Ubuntu-BoldItalic.ttf",
    "ufl/ubuntu/Ubuntu-Light.ttf",
    "ufl/ubuntu/Ubuntu-Medium.ttf",
    "ofl/cabin/Cabin[wdth,wght].ttf",
    "ofl/cabin/Cabin-Italic[wdth,wght].ttf",
    "ofl/barlow/Barlow-Regular.ttf",
    "ofl/barlow/Barlow-Bold.ttf",
    "ofl/barlow/Barlow-Italic.ttf",
    "ofl/barlow/Barlow-BoldItalic.ttf",
    "ofl/barlow/Barlow-Light.ttf",
    "ofl/barlow/Barlow-Medium.ttf",
    "ofl/barlowcondensed/BarlowCondensed-Regular.ttf",
    "ofl/barlowcondensed/BarlowCondensed-Bold.ttf",
    "ofl/barlowcondensed/BarlowCondensed-Italic.ttf",
    "ofl/barlowcondensed/BarlowCondensed-BoldItalic.ttf",
    "ofl/barlowcondensed/BarlowCondensed-Light.ttf",
    "ofl/barlowcondensed/BarlowCondensed-Medium.ttf",
    "ofl/firasans/FiraSans-Regular.ttf",
    "ofl/firasans/FiraSans-Bold.ttf",
    "ofl/firasans/FiraSans-Italic.ttf",
    "ofl/firasans/FiraSans-BoldItalic.ttf",
    "ofl/firasans/FiraSans-Light.ttf",
    "ofl/firasans/FiraSans-Medium.ttf",
    "ofl/ibmplexsans/IBMPlexSans[wdth,wght].ttf",
    "ofl/ibmplexsans/IBMPlexSans-Italic[wdth,wght].ttf",
    "ofl/ibmplexserif/IBMPlexSerif-Regular.ttf",
    "ofl/ibmplexserif/IBMPlexSerif-Bold.ttf",
    "ofl/ibmplexserif/IBMPlexSerif-Italic.ttf",
    "ofl/ibmplexserif/IBMPlexSerif-BoldItalic.ttf",
    "ofl/ibmplexserif/IBMPlexSerif-Light.ttf",
    "ofl/ibmplexserif/IBMPlexSerif-Medium.ttf",
    "ofl/ibmplexmono/IBMPlexMono-Regular.ttf",
    "ofl/ibmplexmono/IBMPlexMono-Bold.ttf",
    "ofl/ibmplexmono/IBMPlexMono-Italic.ttf",
    "ofl/ibmplexmono/IBMPlexMono-BoldItalic.ttf",
    "ofl/ibmplexmono/IBMPlexMono-Light.ttf",
    "ofl/ibmplexmono/IBMPlexMono-Medium.ttf",
    "ofl/crimsontext/CrimsonText-Regular.ttf",
    "ofl/crimsontext/CrimsonText-Bold.ttf",
    "ofl/crimsontext/CrimsonText-Italic.ttf",
    "ofl/crimsontext/CrimsonText-BoldItalic.ttf",
    "ofl/cormorantgaramond/CormorantGaramond[wght].ttf",
    "ofl/cormorantgaramond/CormorantGaramond-Italic[wght].ttf",
    "ofl/dmsans/DMSans[opsz,wght].ttf",
    "ofl/dmsans/DMSans-Italic[opsz,wght].ttf",
    "ofl/karla/Karla[wght].ttf",
    "ofl/karla/Karla-Italic[wght].ttf",
    "ofl/rubik/Rubik[wght].ttf",
    "ofl/rubik/Rubik-Italic[wght].ttf",
    "ofl/mulish/Mulish[wght].ttf",
    "ofl/mulish/Mulish-Italic[wght].ttf",
    "ofl/archivo/Archivo[wdth,wght].ttf",
    "ofl/archivo/Archivo-Italic[wdth,wght].ttf",
    "ofl/librefranklin/LibreFranklin[wght].ttf",
    "ofl/librefranklin/LibreFranklin-Italic[wght].ttf",
    "ofl/sourcesans3/SourceSans3[wght].ttf",
    "ofl/sourcesans3/SourceSans3-Italic[wght].ttf",
    "ofl/titilliumweb/TitilliumWeb-Regular.ttf",
    "ofl/titilliumweb/TitilliumWeb-Bold.ttf",
    "ofl/titilliumweb/TitilliumWeb-Italic.ttf",
    "ofl/titilliumweb/TitilliumWeb-BoldItalic.ttf",
    "ofl/titilliumweb/TitilliumWeb-Light.ttf",
    "ofl/josefinsans/JosefinSans[wght].ttf",
    "ofl/josefinsans/JosefinSans-Italic[wght].ttf",
    "ofl/courierprime/CourierPrime-Regular.ttf",
    "ofl/courierprime/CourierPrime-Bold.ttf",
    "ofl/courierprime/CourierPrime-Italic.ttf",
    "ofl/courierprime/CourierPrime-BoldItalic.ttf",
    "apache/specialelite/SpecialElite-Regular.ttf",
    "ofl/publicsans/PublicSans[wght].ttf",
    "ofl/publicsans/PublicSans-Italic[wght].ttf",
    "ofl/manrope/Manrope[wght].ttf",
    "ofl/bitter/Bitter[wght].ttf",
    "ofl/bitter/Bitter-Italic[wght].ttf",
    "ofl/zillaslab/ZillaSlab-Regular.ttf",
    "ofl/zillaslab/ZillaSlab-Bold.ttf",
    "ofl/zillaslab/ZillaSlab-Italic.ttf",
    "ofl/zillaslab/ZillaSlab-BoldItalic.ttf",
    "ofl/zillaslab/ZillaSlab-Light.ttf",
    "ofl/zillaslab/ZillaSlab-Medium.ttf",
    "apache/robotoslab/RobotoSlab[wght].ttf",
    "ofl/arvo/Arvo-Regular.ttf",
    "ofl/arvo/Arvo-Bold.ttf",
    "ofl/arvo/Arvo-Italic.ttf",
    "ofl/arvo/Arvo-BoldItalic.ttf",
    "ofl/alegreya/Alegreya[wght].ttf",
    "ofl/alegreya/Alegreya-Italic[wght].ttf",
    "ofl/vollkorn/Vollkorn[wght].ttf",
    "ofl/vollkorn/Vollkorn-Italic[wght].ttf",
    "ofl/spectral/Spectral-Regular.ttf",
    "ofl/spectral/Spectral-Bold.ttf",
    "ofl/spectral/Spectral-Italic.ttf",
    "ofl/spectral/Spectral-BoldItalic.ttf",
    "ofl/spectral/Spectral-Light.ttf",
    "ofl/spectral/Spectral-Medium.ttf",
    "ofl/inconsolata/Inconsolata[wdth,wght].ttf",
    "ofl/asap/Asap[wdth,wght].ttf",
    "ofl/asap/Asap-Italic[wdth,wght].ttf",
    "ofl/hind/Hind-Regular.ttf",
    "ofl/hind/Hind-Bold.ttf",
    "ofl/hind/Hind-Light.ttf",
    "ofl/hind/Hind-Medium.ttf",
    "ofl/heebo/Heebo[wght].ttf",
    "ofl/anton/Anton-Regular.ttf",
    "ofl/bebasneue/BebasNeue-Regular.ttf",
    "ofl/exo2/Exo2[wght].ttf",
    "ofl/exo2/Exo2-Italic[wght].ttf",
    "ofl/overpass/Overpass[wght].ttf",
    "ofl/overpass/Overpass-Italic[wght].ttf",
    "ofl/abel/Abel-Regular.ttf",
    "ofl/quicksand/Quicksand[wght].ttf",
    "ofl/spacegrotesk/SpaceGrotesk[wght].ttf",
]


def fetch(path: str) -> str | None:
    dest = OUT / path.split("/")[-1]
    if dest.exists() and dest.stat().st_size > 1000:
        return None
    try:
        with urllib.request.urlopen(BASE + urllib.parse.quote(path), timeout=60) as r:
            dest.write_bytes(r.read())
        return None
    except Exception as e:  # une police manquante n'empêche pas les autres
        return f"{path} : {e}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as ex:
        errors = [e for e in ex.map(fetch, FONTS) if e]
    for e in errors:
        print("échec", e, file=sys.stderr)
    n = len(list(OUT.glob("*.ttf")))
    print(f"{n} polices dans {OUT}")


if __name__ == "__main__":
    main()
