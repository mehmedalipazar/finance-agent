# -*- coding: utf-8 -*-
"""
finance-agent v2 — script testleri (yalnızca stdlib; `python3 -m unittest discover -s tests`).

Her test, 2026-09-21 incelemesinde bulunan somut bir hatayı ya da v1 kök sebebini kilitler:
sentetik bir defter kurulur, script `--root` ile o deftere karşı çalıştırılır.
"""
import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ledger as L  # noqa: E402
import growth_leg as G  # noqa: E402

POS_COLS = ["ticker", "sector", "entry_date", "report_price", "entry_close", "initial_stop",
            "current_stop", "initial_target", "status", "exit_date", "exit_close", "exit_reason"]


def weekdays(start, n):
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


D = weekdays("2026-01-05", 8)


class Ledger:
    """Geçici, geçerli bir örnek defter: AAA açık, BBB D[3]'te kapanmış ve izlenmeye devam ediyor."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="fa2-test-"))
        (self.root / "data").mkdir()
        (self.root / "reports").mkdir()
        self.prices = ([(d, "XU100", 100.0) for d in D]
                       + [(d, "AAA", 100.0 + i) for i, d in enumerate(D)]
                       + [(d, "BBB", [50, 49, 47, 45, 46, 48, 50, 52][i]) for i, d in enumerate(D)])
        self.positions = [
            dict(ticker="AAA", sector="X", entry_date=D[0], report_price=100, entry_close=100,
                 initial_stop=85, current_stop=85, initial_target=140, status="open"),
            dict(ticker="BBB", sector="Y", entry_date=D[0], report_price=50, entry_close=50,
                 initial_stop=46, current_stop=46, initial_target=70, status="closed",
                 exit_date=D[3], exit_close=45, exit_reason="stop"),
        ]
        self.weights = [(D[0], "AAA", 50, 50, "kurulus"), (D[0], "BBB", 30, 30, "kurulus"),
                        (D[0], "CASH", 20, 20, "kurulus"),
                        (D[4], "AAA", 50, 0, "tetik yok"), (D[4], "BBB", 0, -30, "stop kesimi"),
                        (D[4], "CASH", 50, 30, "kesimden bosalan")]
        self.triggers = [(D[0], "AAA", "3 ardisik settled <85", "tam kesim", "active", ""),
                         (D[0], "BBB", "settled <46", "tam kesim", "fired", "D3")]
        self.dividends = None  # None → dividends.csv YOK (temettü kaydı olmayan defter geçerlidir)
        self.flush()

    def flush(self):
        def dump(name, header, rows):
            with open(self.root / "data" / name, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(header)
                w.writerows(rows)
        dump("prices.csv", ["date", "ticker", "close"], self.prices)
        dump("positions.csv", POS_COLS, [[p.get(c, "") for c in POS_COLS] for p in self.positions])
        dump("weights.csv", ["date", "ticker", "weight_pct", "delta_pp", "trigger"], self.weights)
        dump("triggers.csv", ["date_set", "scope", "condition", "action", "status", "notes"], self.triggers)
        if self.dividends is not None:
            dump("dividends.csv", L.DIV_COLS, self.dividends)

    def run(self, script, *args):
        p = subprocess.run([sys.executable, str(SCRIPTS / script), "--root", str(self.root), *args],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.lg = Ledger()
        self.addCleanup(self.lg.close)

    def validate(self, *args):
        return self.lg.run("validate_ledger.py", "--no-git", *args)


class ComputePerf(Base):
    def test_headline_counts_closed_positions(self):
        """v1 hatası: manşet yalnızca açık pozisyonları sayıyordu."""
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("**Alınmış tüm pozisyonlar (2):**", out)

    def test_cut_on_as_of_is_pending_not_violation(self):
        """Çıkışı as-of seansında olan kesim §6.2 ihlali DEĞİLDİR (09-21 VAKBN sahte alarmı)."""
        self.lg.positions[1].update(exit_date=D[-1], exit_close=52)
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("henüz ölçülemez (BBB", out)
        self.assertNotIn("ihlali, VERİ EKSİĞİ", out)

    def test_untracked_cut_is_a_violation(self):
        """v1 kök sebebi: çıkan ismin fiyatı defterden düşerse kesim ölçülemez → ihlal."""
        self.lg.prices = [r for r in self.lg.prices if not (r[1] == "BBB" and r[0] > D[3])]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("1 kesim ölçülemedi (BBB", out)
        self.assertIn("METHODOLOGY §6.2 ihlali", out)

    def test_hold_leg_benchmark_stops_with_the_stock(self):
        """İzleme D[5]'te kesilmişse XU100 bacağı da D[5]'te durur (as-of'a uzamaz)."""
        self.lg.prices = [r for r in self.lg.prices if not (r[1] == "BBB" and r[0] > D[5])]
        # izleme bittikten SONRA endeks ikiye katlanıyor: eski kod bunu "tutsaydık" alfasına yazardı
        self.lg.prices = [(d, t, 200.0 if t == "XU100" and d > D[5] else c) for d, t, c in self.lg.prices]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        row = next(l for l in out.splitlines() if l.startswith("| BBB") and "pp" in l)
        # giriş 50 → D[5] 48 = −%4,00; XU100 D[0]→D[5] = %0 → tutsaydık alfa −%4,00
        self.assertIn("−%4,00", row)
        self.assertIn(f"48,00 ({D[5]})", row)
        self.assertIn(f"izleme {D[5]}'de kesilmiş (2/60 seans)", out)

    def test_model_portfolio_trades_only_on_weight_change(self):
        """§E: Δ=0 gününde yeniden dengeleme YOK (günlük dengeleme 1.125 TL verirdi)."""
        self.lg.prices = ([(d, "XU100", 100.0) for d in D[:3]]
                          + [(D[0], "AAA", 100.0), (D[1], "AAA", 200.0), (D[2], "AAA", 100.0)])
        self.lg.positions = self.lg.positions[:1]
        self.lg.weights = [(d, t, w, dl, "x") for d, dl in ((D[0], 50), (D[1], 0), (D[2], 0))
                           for t, w in (("AAA", 50), ("CASH", 50))]
        self.lg.triggers = self.lg.triggers[:1]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("**1.000 TL → 1.000 TL**", out)

    def test_runs_without_open_positions(self):
        self.lg.positions = self.lg.positions[1:]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("*Açık pozisyon yok.*", out)

    def test_dividend_is_not_a_loss(self):
        """§4.5: 09-16'da BIMAS 2,50 TL temettü dağıttı; defter ex-date düşüşünü KAYIP yazmıştı."""
        self.lg.dividends = [(D[2], "AAA", 5, "iki kaynak")]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        row = next(l for l in out.splitlines() if l.startswith("| AAA"))
        self.assertIn("+%12,00", row)  # giriş 100 → 107 + 5 temettü (temettüsüz +%7,00)
        self.assertIn(f"**Temettü dahil (brüt, METHODOLOGY §4.5):** AAA {D[2]} 5,00 TL (+5,00pp)", out)

    def test_no_dividend_record_means_unchanged_output(self):
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Temettü", out)
        self.assertIn("| AAA | " + D[0] + " | 100,00 | 107,00 | +%7,00 |", out)

    def test_dividend_is_earned_only_while_holding(self):
        """Giriş kapanışta yapılır: ex-date'te açılan pozisyon o temettüyü ALMAZ. Çıkış SONRASI
        temettü yalnızca 'tutsaydık' bacağına girer — yoksa kesim temettü kadar haksız doğru görünür."""
        self.lg.dividends = [(D[0], "BBB", 1, "k"), (D[5], "BBB", 2, "k")]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        row = next(l for l in out.splitlines() if l.startswith("| BBB") and "pp" in l)
        self.assertIn("−%10,00", row)   # realize 50 → 45: giriş günü temettüsü sayılmadı
        self.assertIn("+%8,00", row)    # tutsaydık (52 + 2) / 50 (temettüsüz +%4,00)
        self.assertIn("−18,00pp", row)
        self.assertIn(f"çıkış SONRASI temettü (brüt, METHODOLOGY §4.5):** BBB {D[5]} 2,00 TL", out)

    def test_model_portfolio_and_daily_series_collect_the_dividend(self):
        """§E/§C: hisse ex-date'te temettü kadar düşer; temettü nakde girdiği için değer DEĞİŞMEZ."""
        self.lg.prices = ([(d, "XU100", 100.0) for d in D[:3]]
                          + [(D[0], "AAA", 100.0), (D[1], "AAA", 95.0), (D[2], "AAA", 95.0)])
        self.lg.positions = self.lg.positions[:1]
        self.lg.weights = [(d, t, w, dl, "x") for d, dl in ((D[0], 50), (D[1], 0), (D[2], 0))
                           for t, w in (("AAA", 50), ("CASH", 50))]
        self.lg.triggers = self.lg.triggers[:1]
        self.lg.dividends = [(D[1], "AAA", 5, "k")]
        self.lg.flush()
        rc, out = self.lg.run("compute_perf.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("**1.000 TL → 1.000 TL**", out)  # temettüsüz 975 TL yazardı
        self.assertIn("toplam 25,00 TL (1.000 TL başına)", out)
        self.assertIn("portföy +%0,00 · XU100 +%0,00", out)


class Validator(Base):
    def assertError(self, needle, *args):
        rc, out = self.validate(*args)
        self.assertEqual(rc, 1, out)
        self.assertIn(needle, out)

    def test_clean_ledger_passes(self):
        rc, out = self.validate()
        self.assertEqual(rc, 0, out)
        self.assertIn("LEDGER GEÇERLİ", out)

    def test_duplicate_price_row(self):
        self.lg.prices.append((D[2], "AAA", 102.0))
        self.lg.flush()
        self.assertError("yinelenen satır")

    def test_future_dated_close(self):
        self.lg.prices.append(((date.today() + timedelta(days=3)).isoformat(), "XU100", 100.0))
        self.lg.flush()
        rc, out = self.validate()
        self.assertEqual(rc, 1, out)
        self.assertTrue("gelecek tarih" in out or "hafta sonu" in out, out)

    def test_dropped_exited_name_is_the_v1_root_cause(self):
        """§6.2: kapanmış isim 60 seans izlenir; delik = HATA."""
        self.lg.prices = [r for r in self.lg.prices if not (r[1] == "BBB" and r[0] > D[4])]
        self.lg.flush()
        self.assertError("BBB izleme penceresinde")

    def test_partial_session_breaks_atomicity(self):
        self.lg.prices = [r for r in self.lg.prices if not (r[1] == "XU100" and r[0] == D[-1])]
        self.lg.flush()
        self.assertError("ATOMİK SEANS")

    def test_weights_must_sum_to_100(self):
        self.lg.weights[-1] = (D[4], "CASH", 45, 25, "x")
        self.lg.flush()
        self.assertError("≠ 100")

    def test_delta_must_match_weight_change(self):
        self.lg.weights[3] = (D[4], "AAA", 50, 5, "x")
        self.lg.flush()
        self.assertError("delta_pp=5.0 ama ağırlık farkı +0")

    def test_weight_on_closed_name(self):
        self.lg.weights[4] = (D[4], "BBB", 10, -20, "x")
        self.lg.weights[5] = (D[4], "CASH", 40, 20, "x")
        self.lg.flush()
        self.assertError("AÇIK değil")

    def test_stale_active_trigger_on_closed_name(self):
        """v1'de 20 bayat tetik 'active' kalmıştı."""
        self.lg.triggers.append((D[1], "BBB", "settled >55", "geri al", "active", ""))
        self.lg.flush()
        self.assertError("pozisyonu KAPALI ama tetik hâlâ 'active'")

    def test_trigger_budget(self):
        """KURAL 9(c): günde en fazla 3 yeni tetik (v1: Eylül'de 106)."""
        self.lg.triggers += [("2026-09-22", "AAA", f"kosul {i}", "aksiyon", "active", "") for i in range(4)]
        self.lg.flush()
        self.assertError("4 yeni tetik açılmış")

    def test_text_cap_keeps_the_ledger_small(self):
        self.lg.weights += [("2026-09-22", "AAA", 50, 0, "x" * 281), ("2026-09-22", "BBB", 0, 0, "x"),
                            ("2026-09-22", "CASH", 50, 0, "x")]
        self.lg.flush()
        self.assertError("281 karakter > tavan 280", "--no-report")

    def test_exit_close_must_match_the_settled_close(self):
        self.lg.positions[1]["exit_close"] = 47
        self.lg.flush()
        self.assertError("exit_close 47.0 ≠ prices.csv")

    DAY = "2026-09-22"

    def _todays_weights(self):
        day = self.DAY
        self.lg.weights += [(day, "AAA", 50, 0, "x"), (day, "BBB", 0, 0, "x"), (day, "CASH", 50, 0, "x")]
        self.lg.flush()

    def _write_report(self, body):
        (self.lg.root / "reports" / f"{self.DAY}-bist100.md").write_text(body, encoding="utf-8")

    def test_report_must_contain_compute_perf_output_verbatim(self):
        self._todays_weights()
        _, perf = self.lg.run("compute_perf.py")
        self._write_report("# Rapor\n\n" + perf)
        rc, out = self.validate()
        self.assertEqual(rc, 0, out)

    def test_output_pasted_before_the_last_ledger_edit_is_caught(self):
        """Script ledger'ın SON hâlinden önce çalıştırıldıysa rapor bayattır."""
        _, perf = self.lg.run("compute_perf.py")
        self._todays_weights()  # çıktı alındıktan SONRA defter değişti
        self._write_report("# Rapor\n\n" + perf)
        self.assertError("raporda AYNEN yok")

    def test_hand_edited_headline_is_caught(self):
        self._todays_weights()
        _, perf = self.lg.run("compute_perf.py")
        line = next(l for l in perf.splitlines() if l.startswith("**Alınmış tüm pozisyonlar"))
        self._write_report("# Rapor\n\n" + perf.replace(line, line.replace("(2)", "(1)")))
        self.assertError("compute_perf §C satırı raporda AYNEN yok")

    def test_missing_model_portfolio_section_is_caught(self):
        self._todays_weights()
        _, perf = self.lg.run("compute_perf.py")
        self._write_report("# Rapor\n\n" + perf.split("#### E)")[0])
        self.assertError("compute_perf §E satırı raporda AYNEN yok")

    def test_hand_edited_table_cell_is_caught(self):
        """Eski denetim yalnızca kalın özet satırlarına bakıyordu; tablo hücresi elle değiştirilebilirdi."""
        self._todays_weights()
        _, perf = self.lg.run("compute_perf.py")
        row = next(l for l in perf.splitlines() if l.startswith("| AAA"))
        self._write_report("# Rapor\n\n" + perf.replace(row, row.replace("+%7,00", "+%9,00")))
        self.assertError("compute_perf §A tablosunun 1 satırı raporda AYNEN yok")

    def test_half_pasted_watchlist_block_is_caught(self):
        """09-21 raporu: İzleme başlığı yapıştırılmış, tablosu yapıştırılmamıştı."""
        self.lg.positions.append(dict(ticker="CCC", sector="Z", entry_date=D[0], report_price=10,
                                      entry_close=10, initial_target=15, status="watchlist"))
        self.lg.prices += [(d, "CCC", 10.0 + i) for i, d in enumerate(D)]
        self._todays_weights()
        _, perf = self.lg.run("compute_perf.py")
        self._write_report("# Rapor\n\n" + "\n".join(l for l in perf.splitlines() if not l.startswith("| CCC")))
        self.assertError("compute_perf §İzleme tablosunun 1 satırı raporda AYNEN yok")

    def test_dividend_row_must_be_sourced_positive_and_unique(self):
        """§4.5: temettü kaydı getiriyi doğrudan değiştirir — kaynaksız/yinelenen satır HATA."""
        self.lg.dividends = [(D[2], "AAA", 5, ""), (D[3], "AAA", 0, "k"),
                             (D[4], "AAA", 1, "k"), (D[4], "AAA", 1, "k")]
        self.lg.flush()
        rc, out = self.validate()
        self.assertEqual(rc, 1, out)
        for needle in ("kaynak boş", "geçersiz ticker/tutar", "yinelenen satır"):
            self.assertIn(needle, out)

    def test_dividend_on_a_non_session_day_is_rejected(self):
        """Seans olmayan ex-date'i günlük seri ve model portföy hiçbir gün göremez."""
        self.lg.prices = [r for r in self.lg.prices if r[0] != D[5]]  # D[5] resmî tatil
        self.lg.dividends = [(D[5], "AAA", 1, "k")]
        self.lg.flush()
        self.assertError("ex-date bir seans DEĞİL")

    def test_gross_rate_percent_written_as_tl_is_rejected(self):
        """İş Yatırım brüt ORAN verir: TUPRS %674,69533 = 6,7469533 TL. Oranı TL diye yazmak
        getiriyi 100 kat şişirir."""
        self.lg.dividends = [(D[2], "AAA", 674.69533, "k")]
        self.lg.flush()
        self.assertError("oran (%) TL diye yazılmış")

    def test_valid_dividend_ledger_passes(self):
        self.lg.dividends = [(D[2], "AAA", 5, "iki kaynak"), ("2026-09-30", "AAA", 1, "ilan edilmis gelecek ex-date")]
        self.lg.flush()
        rc, out = self.validate()
        self.assertEqual(rc, 0, out)

    @unittest.skipUnless(shutil.which("git"), "git yok")
    def test_prompt_file_in_repo_is_blocked(self):
        """Yerel çalışma dosyaları (routine/) git'e girmemelidir."""
        root = self.lg.root
        (root / "routine").mkdir()
        (root / "routine" / "PROMPT.md").write_text("gizli", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
        rc, out = self.lg.run("validate_ledger.py")
        self.assertEqual(rc, 1, out)
        self.assertIn("gizlilik", out)
        self.assertIn("routine/PROMPT.md", out)


class Tracking(unittest.TestCase):
    def test_exited_name_stays_on_the_backfill_list_for_60_sessions(self):
        days = weekdays("2026-01-05", 70)
        pos = [dict(ticker="AAA", status="open", exit_date=""),
               dict(ticker="BBB", status="closed", exit_date=days[20]),   # 49 seans önce → izlenir
               dict(ticker="CCC", status="closed", exit_date=days[5]),    # 64 seans önce → düşer
               dict(ticker="DDD", status="watchlist", exit_date=days[1])]
        trk = L.tracking(pos, days)
        self.assertEqual(L.backfill_list(trk), ["XU100", "AAA", "DDD", "BBB"])
        self.assertEqual(trk["closed"], [("BBB", days[20], 49)])
        self.assertEqual(trk["dropped"], [("CCC", days[5], 64)])

    def test_reopened_name_is_listed_once_as_open(self):
        days = weekdays("2026-01-05", 10)
        pos = [dict(ticker="AAA", status="closed", exit_date=days[2]),
               dict(ticker="AAA", status="open", exit_date="")]
        trk = L.tracking(pos, days)
        self.assertEqual((trk["open"], trk["closed"]), (["AAA"], []))

    def test_dividend_counts_only_inside_a_position_window(self):
        """§4.5 hak ediş: giriş < ex_date ≤ bitiş; kapanmış isimde bitiş = çıkış + 60 seans."""
        days = weekdays("2026-01-05", 70)
        pos = [dict(ticker="AAA", status="open", entry_date=days[10], exit_date=""),
               dict(ticker="BBB", status="closed", entry_date=days[0], exit_date=days[5])]
        w = L.dividend_windows(pos, days)
        self.assertFalse(L.dividend_relevant(w, "AAA", days[10]))  # giriş günü: kapanışta alındı
        self.assertTrue(L.dividend_relevant(w, "AAA", days[11]))
        self.assertTrue(L.dividend_relevant(w, "BBB", days[65]))   # "tutsaydık" penceresinin son günü
        self.assertFalse(L.dividend_relevant(w, "BBB", days[66]))
        self.assertFalse(L.dividend_relevant(w, "CCC", days[20]))  # defterde olmayan isim

    def test_todays_close_is_not_settled_before_1815_trt(self):
        mon_morning = datetime(2026, 9, 21, 10, 30, tzinfo=L.TRT)
        mon_evening = datetime(2026, 9, 21, 18, 30, tzinfo=L.TRT)
        self.assertEqual(L.candidate_sessions("2026-09-17", mon_morning), ["2026-09-18"])
        self.assertEqual(L.candidate_sessions("2026-09-17", mon_evening), ["2026-09-18", "2026-09-21"])


class GrowthLeg(unittest.TestCase):
    """2026-11-05 hatası: TMS 29 karşılaştırması zaten reelken TÜFE ikinci kez düşülüyordu."""

    def test_comparative_column_is_restated_tupras_h1(self):
        self.assertTrue(G.column_restated(18161, 13747, 32.11))
        self.assertTrue(G.column_restated(464119, 351316, 32.11))

    def test_comparative_column_is_restated_ttkom_q3(self):
        self.assertTrue(G.column_restated(214959, 165695, 29.73))

    def test_unrestated_column_is_detected(self):
        self.assertFalse(G.column_restated(13747, 13747, 32.11))

    def test_growth_below_inflation_passes_for_tms29(self):
        """Eski kuralın yanlış elediği vakalar: GRSEL +%13,3, TTKOM +%3,6."""
        self.assertEqual(G.growth_leg(2144.2, 1893.1, "tms29", True), G.GECTI)
        self.assertEqual(G.growth_leg(24757, 23893, "tms29", True), G.GECTI)

    def test_operating_decline_still_fails(self):
        self.assertEqual(G.growth_leg(4287, 5533, "tms29", True), G.KALDI)

    def test_loss_to_profit_passes_and_stays_in_loss_fails(self):
        self.assertEqual(G.growth_leg(100, -13, "tms29", True), G.GECTI)
        self.assertEqual(G.growth_leg(-5, -13, "tms29", True), G.KALDI)

    def test_mixed_purchasing_power_is_not_measured(self):
        """Türk Telekom 2025Q3 yeni, 2024Q3 eski parada: besleme +%47,6, şirket +%13,8."""
        self.assertEqual(G.growth_leg(214959, 145591, "tms29", False), G.OLCULEMEDI)

    def test_scope_classes(self):
        self.assertEqual(G.growth_leg(100, 90, "finansal", True), G.KAPSAM_DISI)
        self.assertEqual(G.growth_leg(100, 90, "doviz", True), G.OLCULEMEDI)
        self.assertEqual(G.growth_leg(100, 90, "belirsiz", True), G.OLCULEMEDI)


class Brief(Base):
    def test_brief_lists_backfill_symbols_and_active_triggers(self):
        rc, out = self.lg.run("ledger_brief.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("[XU100, AAA, BBB]", out)
        self.assertIn("BBB (çıkış " + D[3], out)
        self.assertIn("3 ardisik settled <85", out)
        self.assertNotIn("settled <46", out)  # fired tetik özette yer kaplamaz

    def test_brief_surfaces_dividends_so_price_thresholds_get_shifted(self):
        """09-16: BIMAS stop 405'e 0,50 TL kalmıştı; o gün 2,50 TL temettünün ex-date'iydi."""
        self.lg.dividends = [(D[6], "AAA", 2, "k"), ("2026-09-30", "AAA", 6.7469533, "k"),
                             (D[6], "ZZZ", 9, "izlenmeyen isim")]
        self.lg.flush()
        rc, out = self.lg.run("ledger_brief.py")
        self.assertEqual(rc, 0, out)
        self.assertIn("YAKLAŞAN ex-date: **AAA 2026-09-30** brüt 6,75 TL", out)
        self.assertIn(f"**AAA {D[6]}** brüt 2,00 TL (1 seans önce)", out)
        self.assertNotIn("ZZZ", out)


if __name__ == "__main__":
    unittest.main()
