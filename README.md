# finance-agent — Günlük BIST100 Analiz Ajanı

[![ledger](https://github.com/mehmedalipazar/finance-agent/actions/workflows/ledger.yml/badge.svg)](https://github.com/mehmedalipazar/finance-agent/actions/workflows/ledger.yml)

Hafta içi her sabah 10:30'da (TRT) çalışan otonom bir Claude Code rutini. BIST100'ü tarar,
günün 5 hisselik yatırım komitesi raporunu yazar ve önceki önerilerinin gerçekleşen
performansını **XU100'e göre (alfa)** ölçer. İnsan müdahalesi yoktur; rutin sonucu doğrudan
`main`'e push eder.

## Nasıl çalışır

1. **Veri** — borsa-mcp üzerinden kesinleşmiş kapanışlar, temel veriler ve teknik göstergeler çekilir.
2. **Defter** — fiyatlar, pozisyonlar, ağırlıklar, izleme tetikleri ve temettüler `data/` altındaki beş CSV'de tutulur.
3. **Ölçüm** — getiri ve alfa, model tarafından değil `scripts/compute_perf.py` tarafından deterministik hesaplanır; çıktı rapora aynen girer.
4. **Denetim** — `scripts/validate_ledger.py` defter kurallarını commit'ten önce, GitHub Actions ise her push'ta denetler. Hata varsa commit edilmez.
5. **Rapor** — `reports/YYYY-MM-DD-bist100.md`.

## Temel özellikler

| Alan | Uygulama |
|---|---|
| Satılan hisse | 60 seans izlenir; her kesimin maliyeti ölçülür |
| Manşet metrik | Açık + kapanmış tüm pozisyonlar |
| Paranın karşılığı | 1.000 TL model portföyü her gün hesaplanır |
| Kanıt standardı | Simetrik: ölçülemeyen vaka sayılmaz |
| Stop tetikleri | Tetik ufku tez ufkuyla uyumlu; günde en fazla 3 yeni tetik |
| Kurallar | Mekanik denetim + 47 test + CI |
| Temettü | Getiri temettü dahil; fiyat eşikleri ex-date'te kaydırılır |
| Günlük okuma | CSV'lerin tamamı yerine ~25 KB özet (`ledger_brief.py`) |
| Veri kesintisi | İkinci kanal (`fetch_closes.py`); defter aynı birincil kaynağın ikinci kanalıyla 660/660 doğrulandı |

## Repo yapısı

```
reports/      Günlük raporlar
data/         Defter: prices · positions · weights · triggers · dividends (CSV)
scripts/      compute_perf · ledger_brief · validate_ledger · fetch_closes · growth_leg
tests/        Script testleri
METHODOLOGY.md   Tek otoriter metodoloji
```

## Kullanım

Yalnızca Python 3 standart kütüphanesi gerekir.

```
python3 scripts/compute_perf.py              # performans: açık · realize · manşet · kesim maliyeti · model portföy
python3 scripts/ledger_brief.py              # günün defter özeti
python3 scripts/validate_ledger.py           # defter kuralları (HATA = 0 olmalı)
python3 scripts/fetch_closes.py --verify 10  # son 10 seansı ikinci kanalla karşılaştır
python3 scripts/fetch_closes.py --dividends  # temettü kayıtlarını ikinci kanalla karşılaştır
python3 scripts/growth_leg.py --help         # büyüme bacağı kararı (METHODOLOGY §5.3)
python3 -m unittest discover -s tests        # testler
```

Güncel performans rakamları her raporun "Gerçekleşen Performans" bölümündedir.
Yöntemin tamamı: [METHODOLOGY.md](METHODOLOGY.md)

---

**Yatırım tavsiyesi değildir.** Veriler kamuya açık kaynaklardan derlenmiştir ve hata
içerebilir; geçmiş performans geleceği garanti etmez.
