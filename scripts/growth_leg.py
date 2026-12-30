#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
finance-agent v2 — §5.3 büyüme bacağı kararı (METHODOLOGY §5.3).

Neden var: TMS 29 uygulayan şirketlerde bir raporun karşılaştırma sütunu zaten raporlama
dönemi parasına taşınır, yani aynı raporun iki sütunu arasındaki YoY REELDİR. Eski kural bu
farktan bir kez daha TÜFE düşüyordu ve fiilen ~+%30 reel büyüme eşiği koyuyordu.

Kullanım:
  python3 scripts/growth_leg.py --cur 59025 --prior 18161 --sinif tms29 --ayni-rapor
  python3 scripts/growth_leg.py --prior 18161 --prior-ilk 13747 --tufe 32.11

Çıkış kodu: 0 GEÇTİ · 1 KALDI · 2 ÖLÇÜLEMEDİ · 3 KAPSAM DIŞI (banka/sigorta: EPS beat)
"""
import argparse
import sys

GECTI, KALDI, OLCULEMEDI, KAPSAM_DISI = "GEÇTİ", "KALDI", "ÖLÇÜLEMEDİ", "KAPSAM DIŞI"
EXIT_CODE = {GECTI: 0, KALDI: 1, OLCULEMEDI: 2, KAPSAM_DISI: 3}


def growth_leg(cur, prior, sinif="tms29", ayni_rapor=False):
    """Faaliyet kârı bacağı: cari ve önceki yıl aynı dönem sütunları, kümülatif."""
    if sinif == "finansal":
        return KAPSAM_DISI  # banka/sigorta: §5.3 KAP-teyitli EPS beat ile ölçülür
    if sinif != "tms29" or not ayni_rapor:
        return OLCULEMEDI  # döviz fonksiyonel, kapsamı belirsiz veya karışık para
    if prior <= 0:
        return GECTI if cur > 0 else KALDI  # zarardan kâra dönüş
    return GECTI if cur > prior else KALDI


def column_restated(prior_simdi, prior_ilk, tufe_yoy, tol_pp=1.0):
    """Önceki yıl sütunu ilk açıklanan rakama göre TÜFE oranında taşındı mı?"""
    if prior_ilk == 0:
        return False
    oran = prior_simdi / prior_ilk
    return abs((oran - 1) * 100 - tufe_yoy) <= tol_pp


def main():
    ap = argparse.ArgumentParser(description="METHODOLOGY §5.3 büyüme bacağı kararı")
    ap.add_argument("--cur", type=float, help="cari dönem kümülatif faaliyet kârı")
    ap.add_argument("--prior", type=float, required=True, help="önceki yıl aynı dönem sütunu")
    ap.add_argument("--sinif", choices=["tms29", "finansal", "doviz", "belirsiz"], default="belirsiz")
    ap.add_argument("--ayni-rapor", action="store_true",
                    help="iki sütun aynı raporun karşılaştırması (bkz. §5.3)")
    ap.add_argument("--prior-ilk", type=float, help="önceki yıl sütununun ilk açıklanan değeri")
    ap.add_argument("--tufe", type=float, help="raporlama dönemi sonu TÜFE YoY (%%)")
    args = ap.parse_args()

    if args.prior_ilk is not None and args.tufe is not None:
        ok = column_restated(args.prior, args.prior_ilk, args.tufe)
        print(f"SÜTUN PARASI: oran {args.prior / args.prior_ilk:.4f}, TÜFE %{args.tufe:g} → "
              + ("yeni parada" if ok else "yeni parada DEĞİL"))
        sys.exit(0 if ok else 2)
    if args.cur is None:
        ap.error("--cur gerekli (ya da --prior-ilk ve --tufe ile sütun kontrolü yapın)")

    sonuc = growth_leg(args.cur, args.prior, args.sinif, args.ayni_rapor)
    yoy = f"YoY {(args.cur / args.prior - 1) * 100:+.1f}% · " if args.prior > 0 else ""
    print(f"§5.3: {yoy}sınıf {args.sinif} · {sonuc}")
    sys.exit(EXIT_CODE[sonuc])


if __name__ == "__main__":
    main()
