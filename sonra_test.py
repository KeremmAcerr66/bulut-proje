import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class YonlendirYok(HTTPRedirectHandler):
    def redirect_request(self, istek, akis, kod, ileti, baslik, yeni):
        return None


def istek_at(adres, sure=10):
    acici = build_opener(YonlendirYok)
    istek = Request(adres, method="GET")
    try:
        with acici.open(istek, timeout=sure) as yanit:
            govde = yanit.read().decode("utf-8", errors="replace")
            return yanit.status, yanit.headers, govde
    except HTTPError as hata:
        try:
            govde = hata.read().decode("utf-8", errors="replace")
            return hata.code, hata.headers, govde
        finally:
            hata.close()


def json_coz(govde):
    try:
        return json.loads(govde)
    except ValueError:
        return None


def tek_kontrol(adres, beklenen="", sure=10):
    taban = adres.rstrip("/")

    kod, baslik, govde = istek_at(f"{taban}/", sure)
    tur = baslik.get("Content-Type", "") if baslik else ""
    if kod != 200 or "text/html" not in tur or 'id="durum"' not in govde:
        return False, f"/ basarisiz: {kod}"

    kod, _, govde = istek_at(f"{taban}/saglik", sure)
    veri = json_coz(govde)
    if kod != 200 or not isinstance(veri, dict) or veri.get("durum") != "canli":
        return False, f"/saglik basarisiz: {kod}"

    kod, _, govde = istek_at(f"{taban}/hazir", sure)
    veri = json_coz(govde)
    if kod != 200 or not isinstance(veri, dict) or veri.get("hazir") is not True:
        return False, f"/hazir basarisiz: {kod}"

    kod, _, govde = istek_at(f"{taban}/surum", sure)
    veri = json_coz(govde)
    if kod != 200 or not isinstance(veri, dict) or not veri.get("surum"):
        return False, f"/surum basarisiz: {kod}"
    if beklenen and veri.get("surum") != beklenen:
        return False, f"surum uyusmadi: {veri.get('surum')} != {beklenen}"

    kod, baslik, _ = istek_at(f"{taban}/git/ornek", sure)
    konum = baslik.get("Location") if baslik else None
    if kod != 302 or not konum:
        return False, f"/git/ornek basarisiz: {kod}"

    return True, f"dogrulandi ({veri.get('surum')}, {veri.get('ortam')}, {veri.get('renk')})"


def dogrula(adres, beklenen="", deneme=12, bekle=5, sure=10):
    son_mesaj = "bilinmeyen hata"
    for tur in range(1, deneme + 1):
        try:
            gecti, mesaj = tek_kontrol(adres, beklenen, sure)
            if gecti:
                print(f"[TEST] Gecti ({tur}/{deneme}): {mesaj}")
                return True
            son_mesaj = mesaj
        except (URLError, TimeoutError, OSError) as hata:
            son_mesaj = str(hata)
        print(f"[TEST] Deneme {tur}/{deneme} basarisiz: {son_mesaj}")
        if tur < deneme and bekle > 0:
            time.sleep(bekle)
    print(f"[TEST] Sonuc basarisiz: {son_mesaj}")
    return False


def ana():
    adres = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HEDEF_ADRES", "")
    beklenen = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("BEKLENEN_SURUM", "")
    deneme = int(os.environ.get("TEST_DENEME", "12"))
    bekle = float(os.environ.get("TEST_BEKLE", "5"))
    if not adres:
        print("[TEST] HEDEF_ADRES gerekli")
        sys.exit(1)
    gecti = dogrula(adres, beklenen, deneme, bekle)
    sys.exit(0 if gecti else 1)


if __name__ == "__main__":
    ana()
