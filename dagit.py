import json
import os
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import sonra_test


HATA_DURUM = {
    "build_failed",
    "update_failed",
    "pre_deploy_failed",
    "canceled",
    "deactivated",
}


def servis_bul(kanca):
    eslesme = re.search(r"(srv-[a-zA-Z0-9]+)", kanca or "")
    return eslesme.group(1) if eslesme else ""


def api_istek(adres, anahtar, yontem="GET", veri=None, sure=20):
    baslik = {
        "Authorization": f"Bearer {anahtar}",
        "Accept": "application/json",
    }
    govde = None
    if veri is not None:
        govde = json.dumps(veri).encode("utf-8")
        baslik["Content-Type"] = "application/json"
    elif yontem in ("POST", "PUT", "PATCH"):
        govde = b""
    istek = Request(adres, data=govde, headers=baslik, method=yontem)
    try:
        with urlopen(istek, timeout=sure) as yanit:
            metin = yanit.read().decode("utf-8", errors="replace")
            return yanit.status, json.loads(metin) if metin else {}
    except HTTPError as hata:
        try:
            metin = hata.read().decode("utf-8", errors="replace")
        finally:
            hata.close()
        try:
            cozuldu = json.loads(metin) if metin else {}
        except ValueError:
            cozuldu = {"hata": metin}
        return hata.code, cozuldu
    except (URLError, TimeoutError, OSError) as hata:
        return 0, {"hata": str(hata)}


def dagitim_oku(oge):
    if isinstance(oge, dict) and isinstance(oge.get("deploy"), dict):
        return oge["deploy"]
    return oge if isinstance(oge, dict) else {}


def son_canli_bul(api, servis, anahtar):
    adres = f"{api.rstrip('/')}/services/{servis}/deploys?limit=10"
    kod, veri = api_istek(adres, anahtar)
    if kod != 200 or not isinstance(veri, list):
        return None
    for oge in veri:
        kayit = dagitim_oku(oge)
        if kayit.get("status") == "live" and kayit.get("id"):
            return kayit["id"]
    return None


def son_dagitim_bul(api, servis, anahtar, haric=None):
    adres = f"{api.rstrip('/')}/services/{servis}/deploys?limit=1"
    kod, veri = api_istek(adres, anahtar)
    if kod != 200 or not isinstance(veri, list) or not veri:
        return None
    dagitim_no = dagitim_oku(veri[0]).get("id")
    if dagitim_no and dagitim_no != haric:
        return dagitim_no
    return None


def kanca_adresi_kur(kanca, imaj=""):
    if not imaj:
        return kanca
    ayrac = "&" if "?" in kanca else "?"
    return f"{kanca}{ayrac}imgURL={quote(imaj, safe='')}"


def kanca_tetikle(kanca, imaj="", sure=20):
    adres = kanca_adresi_kur(kanca, imaj)
    istek = Request(adres, method="POST")
    try:
        with urlopen(istek, timeout=sure) as yanit:
            metin = yanit.read().decode("utf-8", errors="replace")
            veri = json.loads(metin) if metin else {}
            dagitim = dagitim_oku(veri)
            return yanit.status in (200, 202), dagitim.get("id")
    except HTTPError as hata:
        hata.close()
        print(f"[DAGIT] Kanca hatasi: {hata}")
        return False, None
    except (URLError, ValueError, OSError) as hata:
        print(f"[DAGIT] Kanca hatasi: {hata}")
        return False, None


def dagitim_iptal(api, servis, dagitim_no, anahtar):
    adres = f"{api.rstrip('/')}/services/{servis}/deploys/{dagitim_no}/cancel"
    kod, veri = api_istek(adres, anahtar, yontem="POST")
    if kod in (200, 201, 202):
        print(f"[DAGIT] Takilan dagitim iptal edildi: {dagitim_no}")
        return True
    print(f"[DAGIT] Iptal edilemedi ({dagitim_no}): {kod} {veri}")
    return False


def dagitim_bekle(api, servis, dagitim_no, anahtar, bekle=5, asim=240):
    baslangic = time.monotonic()
    son_yaz = baslangic - 30
    son_durum = None
    adres = f"{api.rstrip('/')}/services/{servis}/deploys/{dagitim_no}"
    while True:
        simdi = time.monotonic()
        kod, veri = api_istek(adres, anahtar)
        if kod == 200:
            durum = dagitim_oku(veri).get("status", "")
            if durum != son_durum or simdi - son_yaz >= 30:
                print(f"[DAGIT] Durum ({dagitim_no}): {durum}")
                son_durum = durum
                son_yaz = simdi
            if durum == "live":
                return True
            if durum in HATA_DURUM:
                return False
        elif simdi - son_yaz >= 30:
            print(f"[DAGIT] API yaniti ({dagitim_no}): {kod}")
            son_yaz = simdi
        if simdi - baslangic >= asim:
            print(f"[DAGIT] Zaman asimi ({dagitim_no})")
            dagitim_iptal(api, servis, dagitim_no, anahtar)
            return False
        if bekle > 0:
            time.sleep(bekle)


def geri_al(api, servis, onceki, anahtar, bekle=5, asim=240):
    print(f"[GERI-AL] Onceki surume donuluyor: {onceki}")
    adres = f"{api.rstrip('/')}/services/{servis}/rollback"
    kod, veri = api_istek(adres, anahtar, yontem="POST", veri={"deployId": onceki})
    if kod not in (200, 201, 202):
        print(f"[GERI-AL] API hatasi: {kod} {veri}")
        return False
    yeni_no = dagitim_oku(veri).get("id")
    if yeni_no:
        return dagitim_bekle(api, servis, yeni_no, anahtar, bekle, asim)
    return True


def dagit_ve_dogrula(
    kanca,
    anahtar,
    servis,
    hedef,
    imaj="",
    beklenen="",
    api="https://api.render.com/v1",
    bekle=5,
    asim=240,
    test_deneme=12,
    test_bekle=5,
):
    onceki = son_canli_bul(api, servis, anahtar)
    print(f"[DAGIT] Onceki canli dagitim: {onceki or 'yok'}")

    tetik, yeni = kanca_tetikle(kanca, imaj)
    if not tetik:
        print("[DAGIT] Render deploy hook tetiklenemedi")
        return False

    if not yeni:
        for _ in range(3):
            yeni = son_dagitim_bul(api, servis, anahtar, onceki)
            if yeni:
                break
            if bekle > 0:
                time.sleep(bekle)
    print(f"[DAGIT] Yeni dagitim basladi: {yeni or 'bilinmiyor'}")

    canli = dagitim_bekle(api, servis, yeni, anahtar, bekle, asim) if yeni else False
    gecti = False
    if canli:
        gecti = sonra_test.dogrula(hedef, beklenen, test_deneme, test_bekle)

    if canli and gecti:
        print("[DAGIT] Dagitim ve dogrulama basarili")
        return True

    print("[DAGIT] Dogrulama veya dagitim basarisiz")
    if onceki:
        su_an = son_canli_bul(api, servis, anahtar)
        if not canli and su_an == onceki:
            print(f"[GERI-AL] Onceki surum zaten canli: {onceki}")
        else:
            dondu = geri_al(api, servis, onceki, anahtar, bekle, asim)
            print(f"[GERI-AL] Sonuc: {'basarili' if dondu else 'basarisiz'}")
    else:
        print("[GERI-AL] Donulecek onceki canli dagitim yok")
    return False


def ana():
    kanca = os.environ.get("RENDER_KANCA", "")
    anahtar = os.environ.get("RENDER_ANAHTAR", "")
    servis = os.environ.get("RENDER_SERVIS", "") or servis_bul(kanca)
    hedef = os.environ.get("HEDEF_ADRES", "")
    imaj = os.environ.get("IMAJ_OZET", "")
    beklenen = os.environ.get("BEKLENEN_SURUM", "")
    api = os.environ.get("RENDER_API", "https://api.render.com/v1")
    bekle = float(os.environ.get("BEKLE_SN", "5"))
    asim = float(os.environ.get("ZAMAN_ASIMI", "240"))
    test_deneme = int(os.environ.get("TEST_DENEME", "12"))
    test_bekle = float(os.environ.get("TEST_BEKLE", "5"))

    if not (kanca and anahtar and servis and hedef):
        print("[DAGIT] Eksik ortam degiskeni")
        sys.exit(1)

    basarili = dagit_ve_dogrula(
        kanca=kanca,
        anahtar=anahtar,
        servis=servis,
        hedef=hedef,
        imaj=imaj,
        beklenen=beklenen,
        api=api,
        bekle=bekle,
        asim=asim,
        test_deneme=test_deneme,
        test_bekle=test_bekle,
    )
    sys.exit(0 if basarili else 1)


if __name__ == "__main__":
    ana()
