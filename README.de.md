# People analytics: Python, SQL und Power BI

[English](README.md) · **Deutsch** · [![tests](https://github.com/mhmmdhaghjoo/people-analytics/actions/workflows/tests.yml/badge.svg)](https://github.com/mhmmdhaghjoo/people-analytics/actions/workflows/tests.yml)

> Fallstudie: [mhmmdhaghjoo.github.io/de/people-analytics](https://mhmmdhaghjoo.github.io/de/people-analytics/) · Autor: [Mohammad Haghjoo](https://www.linkedin.com/in/mhmmdhaghjoo/) auf LinkedIn

Eine HR-Reporting-Pipeline für einen fiktiven Hersteller mit etwa 800 Beschäftigten, so aufgebaut, wie sie in einem Unternehmen laufen würde:

1. **Python** bereinigt 24 monatliche HR-Exporte in zwei Formaten, weil das HR-System im Januar 2025 gewechselt wurde.
2. **SQL Server** (T-SQL) enthält ein Sternschema. Acht Datenqualitätsprüfungen müssen bestehen, bevor etwas berichtet wird.
3. **Python** liest aus der Datenbank, trainiert ein Fluktuationsrisiko-Modell, analysiert die Entgeltlücke und schreibt die Ergebnisse zurück.
4. **Power BI** setzt darauf auf: fünf Seiten für HR und Führungskräfte.

**Tools:** Python (pandas, statsmodels, scikit-learn, matplotlib, seaborn, pymssql, SQLAlchemy, pytest) · SQL Server 2022 (T-SQL) · Power BI (DAX, PBIP)

![Power-BI-Übersichtsseite](reports/powerbi/1_overview.jpg)

## Wichtigste Ergebnisse
| Frage | Ergebnis |
|---|---|
| Wie viele Personen gehen? | **Die Fluktuation sank von 18,1 % im Jahr 2024 auf 14,3 % im Jahr 2025.** Die Eigenkündigungen sanken von 13,5 % auf 9,9 % des durchschnittlichen Personalbestands. |
| Wo? | **Die IT verlor 2024 durch Eigenkündigungen 35 % ihres durchschnittlichen Personalbestands**; 2025 halbierte sich die Quote. Die Logistik bleibt in beiden Jahren hoch (18 % und 15 %). |
| Wann? | **Ein Drittel der Eigenkündigungen (63 von 185) passiert im ersten Jahr.** Das weist auf Einstellung und Onboarding hin, die günstigste Stelle zum Handeln. |
| Fehlzeiten? | **6,3 % der geplanten Tage insgesamt, 7,1 % in der Schichtarbeit** gegenüber etwa 5 % sonst. Der Januar liegt etwa doppelt so hoch wie der August; das Werk braucht also eine Vertretung im Winter, keinen gleichmäßigen Puffer. |
| Lassen sich Eigenkündigungen vorhersehen? | **Teilweise.** Auf einem späteren Stichtag als beim Training erreicht das Modell eine AUC von 0,74. Die 20 % mit dem höchsten Risikowert enthalten 43 % der Personen, die gekündigt haben, gegenüber 28 % bei einem Abteilungsdurchschnitt. |
| Ist das Modell fair? | **Nicht für alle.** Es lässt das Alter weg und bewertet Personen über 55 deshalb etwa viermal zu hoch (8,7 % vorhergesagt, 2,4 % tatsächlich). Das wird im Bericht gezeigt, nicht versteckt. |
| Entgeltlücke? | **4,8 % unbereinigt, 1,9 % bereinigt** (95-%-Intervall 0,6–3,1 %) bei gleicher Hierarchiestufe, Abteilung, Betriebszugehörigkeit und gleichem Alter. Der größte Teil der unbereinigten Lücke kommt von weniger Frauen auf den oberen Stufen: 29 % auf L1, 12 % auf L5. |

Die Daten sind synthetisch, die Zahlen beschreiben also nur dieses fiktive Unternehmen. Das Projekt zeigt die Methode.

## Wie es funktioniert
```
data/source/*.csv ──► pipeline/clean.py ──► stg.* ──► sql/02_core.sql ──► core.* (Sternschema)
  24 Monatsexporte      Format erkennen,               dim_date, dim_department, dim_employee,
  2 Formate             Codes und Namen korrigieren,   fact_headcount, fact_hire, fact_exit, fact_absence
  + Austritte, Fehlz.   jede Korrektur protokollieren          │
                                                               ▼
                                     sql/04_checks.sql: 8 Prüfungen, der Lauf stoppt, wenn eine fehlschlägt
                                                               │
                         analysis/attrition.py, analysis/pay_gap.py ──► mart.* ──► Power BI
```

Ein Befehl führt alles aus: `python -m pipeline.run_all` (etwa 5 Sekunden).

### Was der Bereinigungsschritt behandelt
| Problem in den Exporten | Korrektur |
|---|---|
| 2024: Komma, englische Spaltennamen, ISO-Datum. 2025: Semikolon, deutsche Spaltennamen, `dd.mm.yyyy`, Dezimalkomma | Das Format wird pro Datei erkannt und auf ein Schema abgebildet |
| Geschlecht `m/w/d` gegenüber `M/F/D`, Vertrag `Vollzeit/Teilzeit` gegenüber `Full-time/Part-time` | Abgebildet. Ein unbekannter Code stoppt den Ladelauf, statt leer zu werden |
| 659 Abteilungsnamen mit überflüssigen Leerzeichen, `i.t.`, Kleinschreibung | Bereinigt und auf die Referenzliste abgebildet |
| Juli 2024 teilweise doppelt exportiert (31 Zeilen) | Entfernt |

Jede Korrektur wird in `stg.load_log` gezählt, damit die Zahlen in SQL geprüft werden können.

### Datenqualitätsprüfungen
`sql/04_checks.sql` läuft nach jedem Ladelauf. Die nützlichste Prüfung vergleicht Bestand und Bewegung: Der Personalbestand am Monatsende muss dem Bestand des Vormonats plus Eintritte minus Austritte entsprechen, für jeden Monat. Eine weitere Prüfung vergleicht die Zahl der Austritte in der Austrittstabelle mit der Quelldatei. Sie hat während des Aufbaus einen echten Fehler gefunden: Neun Personen, die im Januar 2024 vor dem ersten Export ausgeschieden waren, wurden von einem Inner Join still entfernt. Sie werden jetzt behalten und gezählt.

## Die Analyse
Die vollständige Auswertung mit allen Tabellen und Diagrammen steht in [notebooks/01_people_analytics.ipynb](notebooks/01_people_analytics.ipynb) (Englisch). Das Notebook ist mit seinen Ausgaben gespeichert, GitHub zeigt also alles, ohne es auszuführen.

**Fluktuationsrisiko** ([analysis/attrition.py](analysis/attrition.py))
- Die Merkmale kommen aus einer SQL-Funktion, `mart.attrition_features(cutoff)`. Sie liefert nur, was am Stichtag bekannt war, und dazu, ob die Person in den nächsten 12 Monaten gekündigt hat.
- Trainiert wird auf drei Quartalsenden 2024, getestet auf dem 31.12.2024, also zeitlich später. Eine zufällige Aufteilung würde dieselbe Person auf beide Seiten bringen. Ganz unabhängig ist auch die zeitliche Aufteilung nicht: Die Zwölfmonatsfenster des letzten Trainingsstichtags und des Teststichtags überschneiden sich um neun Monate, und das bessere Modell wurde auf diesem Test ausgewählt. Die AUC von 0,74 ist deshalb eine Obergrenze.
- Die logistische Regression wird mit Gradient Boosting und mit einem Abteilungsdurchschnitt als Vergleichswert verglichen. Das Modell mit der besseren Test-AUC bewertet die aktuellen Beschäftigten.
- Die Einflussfaktoren kommen aus einem Logit-Modell mit nach Beschäftigten geclusterten Standardfehlern. Nur ein Effekt ist eindeutig: Personen über 55 kündigen seltener. Das Notebook sagt offen, dass etwa 100 Eigenkündigungen pro Jahr zu wenige sind, um den Rest sicher zu bestimmen.
- Geschlecht und Alter werden für die Bewertung nicht genutzt, und das Modell wird gegen beide geprüft. Ohne das Alter liegt es bei älteren Beschäftigten falsch; das Notebook erklärt, warum das eine Entscheidung für HR und Betriebsrat ist, nicht für die Analystin oder den Analysten allein.

| Fairness-Prüfung | Modelltest auf einem späteren Stichtag |
|---|---|
| ![Fairness](reports/figures/attrition_fairness.png) | ![Gains](reports/figures/attrition_gains.png) |

**Entgeltlücke** ([analysis/pay_gap.py](analysis/pay_gap.py)): OLS auf dem logarithmierten Entgelt pro Vollzeitäquivalent, Kontrollvariablen Schritt für Schritt ergänzt, mit robusten Standardfehlern. Die unbereinigte und die bereinigte Lücke werden beide berichtet, denn die Kontrolle für die Hierarchiestufe verdeckt auch Unterschiede bei Beförderungen.

![Entgeltlücke](reports/figures/pay_gap.png)

## Power-BI-Bericht
`powerbi/people-analytics.pbip` ist ein Power-BI-Projekt (PBIP): Das Modell und jede Seite sind reine Textdateien, Änderungen sind also in Git sichtbar. Das Modell importiert die Core- und Mart-Tabellen aus SQL Server und hat 24 DAX-Measures. Zum Beispiel wird der Personalbestand im letzten Monat jeder Auswahl genommen, und die Fluktuation wird auf ein Jahr hochgerechnet, damit ein einzelnes Jahr und beide Jahre zusammen vergleichbar sind.

| Seite | Inhalt |
|---|---|
| Overview | Personalbestand, Fluktuation, Fehlzeiten; Ein- und Austritte pro Monat; Übersicht je Abteilung |
| Turnover | Austritte nach Grund, Eigenkündigungen nach Betriebszugehörigkeit, Abteilungen nach Jahr |
| Absence | Saisonalität nach Bereich, Abteilungen, Verlauf nach Monat |
| Pay & diversity | Modelle zur Entgeltlücke, Geschlechteranteil nach Stufe, Entgelt nach Stufe |
| Retention risk | Liste mit hohem Risiko, Modellqualität, Fairness-Prüfung, Einflussfaktoren |

| | |
|---|---|
| ![Fluktuation](reports/powerbi/2_turnover.jpg) | ![Fehlzeiten](reports/powerbi/3_absence.jpg) |
| ![Entgelt und Diversität](reports/powerbi/4_pay_diversity.jpg) | ![Fluktuationsrisiko](reports/powerbi/5_retention_risk.jpg) |

## Ausführen
Voraussetzungen: Python 3.12, SQL Server 2022 (die kostenlose Developer-Edition reicht; gemischte Anmeldung und TCP/IP auf Port 1433 einschalten) und Power BI Desktop für den Bericht.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt          # oder: conda env create -f environment.yml
```

Einen Login und eine Datenbank nur für dieses Projekt anlegen:
1. `setup/create_role.example.sql` nach `setup/create_role.local.sql` kopieren und ein Passwort wählen.
2. Als SQL-Server-Administrator ausführen:
   ```powershell
   sqlcmd -S localhost -E -C -b -i setup/create_role.local.sql
   ```
3. `.env.example` nach `.env` kopieren und dort dasselbe Passwort eintragen.

`.local.sql` und `.env` werden beide von Git ignoriert.

```powershell
python data/generate_data.py      # optional: die Dateien in data/source sind bereits eingecheckt
python -m pipeline.run_all        # bereinigen -> laden -> Sternschema -> Prüfungen -> Analyse
python -m pipeline.verify         # Datenbank mit den Ergebnissen oben vergleichen
python -m pytest -q               # Tests für Bereinigungs- und Analysefunktionen (keine Datenbank nötig)
```
GitHub Actions führt das alles bei jedem Push gegen einen temporären SQL-Server-2022-Container aus.

Das Notebook öffnet sich in VS Code oder Jupyter mit dem `.venv`-Kernel. Danach `powerbi/people-analytics.pbip` öffnen und auf Aktualisieren klicken. Wenn Power BI fragt, mit dem Projekt-Login anmelden.

## Aufbau des Repositorys
| Pfad | Inhalt |
|---|---|
| `data/generate_data.py`, `data/source/` | Generator für synthetische Daten (Seed 42) und seine Ausgabe: 24 Exporte, Austritte, Fehlzeiten |
| `pipeline/` | Bereinigung, Datenbankfunktionen, der Lauf mit einem Befehl |
| `sql/` | Schema, Sternschema, Views und die Merkmalsfunktion, Datenqualitätsprüfungen |
| `analysis/` | Fluktuationsrisiko-Modell, Analyse der Entgeltlücke, Diagrammstil |
| `notebooks/` | Die erzählende Analyse, mit Ausgaben gespeichert |
| `powerbi/` | Das Power-BI-Projekt (PBIP) |
| `reports/` | Diagramme aus dem Notebook und Screenshots des Berichts |
| `tests/` | pytest-Tests |

## Zu den Daten
Alles in `data/` wird von `data/generate_data.py` erzeugt: kein echtes Unternehmen, keine echten Personen, keine Namen. Der Generator legt Muster bewusst an: mehr Eigenkündigungen im ersten Jahr und in der IT, weniger über 55, Fehlzeitenspitzen im Winter, weniger Frauen auf oberen Stufen und ein kleiner Entgeltunterschied innerhalb der Stufen. Die Analyse liest diese Einstellungen nicht. Sie muss die Muster in den Daten finden, und wo sie das nicht kann (die Tabelle der Einflussfaktoren), sagt die Auswertung das.

## Lizenz
Code und Berichtsdateien: [MIT](LICENSE). Die generierten Daten fallen unter dieselbe Lizenz.
