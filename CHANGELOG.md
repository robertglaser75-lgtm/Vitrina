# Changelog

Alle wichtigen Änderungen an diesem Projekt werden in dieser Datei dokumentiert.
Das Format basiert auf [Keep a Changelog](https://keepachangelog.com/de/1.0.0/) und dieses Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [0.43.7] - 2026-12-13

### Behoben
- **Filmstreifen-Scrollposition nach Filteraktualisierung erhalten (`culling_tab.py`):**
  - `FilmstripBar.set_items()` aktiviert das Layout nun vor dem Scrollen und stellt die bisherige horizontale Scrollposition verzögert (`QTimer.singleShot(0, ...)`) wieder her, bevor `ensureWidgetVisible()` ausgeführt wird. Dadurch springt der Filmstreifen beim Markieren/Filtern nicht mehr zurück an den Anfang.

## [0.43.6] - 2026-12-13

### Behoben
- **Sichten – Nächstes Bild nach Markierung bei aktivem Filter (`culling_tab.py`):**
  - Wenn ein Foto durch Setzen einer Farbmarkierung oder Bewertung aus der aktuellen Filteransicht fällt (z. B. Filter *Ohne Farbe* oder *Ohne Sterne*), springt die Auswahl nun automatisch zum nächsten verbleibenden Bild statt zum ersten Bild der Liste. Wird das letzte Bild markiert, bleibt die Auswahl beim vorherigen verbleibenden Bild.

## [0.43.5] - 2026-12-13

### Hinzugefügt
- **Filter „Ohne Farbe“ (durchgestrichener Kreis) in *Sichten* und *Sichern* (`icons.py`, `culling_filter.py`, `transfer_tab.py`):**
  - Vor den Farbkreisen steht nun ein durchgestrichener Kreis (`NONE`), der gezielt Fotos ohne Farbmarkierung auswählt und sich beliebig mit anderen Farben und Sternen kombinieren lässt (z. B. *Ohne Farbe* + *Blau*).

## [0.43.4] - 2026-12-13

### Behoben
- **Spaltenbreiten im Verzeichnisbaum speichern (`culling_tree.py`, `core/config.py`):**
  - Vom Benutzer angepasste Spaltenbreiten (`Ordner`, `Bilder`, `RAW`, `JPG`) werden in `tree_column_widths` gespeichert und beim nächsten Öffnen bzw. Anzeigen zuverlässig wiederhergestellt, ohne von der automatischen Verteilung überschrieben zu werden.

## [0.43.3] - 2026-12-13

### Optimiert
- **NAS-/SMB-Geschwindigkeit – Paket C (`core/thumbnail.py`, `transfer_worker.py`, `transfer_tab.py`):**
  - `_extract_tiff_raw_preview()` liest den TIFF-/IFD-Headerbereich nun in einem einzigen `256 KB`-Block statt vieler kleiner Einzel-`seek()`/`read()`-Aufrufe.
  - `TransferWorker` kopiert Medien- und Sidecar-Dateien über `_copy_file_buffered()` mit `2 MB`-Puffer und spart überflüssige `stat()`-Aufrufe nach dem Schreiben.
  - `reconcile_missing_files()` parallelisiert sowohl den `exif`- als auch den `sha256`-Abgleich über `ThreadPoolExecutor` (mit `follow_symlinks=False`).

## [0.43.2] - 2026-12-13

### Optimiert
- **NAS-/SMB-Geschwindigkeit – Paket B (`core/thumbnail.py`, `thumb_worker.py`, `transfer_tab.py`):**
  - Persistenter lokaler SSD-Thumbnail-Cache (`%LOCALAPPDATA%\Vitrina\thumb_cache`, Schlüssel aus Pfad, Größe, `mtime_ns` und Zielauflösung): Bereits geladene NAS-Thumbnails werden bei erneutem Öffnen direkt lokal geladen.
  - `ThumbnailTask` unterstützt `generation`-IDs und bricht veraltete Aufgaben nach einem Ordnerwechsel sofort ab, bevor Netzwerk-I/O entsteht.
  - `TransferPaneWidget._request_visible_thumbnails()` priorisiert im Viewport sichtbare Kacheln zuerst.

## [0.43.1] - 2026-12-13

### Optimiert
- **NAS-/SMB-Geschwindigkeit – Paket A (`culling_model.py`, `culling_tree.py`, `transfer_tab.py`):**
  - `scan_folder_summary()` erfasst Bildzähler (`total`, `raw`, `jpg`) und `has_subdirectories` nun in einem einzigen `os.scandir()`-Durchlauf ohne redundante `exists()`/`is_dir()`-Aufrufe.
  - `CullingDirectoryTreeWidget._populate_children()` scannt Unterordner parallel über `ThreadPoolExecutor` (bis zu 6 Worker).
  - `compute_file_sha256()` nutzt nun `2 MB`-Chunks statt `64 KB` (32× weniger SMB-Roundtrips); `get_all_filtered_paths()` verzichtet auf die per-Datei `exists()`-Schleife.

## [0.43.0] - 2026-12-11

### Optimiert
- **Model/Proxy-Architektur für den Tab *Sichern & Archivieren* (`transfer_tab.py`):**
  - `TransferPaneWidget` nutzt nun `TransferItemModel` (`QAbstractTableModel`), `TransferFilterProxyModel` (`QSortFilterProxyModel`) und `TransferGridProxyModel` (`QIdentityProxyModel`) mit `QTableView` und `QListView`.
  - Filter- und Sortierwechsel führen nur noch ein schnelles `invalidateFilter()` / `sort()` ohne Objekt-Neuerzeugung durch; Checkbox-Zustände und nachgeladene Thumbnails synchronisieren beide Ansichten direkt über `dataChanged`.

## [0.42.2] - 2026-12-11

### Optimiert
- **Schneller Filterwechsel im Tab *Sichern & Archivieren* (`transfer_tab.py`):**
  - Fertig skalierte `QIcon`s werden in `_boxed_icon_cache` pro `(Pfad, Größe, DPR)` zwischengespeichert, sodass beim Filtern kein wiederholtes `SmoothTransformation`-Rescaling im GUI-Thread stattfindet.
  - `_populate_views()` befüllt nur noch die aktuell sichtbare Ansicht (`table_view` oder `list_grid`) innerhalb von `setUpdatesEnabled(False)` und zieht die ausgeblendete Ansicht erst beim Umschalten nach.
  - `list_grid.setUniformItemSizes(True)` aktiviert und Textsuche (`edit_search`) mit `80 ms` Debounce entprellt.

## [0.42.1] - 2026-12-11

### Geändert
- **Einheitliche visuelle Filter auch im Tab *Sichern & Archivieren* (`transfer_tab.py`, `culling_filter.py`):**
  - Im Sichten-Filter wurden die selbsterklärenden Zwischenüberschriften `Sterne:` und `Farbkategorien:` entfernt.
  - In `TransferPaneWidget` ersetzen nun die gleichen anklickbaren Mehrfach-Toggle-Buttons für Sterne (`0★` durchgestrichen + `1★`–`5★`) und ungefüllte/gefüllte Farbkreise die bisherigen Dropdowns `combo_rating` und `combo_color`.

## [0.42.0] - 2026-12-11

### Geändert
- **Visuelle Mehrfach-Toggle-Filter im Sichten-Tab (`culling_filter.py`, `icons.py`, QSS):**
  - **Sterne-Filter:** 6 anklickbare Stern-Buttons (`0★` durchgestrichen + `1★` bis `5★`), die beim Anklicken von ungefüllt auf gefüllt wechseln und beliebig kombinierbar sind (z. B. nur `0★`, nur `1★` oder `0★` + `1★`).
  - **Farbmarkierungen:** Ungefüllte Farbkreise für alle Farben (Rot, Grün, Blau, Gelb, Lila), die beim Anklicken voll ausgefüllt werden und ebenfalls einzeln oder kombiniert gewählt werden können.
  - **Bearbeitet-Status:** Zwei Symbol-Buttons (*Unbearbeitet* und *Bearbeitet*, standardmäßig beide ausgewählt/gefüllt), die die doppelten Workflow-/Export-Dropdowns ersetzen.

## [0.41.0] - 2026-12-11

### Hinzugefügt
- **Kombinierbare Mehrfach-Filter für Sterne & Farbkategorien (`core/config.py`, `culling_filter.py`, `transfer_tab.py`):**
  - Sterne-Filter unterstützen nun auch „Weniger als X Sterne“ (`LT_2` bis `LT_5`, z. B. `< 3 Sterne`) sowie „Mehr als X Sterne“ (`MIN_3` für `> 2★`, `MIN_4` für `> 3★`).
  - Im Tab *Sichern & Archivieren* stehen nun getrennte, per UND kombinierbare Filter für **Sterne-Bewertung** (`combo_rating`) und **Farbkategorie** (`combo_color`) zur Verfügung (z. B. *Blau* UND *> 2 Sterne* oder *Grün* UND *< 3 Sterne*).

## [0.40.1] - 2026-12-09

### Behoben
- **Sichtbarkeit & Koexistenz der Farblabels (`culling_tab.py`, `xmp_sync.py`, `transfer_tab.py`):**
  - `FilmstripWidget._create_card()` nutzt nun denselben Formatierer (`_format_card_info`) wie `update_card()`, sodass Farbkategorien auch nach dem Filtern auf den Filmstreifen-Karten erhalten bleiben.
  - `write_xmp_metadata()` aktualisiert und entfernt `xmp:Label` nun sowohl in Attribut- als auch in Element-Schreibweise (`<xmp:Label>...</xmp:Label>`).
  - Im Tab *Sichern & Archivieren* werden gesetzte Farblabels nun auch in der Status-Spalte der Tabelle und in den Raster-Kacheln angezeigt; bestehende `Yellow`/`Purple`-Labels im Culling-Filter bleiben unabhängig nutzbar.

## [0.40.0] - 2026-12-09

### Hinzugefügt
- **Farbkategorien mit frei konfigurierbaren Bedeutungen (`culling_tab.py`, `settings_dialog.py`, `culling_filter.py`, `transfer_tab.py`, `core/config.py`):**
  - Im Sichten-Tab können unter *BEWERTUNG & CULLING* sowie per Tastaturkürzel **`6` (Rot)**, **`7` (Grün)** und **`9` (Blau)** Farbkategorien zugeordnet (und durch erneutes Drücken wieder entfernt) werden; die Speicherung erfolgt direkt in `.xmp`-Sidecars (`xmp:Label`).
  - In den Programmeinstellungen (*Einzelansicht & Farbschema → Farbkategorien*) lassen sich den Farben eigene Bedeutungen (z. B. Grün = `Familie`) zuordnen, die auf den Buttons, in der Einzelansicht und in den Filtern angezeigt werden.
  - Sowohl der Culling-Filter als auch der Status-/Bewertungsfilter im Tab *Sichern & Archivieren* filtern nach diesen Farbkategorien inklusive ihrer konfigurierten Bedeutungen.

## [0.39.2] - 2026-12-09

### Behoben
- **Aufgeklappte Ordner bleiben nach Aktionen erhalten (`culling_tree.py`):**
  - `CullingDirectoryTreeWidget.refresh()` merkt sich vor dem Neuaufbau des Verzeichnisbaums alle aufgeklappten Ordner (`_collect_expanded_paths()`) sowie die aktuelle Auswahl und stellt beide anschließend wieder her (`_restore_expanded_paths()`), sodass Kopieren, Verschieben, Umbenennen, Löschen oder Sortieren den Baum nicht mehr zuklappt.

## [0.39.1] - 2026-12-09

### Behoben
- **Scharfe Kachel-Vorschauen bei *Vorschau: Groß* (`transfer_tab.py`, `icons.py`):**
  - Thumbnails werden nun mit höherer Zielauflösung (mind. `400 px`, skaliert mit `devicePixelRatioF()`, bis `512 px`) dekodiert, und zu niedrig aufgelöste Cache-Einträge (z. B. nach Wechsel von *Klein* auf *Groß*) werden automatisch hochauflösend nachgeladen.
  - `fit_pixmap_in_box()` unterstützt nun `dpr` für scharfe Darstellung auf HiDPI-Displays.

## [0.39.0] - 2026-12-09

### Hinzugefügt
- **Abgleich-Bereich „Nur markierte Dateien“ (`transfer_tab.py`, `core/config.py`):**
  - Im *Abgleich*-Menü steht neben *Alle Dateien im Quellordner* und *Nur aktueller Filter* nun auch *Nur markierte Dateien* (`transfer_reconcile_scope = "selected"`) zur Verfügung, um gezielt zu prüfen, welche der links markierten Dateien rechts noch fehlen (bereits vorhandene werden anschließend abgewählt).

## [0.38.10] - 2026-12-08

### Behoben
- **Test-Isolation für Benutzerkonfiguration (`tests/__init__.py`):**
  - Testläufe isolieren nun `LOCALAPPDATA`, `APPDATA` und `XDG_CONFIG_HOME` in einem temporären Verzeichnis, damit Tests (`MainWindow`, `AppConfig`, `ImportHistory`) niemals die produktive Benutzerkonfiguration (`config.json` / `history.db`) überschreiben.

## [0.38.9] - 2026-12-08

### Behoben
- **Markierungen beim Ordnerwechsel zurücksetzen (`transfer_tab.py`):**
  - Beim Wechsel in einen anderen Ordner (`load_folder()`) werden gesetzte Checkbox-Markierungen (`_checked_paths`) automatisch zurückgesetzt, und `get_effective_selected_paths()` berücksichtigt ausschließlich sichtbare Dateien des aktuellen Ordners.

## [0.38.8] - 2026-12-08

### Optimiert
- **Asynchrones Einzelbild-Vorschauladen in *Sichten* und *Projekt* (`culling_tab.py`, `project_tab.py`):**
  - Bei einem Cache-Fehltreffer wird das aktuelle Bild nun nicht mehr synchron im GUI-Thread dekodiert, sondern zeigt sofort das Filmstreifen-/Kachel-Thumbnail als Platzhalter und lädt die 4K-Vorschau asynchron über `PreviewTask` (`QThreadPool`) nach. Schnelles Blättern mit den Pfeiltasten bleibt dadurch jederzeit verzögerungsfrei.
- **Schnellere Thumbnail-Erzeugung (`core/thumbnail.py`):**
  - `generate_thumbnail()` nutzt für JPEGs nun ebenfalls `img.draft("RGB", max_size)` und `Image.Resampling.BICUBIC`.

## [0.38.7] - 2026-12-08

### Optimiert
- **Paralleles EXIF-Laden beim Stapel-Umbenennen (`rename_dialog.py`):**
  - `_preload_metadata_parallel()` ermittelt fehlende EXIF-Metadaten für große Dateimengen nun parallel über `ThreadPoolExecutor` (bis zu 6 Threads) statt sequenziell.
- **Paralleles Kopieren mit Fortschrittsdialog im Projekt-Tab (`core/project.py`, `project_tab.py`):**
  - `ProjectManager.copy_to_project_folder()` kopiert Dateien nun parallel über `ThreadPoolExecutor` (bis zu 4 Threads) inklusive Kollisionsschutz; `ProjectTabView.copy_all_to_folder()` nutzt dafür `_ProjectCopyWorker` (`QThread`) mit `QProgressDialog`, sodass die Oberfläche beim Kopieren vieler Bilder flüssig bleibt.

## [0.38.6] - 2026-12-08

### Optimiert
- **Schneller Ordner-Refresh in *Sichern* (`transfer_tab.py`):**
  - `TransferPaneWidget.refresh()` nutzt nun `entry.stat()` sowie das im selben `os.scandir()`-Durchlauf erfasste Dateinamen-Set (`known_names`), sodass keine tausendfachen `stat()`/`exists()`-Aufrufe über das Netzwerk mehr entstehen.
  - Das Auslesen der `.xmp`-Bewertungen und Workflow-Statuswerte läuft asynchron über `_TransferXmpTask` (`ThreadPoolExecutor`) im Hintergrund statt synchron im GUI-Thread.
- **Schnellere JPEG-Vorschau (`core/thumbnail.py`):**
  - `load_preview_image()` nutzt für JPEGs `img.draft("RGB", (max_dim, max_dim))` und `Image.Resampling.BICUBIC` für deutlich schnelleres Dekodieren und Herunterskalieren.

## [0.38.5] - 2026-12-08

### Optimiert
- **Durchgehend drehendes Objektiv im Bootscreen (`splash_screen.py`, `main_window.py`):**
  - Zeitbasierte Winkelberechnung (`time.monotonic()`) und kontinuierliches `pump_frame()` / `processEvents()` zwischen allen Initialisierungsschritten sorgen dafür, dass sich die Objektiv- und Blendenstriche während des gesamten Starts flüssig weiterdrehen.

## [0.38.4] - 2026-12-08

### Hinzugefügt
- **Leere Ordner löschen im Verzeichnisbaum (`culling_tree.py`):**
  - Neuer Toolbar-Button (Papierkorb), Kontextmenü-Eintrag und `Entf`-Tastenkürzel zum sicheren Löschen ausgewählter leerer Ordner (`rmdir()`). Nicht-leere Ordner und der aktive Einstiegspunkt werden geschützt.

## [0.38.3] - 2026-12-08

### Behoben
- **Einheitliche Kachelgröße für Hoch- und Querformat (`icons.py`, `project_tab.py`, `culling_tab.py`, `transfer_tab.py`):**
  - Neuer Helper `fit_pixmap_in_box()` zentriert Thumbnails mit `KeepAspectRatio` in einer festen `box_w × box_h`-Icon-Box, sodass Dateinamen und Metadatenzeilen bei Hoch- und Querformatbildern in allen Rasteransichten exakt auf derselben Höhe ausgerichtet sind.

## [0.38.2] - 2026-12-08

### Behoben
- **Verschiebe-Hinweis in *Sichern* (`transfer_tab.py`):** Die Bestätigungsdialoge und Tooltips beim Verschieben nennen nun den tatsächlichen Quellordner (`Quellordner`) statt pauschal „vom Laptop“.

## [0.38.1] - 2026-12-08

### Behoben & Optimiert
- **Sofortiger Bootscreen mit animierter Kamera (`splash_screen.py`, `app.py`, `vitrina.py`):**
  - `VitrinaSplashScreen` wird nun sofort nach Start der Qt-App noch vor dem Import von `MainWindow` und dem Laden des Stylesheets angezeigt.
  - Statt des einfachen Ladebalkens zeigt der Bootscreen im neutral-grauen Design nun eine stilisierte Kamera (`CameraLensWidget`) mit flüssig drehendem Objektiv- und Blendenring.
- **Taskleisten-Icon unter 64-Bit-Windows (`main_window.py`):**
  - Korrekte 64-Bit-`ctypes.wintypes`-Signaturen für `LoadImageW`, `SendMessageW` (`WM_SETICON`) und `SetClassLongPtrW` verhindern Handle-Kürzungen auf 64-Bit-Systemen.

## [0.38.0] - 2026-12-08

### Hinzugefügt
- **Gespeicherte Projekte verwalten, wieder aufrufen und löschen (`core/project.py`, `core/config.py`, `project_tab.py`):**
  - Projekte werden automatisch mit Name, Projektordner und markierten Bildern in `config.json` (`saved_projects`) gespeichert.
  - Über die neue Auswahl **„Gespeicherte Projekte“** (`combo_saved_projects`) lassen sich gespeicherte Projekte jederzeit wieder öffnen oder zwischen mehreren Projekten wechseln.
  - **„Speichern & schließen“** legt das aktive Projekt ab, ohne den Ordner zu löschen; **„Projekt löschen“** entfernt ein Projekt endgültig inklusive seines temporären Ordners.

## [0.37.4] - 2026-12-07

### Geändert
- **Kompakte, nummernlose Tab-Buttons (`header_banner.py`):** Die vier Haupt-Tabs sind nun einheitlich als **Import**, **Sichten**, **Sichern** und **Projekt** beschriftet (inkl. Icons auch auf Laptop-Bildschirmen vollständig sichtbar).
- **Externe Editoren in *Sichten* (`culling_tab.py`):** Das Dropdown *„Nur aktuelles Bild / Alle im Verzeichnis“* wurde durch die Live-Anzeige **„Ausgewählt: …“** ersetzt; Darktable und Topaz Photo verarbeiten beim Klick automatisch die aktuell ausgewählten Bilder.

## [0.37.2] - 2026-12-07

### Behoben
- **Headless-Linux-Test (`test_qt_and_linux.py`):** Fensteraktivierung (`QApplication.setActiveWindow` / `activateWindow`) in `test_single_view_button_and_arrow_key_navigation` ergänzt, damit `QTest.keyClick` auch unter `xvfb-run` ohne Window-Manager zuverlässig greift.

## [0.37.1] - 2026-12-07

### Behoben
- **Python 3.11 Kompatibilität (`core/config.py`):** Fehlenden Import `Any` aus `typing` ergänzt, der unter Python 3.11 beim Laden von `AppConfig` einen `NameError` auslöste.

## [0.37.0] - 2026-12-07

### Geändert & Hinzugefügt
- **Cleaneres, neutrales Grau-Design (`dark_fluent.qss`, `light_fluent.qss`, `culling_tab.py`, `exif_inspector.py`):**
  - Dunkles Theme von blaustichigen/violetten Tönen auf neutrales Graphit-/Anthrazit-Grau (`#18191c`, `#121316`, `#222428`) umgestellt.
  - `QLabel`, `QCheckBox` und `QRadioButton` erhalten explizit `background-color: transparent;`, damit Schriften in Karten/Containern keinen abweichenden Hintergrund mehr zeichnen.
- **Eindeutige Icons statt doppelter Verwendung (`icons.py`, `header_banner.py`, `culling_tab.py`, `project_tab.py`, `transfer_tab.py`):**
  - Neue dedizierte Vektor-Icons (`get_project_icon`, `get_add_to_project_icon`, `get_copy_to_folder_icon`, `get_darktable_icon`, `get_topaz_icon`, `get_tree_icon`) ersetzen mehrfach genutzte Icons.
- **Vervollständigte Einstellungs- & Ordner-Persistenz (`config.py`, `culling_tab.py`, `transfer_tab.py`):**
  - `culling_view_mode` (`"single"`/`"grid"`), `culling_root_folder`, `culling_last_folder` sowie `transfer_source_dir`/`transfer_target_dir` und `transfer_*_last_folder` werden beim Umschalten und beim Beenden (`save_state()`) vollständig gesichert.
- **Hintergrund-Performance-Tracking (`core/perf_tracker.py`):**
  - Thread-sicherer `PerfTracker` protokolliert Laufzeiten zentraler Abläufe (Ordner-Scans, Bildvorschau, Transfer-Refresh, Umbenennungsplan, Projekt-Kopie) im Hintergrund in `perf_trace.jsonl` für spätere Geschwindigkeitsoptimierungen.

## [0.36.1] - 2026-12-06

### Optimiert & Behoben
- **Einstellbare Vorschaugröße, Einzelbild & Vollbild in *4. Projekt* (`project_tab.py`, `config.py`):**
  - Explizite `sizeHint`- und `gridSize`-Berechnung in der Kachelansicht verhindert schmale Streifen und stellt Vorschaubilder sauber im 4:3-Format dar.
  - Neue Größenauswahl (**Klein 140 px**, **Mittel 220 px**, **Groß 340 px**, **Sehr groß 480 px**), umschaltbare **Einzelbild-Vorschau** sowie direkter **Vollbild**-Modus (Button & Doppelklick).

## [0.36.0] - 2026-12-06

### Hinzugefügt
- **Neue Projekt-Funktion (`4. Projekt`, `core/project.py`, `project_tab.py`, `culling_tab.py`):**
  - Projekte anlegen mit automatischem temporärem Ordner im Benutzerverzeichnis (`Path.home() / Vitrina_Projekt_<Name>`).
  - Einzelne Bilder oder eine Mehrfachauswahl in *Sichten & Sortieren* mit der Taste `+` (oder Button `+ Projekt [+]`) für das aktive Projekt markieren.
  - Eigene Seite **„4. Projekt“** zur gesammelten Ansicht aller markierten Bilder inkl. Kopieren in den temporären Projektordner (z. B. als Basis für CEWE Fotowelt), Entfernen einzelner Bilder sowie Schließen des Projekts inklusive Löschen des temporären Ordners.

## [0.35.0] - 2026-12-05

### Hinzugefügt
- **Mehrfachauswahl im Ansichtsfenster von *Sichten & Sortieren* (`culling_tab.py`, `dark_fluent.qss`, `light_fluent.qss`):**
  - Neue umschaltbare **Rasteransicht (`Raster [G]` / `Einzelbild [G]`)** im Ansichtsfenster mit `ExtendedSelection` (Gummiband-Rahmen, `Strg+Klick`, `Shift+Klick`, `Strg+A`).
  - Auch im **Filmstreifen** (`FilmstripBar`) sind Mehrfachauswahlen per `Strg+Klick`, `Shift+Klick` und `Strg+A` möglich und bleiben synchron mit dem Raster und dem Auswahl-Badge.
  - Bewertungen (`0`–`5`), Pick (`P`), Ablehnen (`X`), Workflow-Status (`Q`/`B`/`E`) sowie die Übergabe an externe Editoren (Darktable / Topaz Photo bei Scope *„Aktuelle Auswahl“*) werden automatisch auf alle ausgewählten Bilder angewandt.

## [0.34.36] - 2026-12-04

### Behoben
- **Pfadübernahme in der Adresszeile (*Sichern & Archivieren*, `transfer_tab.py`):**
  - Eingegebene oder eingefügte Pfade werden nun auch bei Fokusverlust (`editingFinished`) sowie direkt bei Auswahl eines Autovervollständigungs-Vorschlags (`QCompleter.activated`) übernommen.
  - Liegt ein in der Adresszeile eingegebener Ordner außerhalb des aktuellen Verzeichnisbaums, wird der Verzeichnisbaum automatisch auf diesen Ordner umgestellt.

## [0.34.35] - 2026-12-04

### Geändert
- **Alle markierten Dateien in der Umbenennungstabelle anzeigen (`rename_dialog.py`):**
  - Auch bei aktiver Beispiel-Vorschau (*„Nur erstes Bild als Beispiel in Vorschau“*) werden nun alle ausgewählten Dateien in der Tabelle aufgelistet, während ausschließlich für die erste Datei der neue Dateiname berechnet und angezeigt wird.

## [0.34.34] - 2026-12-04

### Optimiert
- **Schnelles Laden & verzögerte Beispiel-Vorschau beim Stapel-Umbenennen (`rename_dialog.py`):**
  - `BatchRenameDialog` liest beim Öffnen keine EXIF-Metadaten mehr synchron für alle markierten Dateien ein, sondern ermittelt EXIF-Daten nur bei Bedarf (und überspringt das Datei-Parsing komplett, solange das Muster keine EXIF-Platzhalter nutzt).
  - Einmaliger Verzeichnis-Scan über `os.scandir()` ersetzt zahlreiche einzelne `.exists()`-Abfragen bei Kollisionsprüfung und Sidecar-Erkennung.
  - Bei mehr als 10 Dateien wird standardmäßig die Option *„Nur erstes Bild als Beispiel in Vorschau“* aktiviert, und Muster-Änderungen werden entprellt (450 ms `QTimer` sowie direkt bei `Enter`/Fokuswechsel oder über *„Vorschau aktualisieren“*). Beim Ausführen werden weiterhin alle markierten Dateien mit Fortschrittsdialog umbenannt.

## [0.34.33] - 2026-12-02

### Hinzugefügt
- **Unterstützung für JPEG-2000 (`.jp2`, `.j2k`, `.jpx`) (`config.py`, `culling_model.py`, `transfer_tab.py`, `help_dialog.py`):**
  - `.jp2` (sowie `.j2k` / `.jpx`) wird nun beim Import-Scan (`DEFAULT_IMAGE_EXTENSIONS` inkl. automatischer Migration bestehender `config.json`), in *Sichten und Sortieren* (`scan_culling_folder`, `count_folder_images`, `merge_folders_images`) sowie in *Sichern & Archivieren* erkannt und über Pillow in Vorschaubildern, Einzelansicht und Bildbetrachter angezeigt.

## [0.34.32] - 2026-12-02

### Hinzugefügt
- **Ausfallsichere JSON-Persistenz über Versionswechsel hinweg (`config.py`, `main_window.py`):**
  - `AppConfig.save()` schreibt die zentrale `config.json` (unter `%LOCALAPPDATA%\Vitrina\config.json` bzw. `~/.config/vitrina/config.json`) nun atomar über eine temporäre Datei + `os.replace()`, um Dateibeschädigungen bei Abstürzen zu verhindern.
  - Bei einem Versionssprung (`last_known_version != __version__`) wird automatisch ein `config.backup.json` angelegt; beim Erststart wird `config.json` sofort initialisiert und bei defekter Hauptdatei automatisch aus dem Backup wiederhergestellt.

## [0.34.31] - 2026-12-02

### Behoben
- **Konfiguriertes Navigationsschema im integrierten Bildbetrachter & allen Ansichten (`key_navigation.py`, `quick_preview_dialog.py`, `single_view.py`, `culling_tab.py`):**
  - Gemeinsamer `NavShortcutGroup`-Helper in `key_navigation.py` verwaltet fensterweite `QShortcut`-Verknüpfungen für alle Tasten des jeweils in den Einstellungen gewählten Navigationsschemas (`arrows`, `arrows_ad`, `arrows_all`, `ad_only`, `page_keys`, `all`) und synchronisiert sie bei Einstellungsänderungen.
  - `QuickPreviewDialog` (integrierter Bildbetrachter) nutzt nun `NavShortcutGroup`, zeigt die passenden Tastenbeschriftungen/Tooltips an den Vor-/Zurück-Buttons und respektiert die gewählte Tastenauswahl auch über Fokusgrenzen hinweg.

## [0.34.30] - 2026-12-01

### Behoben
- **Pfeiltasten-Navigation in der Einzelbildansicht & in *Sichten und Sortieren* (`single_view.py`, `culling_tab.py`):**
  - Fensterweite `QShortcut`-Verknüpfungen (`WindowShortcut`) für `Key_Left` und `Key_Right` in `MediaSingleView` und `CullingTabView` ergänzt, sodass die Pfeiltasten unabhängig davon funktionieren, welches Steuerelement (z. B. `FilterBar`-Dropdown, Button oder Scroll-Bereich) gerade den Fokus hat (ausgenommen aktive Texteingaben/Bäume).

## [0.34.29] - 2026-12-01

### Behoben
- **Ordner zusammenführen in *3. Sichern & Archivieren* (`merge_folders_dialog.py`, `transfer_tab.py`, `culling_tab.py`):**
  - Gemeinsame Hilfsfunktion `execute_merge_folders_dialog()` extrahiert und `tree_widget.merge_requested` in `TransferPaneWidget` verbunden, sodass das Zusammenführen von Ordnern über das Verzeichnisbaum-Kontextmenü nun auch in Tab 3 (Quelle & Ziel) funktioniert.

## [0.34.28] - 2026-12-01

### Hinzugefügt
- **Pfad-Autovervollständigung in der Adresszeile (`transfer_tab.py`):**
  - `edit_address` besitzt nun einen `QCompleter` mit dynamischer Verzeichnis-Vervollständigung (`_update_address_completions()`), der beim Tippen passende Unterordner als Dropdown-Vorschläge anzeigt.

## [0.34.27] - 2026-12-01

### Hinzugefügt
- **Muster als Standard speichern (`config.py`, `pattern_editor.py`, `main_window.py`):**
  - Neuer Button `Als Standard speichern` im Muster-Editor (`PatternEditorWidget`), der das aktuelle `Dateinamen-Muster` und `Ordnerstruktur-Muster` dauerhaft als Default (`default_file_pattern`, `default_folder_pattern`, `Standard`-Profil und `rename_file_pattern`) in `AppConfig` sichert; beim Neustart werden automatisch die letzten Einstellungen und gespeicherten Defaults geladen.
- **Editierbare Adresszeilen in *Sichern & Archivieren* (`transfer_tab.py`):**
  - Beide Bereiche (`pane_source`, `pane_dest`) nutzen nun eine editierbare Adresszeile (`edit_address` als `QLineEdit`), in der Ordnerpfade direkt eingegeben, kopiert und per `Enter` geöffnet werden können.

## [0.34.26] - 2026-12-01

### Hinzugefügt
- **Ordner direkt im Programm umbenennen (`culling_tree.py`):**
  - `rename_folder()` ermöglicht das Umbenennen ausgewählter Ordner über den neuen Toolbar-Button `btn_rename_folder`, das Kontextmenü (*„Ordner umbenennen... [F2]“*) oder die Taste `F2` im Verzeichnisbaum (inkl. Namensvalidierung, Kollisionsprüfung, Tree-Refresh und `folder_renamed`-Signal).

## [0.34.25] - 2026-12-01

### Hinzugefügt
- **Mehrfachauswahl beim Ordner-Verschieben (`culling_tree.py`):**
  - `move_folders()` und `_get_selected_folders()` ermöglichen das gleichzeitige Verschieben mehrerer per `Strg`/`Shift` im Verzeichnisbaum ausgewählter Ordner über den Toolbar-Button `btn_move_folder` oder das Kontextmenü (*„X ausgewählte Ordner verschieben nach...“*).

## [0.34.24] - 2026-12-01

### Hinzugefügt
- **Ordner verschieben in der Ordneransicht (`culling_tree.py`):**
  - Über den neuen Toolbar-Button `btn_move_folder` sowie das Rechtsklick-Kontextmenü (*„Ordner verschieben nach...“*) können Ordner innerhalb der Verzeichnisstruktur verschoben werden (`move_folder()`).
  - Schutzprüfungen verhindern das Verschieben des Einstiegspunkts, das Verschieben in sich selbst / eigene Unterordner sowie das Überschreiben gleichnamiger Zielordner. Nach dem Verschieben wird der Baum aktualisiert und der verschobene Ordner ausgewählt.

## [0.34.23] - 2026-12-01

### Hinzugefügt
- **Neuen Ordner in der Ordneransicht erstellen (`culling_tree.py`):**
  - Über den neuen Toolbar-Button `btn_new_folder` (`+`) sowie über das Rechtsklick-Kontextmenü (*„Neuen Unterordner erstellen...“*) kann in `CullingDirectoryTreeWidget` direkt ein neuer Unterordner angelegt werden (`create_new_folder()`). Der Baum wird anschließend aktualisiert und der neue Ordner direkt ausgewählt.

## [0.34.22] - 2026-12-01

### Behoben
- **Ursache für blockierte Ordnerspalte behoben (`culling_tab.py`):**
  - Die obere Canvas-Leiste (`top_strip` mit langem Dateipfad `lbl_canvas_path` und EXIF-Metadaten `lbl_canvas_meta`) hatte nach dem Laden eines Fotos eine `minimumSizeHint().width()` von über `1150px` erzeugt, wodurch `workspace_container` die gesamte Fensterbreite beanspruchte und die Ordnerspalte (`left_dock`) auf `100px` nach links gedrückt sowie das Ziehen der Trennlinie nach rechts komplett blockiert wurde.
  - `top_strip`, `lbl_canvas_path` und `lbl_canvas_meta` nutzen nun `setMinimumWidth(0)` und `QSizePolicy.Policy.Ignored` (bei `workspace_container.setMinimumWidth(240)`), sodass die Trennlinie zwischen Ordnerspalte und Funktionen nun in beide Richtungen frei und stufenlos verschiebbar ist.

## [0.34.21] - 2026-12-01

### Behoben
- **Initiale Splitter-Breite der Ordnerspalte (`culling_tab.py`):**
  - `_apply_initial_splitter_sizes()` wendet die gespeicherte bzw. Standard-Breite (`280px`) der linken Spalte nun erst nach dem ersten `showEvent` mit realer Fensterbreite an, sodass die Ordnerspalte beim Wechsel in *Sichten und Sortieren* nicht mehr auf `100px` zusammengedrückt startet.

## [0.34.20] - 2026-12-01

### Behoben
- **Splitter-Griff-Trefferfläche & Live-Resize (`culling_tab.py`, `dark_fluent.qss`, `light_fluent.qss`):**
  - `setOpaqueResize(True)` explizit aktiviert und `QSplitter::handle:horizontal` auf volle `7px` Breite ohne Rand-Margin (`margin: 0px`) sowie kontrastreichere Trennfarbe (`#334155`) umgestellt.

## [0.34.19] - 2026-12-01

### Behoben
- **Stufenlose Breitenanpassung der „Ordner“-Spalte im Verzeichnisbaum (`culling_tree.py`):**
  - `PairedHeaderView` (Zero-Sum-Resizing gegen die schmale `Bilder`-Spalte) wurde im Verzeichnisbaum durch den Standard-`QHeaderView` ersetzt, sodass sich die `Ordner`-Spalte nun stufenlos beliebig schmal oder breit ziehen lässt (mit automatischem horizontalen Scrollbalken bei Überbreite).
  - Manuelle Spaltenbreiten (`_user_resized_cols`) bleiben bei `resizeEvent` erhalten statt durch `_recalculate_column_widths()` überschrieben zu werden.

## [0.34.18] - 2026-12-01

### Behoben
- **Sichtbarer Splitter-Griff & freie Spalten-Skalierung in *Sichten und Sortieren* (`culling_tab.py`, `dark_fluent.qss`, `light_fluent.qss`):**
  - `QSplitter.setHandleWidth(7)` und sichtbares Hover-Styling für `QSplitter::handle:horizontal` in beiden Themes ergänzt, damit der Trenn-Griff deutlich erkennbar und leicht greifbar ist.
  - Künstliche `setMaximumWidth`-Begrenzung der mittleren Seitenleiste (`sidebar_scroll`) entfernt, damit diese beim Verkleinern der linken Spalte nicht blockiert.
  - `_on_splitter_moved()` merkt sich die manuell gezogene Breite der linken Spalte über Einklappen/Ausklappen hinweg.

## [0.34.17] - 2026-12-01

### Behoben
- **Stufenloses Resizing der linken Spalte via `minimumSizeHint()` (`culling_left_dock.py`):**
  - `CullingLeftNavigationDock` überschreibt nun `minimumSizeHint()` (liefert `self.minimumWidth()` statt `258px` vom inneren `QTabWidget`) und `sizeHint()`, sodass `QSplitter` die linke Spalte mit der Maus wirklich stufenlos bis `100px` (bzw. `48px`) verkleinern und frei vergrößern kann.

## [0.34.16] - 2026-12-01

### Behoben
- **Stufenlose Breitenanpassung der linken Spalte in *Sichten und Sortieren* (`culling_left_dock.py`):**
  - `tab_widget`, `tree_view` und `filter_view` blockieren die `QSplitter`-Breite nicht mehr über ihre `minimumSizeHint()`-Breite (`setMinimumWidth(0)` und `QSizePolicy.Policy.Ignored` auf `tab_widget`).
  - Die feste Obergrenze (`480px`) wurde aufgehoben (`QWIDGETSIZE_MAX`) und die Untergrenze auf `100px` (bzw. `48px`) gesenkt, sodass sich die linke Spalte wieder stufenlos schmaler und breiter ziehen lässt.

## [0.34.15] - 2026-12-01

### Hinzugefügt
- **Ordner zusammenführen in *Sichten und Sortieren* (`culling_model.py`, `merge_folders_dialog.py`, `culling_tree.py`, `culling_tab.py`):**
  - Neue Funktion `merge_folders_images()` führt Mediendateien (RAW, JPEG, Videos) inkl. zugehöriger XMP-Sidecars aus mehreren Quellordnern kollisionsfrei in einen Zielordner zusammen (z. B. Tagesordner in Monatsordner oder Unterordner in den übergeordneten Ordner), optional als Verschieben oder Kopieren sowie mit Entfernen leerer Quellordner.
  - Neuer Dialog `MergeFoldersDialog` mit Mehrfachauswahl, Schnellbutton `Unterordner von Ziel laden`, Zielbutton `Übergeordneter`, Rekursiv-/Verschiebe-Optionen und Live-Dateizählung.
  - Direkt erreichbar über den Button `btn_merge_folders` im Bereich **AKTUELLER ORDNER** sowie im Kontextmenü des Verzeichnisbaums (`ExtendedSelection`: *„X ausgewählte Ordner zusammenführen...“*, *„Unterordner hierher zusammenführen...“*, *„In übergeordneten Ordner überführen...“*).

## [0.34.14] - 2026-12-01

### Behoben
- **Taskleisten-Icon unter Windows & Linux/Wayland (`app.py`, `main_window.py`, `install_linux.sh`):**
  - Unter Windows setzt `MainWindow.showEvent` / `_apply_native_taskbar_icon()` zusätzlich direkt die nativen Win32-`HICON`-Handles (`WM_SETICON` für `ICON_BIG` & `ICON_SMALL`) aus `assets/icon.ico`.
  - Unter Linux stellt `_ensure_linux_desktop_integration()` (sowie `install_linux.sh`) beim Start sicher, dass `vitrina.png` im `hicolor`-Icon-Theme und `vitrina.desktop` mit `StartupWMClass=vitrina` und `Icon=vitrina` vorhanden sind.

## [0.34.13] - 2026-12-01

### Behoben
- **Sichten-Ordner nach Import automatisch aktualisieren (`importer.py`, `main_window.py`):**
  - `ImportStats` erfasst nun alle Zielordner (`destination_folders` / `primary_destination_folder`), in die Dateien importiert wurden.
  - Nach Abschluss des Imports stellt `MainWindow` den Bereich **Sichten und Sortieren** immer automatisch auf den heruntergeladenen Zielordner ein (inkl. Aktualisierung des Verzeichnisbaums), unabhängig davon, ob im Abschlussdialog „OK“ oder „Jetzt sichten & bewerten“ gewählt wird.
- **Vitrina-Icon in der Taskleiste (`icons.py`, `app.py`, `main_window.py`):**
  - Neuer zentraler Icon-Loader `load_vitrina_app_icon()` mit verlässlicher Pfadauflösung von `assets/` unabhängig vom aktuellen Arbeitsverzeichnis (inkl. `icon.png`, Multi-Size-PNGs, `icon.ico` sowie `setDesktopFileName("vitrina")` und stabiler Windows-`AppUserModelID`).

## [0.34.12] - 2026-11-21

### Hinzugefügt
- **Vollständige Filterung in *Sichten und Sortieren* (`culling_filter.py`, `culling_tab.py`):**
  - **Exakte Sterne- & Status-Filter:** Zusätzliche Optionen für exakte Bewertungen (`Genau 1★` bis `Genau 4★`), `Ohne Status (weder P noch X)` sowie `Mit Farblabel (beliebig)`.
  - **Bearbeitung & Export:** Neuer Filter für Darktable-Bearbeitung und Familienalbum-Export (`DARKTABLE_YES`/`NO`, `FAMILY_YES`/`NO`).
  - **Erweiterte EXIF-Filter:** Neue Filter für **Aufnahmetag** (dynamisch aus den Ordnerbildern), **Brennweite** (Weitwinkel/Standard/Tele/Super-Tele), **Blende** (Offenblende/Mittel/Abgeblendet) und **GPS-Standort** (`WITH_GPS`/`WITHOUT_GPS`); Textsuche durchsucht nun auch Companion-Dateinamen.
  - **Canvas-Filterbutton & Live-Reaktivität:** Neuer `Filter`-Button in der Canvas-Leiste öffnet direkt das Filter-Dock und zeigt die aktive Trefferanzahl; Bewertungs-, Pick- und Ablehnen-Aktionen aktualisieren aktive Filter nun sofort live.

### Behoben
- **ISO-Filter ohne Metadaten (`culling_filter.py`):** Bilder ohne EXIF-Daten werden bei aktivem ISO-Filter nun korrekt ausgeblendet statt durchgelassen.

## [0.34.11] - 2026-11-21

### Hinzugefügt
- **Auswahl für Externe Editoren (*Nur aktuelles Bild* vs. *Alle im Verzeichnis*) (`culling_tab.py`, `config.py`):**
  - Im Bereich **EXTERNE EDITOREN** (`CullingTabView`) kann über `combo_ext_scope` nun gewählt werden, ob **Darktable (RAW)** und **Topaz Photo (JPEG)** nur für das aktuell angezeigte Bild oder für alle (nicht abgelehnten) Fotos im Verzeichnis gestartet werden (`culling_external_scope` in `AppConfig`).

## [0.34.10] - 2026-11-21

### Hinzugefügt
- **Abgleich-Bereich wählbar (*Alle Dateien* vs. *Nur aktueller Filter*) (`transfer_tab.py`, `config.py`):**
  - Im `Abgleich ▾`-Menü (`btn_reconcile`) kann nun per Auswahl festgelegt werden, ob *„Alle Dateien im Quellordner“* (Standard) oder *„Nur aktueller Filter“* abgeglichen und markiert werden (`transfer_reconcile_scope` in `AppConfig`).

## [0.34.9] - 2026-11-21

### Hinzugefügt
- **Sterne-Filterstufen & Sterne-Anzeige in der Bildervorschau im Sichern-Tab (`transfer_tab.py`):**
  - Im Status-Filter (`combo_status`) kann nun gezielt die Mindest-Sterneanzahl gewählt werden (`Bewertet (1★+)`, `2★+`, `3★+`, `4★+`, `5★`).
  - In der Bildervorschau (`list_grid`) werden die Sterne (`★★★★★` bis `☆☆☆☆☆`) nun direkt bei jedem Bild sowie im Tooltip angezeigt.

## [0.34.8] - 2026-11-21

### Behoben
- **Einzelansicht & Bildbetrachter – Direkte Navigation per Klick & Pfeiltasten (`single_view.py`, `main_window.py`, `quick_preview_dialog.py`):**
  - `Qt.FocusPolicy.NoFocus` auf die Navigations- und Toolbar-Buttons gesetzt (sowie `setAutoDefault(False)` im Bildbetrachter) und `self.single_view.setFocus()` beim Wechsel in die Einzelansicht ergänzt, sodass Buttons keinen Tastaturfokus mehr abfangen.
  - Pfeiltaste links (`Key_Left`) und rechts (`Key_Right`) schalten nun in der Einzelansicht und im Bildbetrachter jederzeit direkt ein Bild zurück bzw. weiter.

## [0.34.7] - 2026-11-20

### Geändert
- **Einheitliche, schärfere Icon-Linienstärken (`icons.py`):**
  - Alle programmatischen Vektor-Icons nutzen nun den gemeinsamen Helper `_make_pen(color, size)` (proportional zur Icon-Größe: `1.35` px bei `16` px bzw. `~1.1` px bei `13` px mit `RoundCap`/`RoundJoin`), statt teils zu dicker (`1.8`–`2.0` px) Linien. Dadurch wirken alle Icons deutlich schärfer und visuell einheitlich.

## [0.34.6] - 2026-11-20

### Hinzugefügt / Geändert
- **Einstiegspunkt in oberer Leiste & konfigurierbare Listen-Spalten (`transfer_tab.py`, `culling_tree.py`, `config.py`):**
  - **Einstiegspunkt-Button:** Im Sichern-Tab sitzt `btn_change_root` nun direkt in der oberen Leiste (`folder_card`) zwischen *Ordner neu laden* (`btn_refresh`) und *Schnellzugriff auf bekannte Ordner* (`btn_quick`).
  - **Spalten & Reihenfolge konfigurierbar:** Die Listenansicht unterstützt nun Drag-and-Drop der Spaltenköpfe (`setSectionsMovable(True)`) sowie ein neues **Drei-Punkte-Menü (`⋮`)** in der oberen Leiste zum Ein-/Ausblenden einzelner Spalten und zum Anpassen der Reihenfolge über `TransferColumnsDialog` (inkl. Persistierung in `AppConfig`).

## [0.34.5] - 2026-11-20

### Hinzugefügt / Behoben
- **Shift-Bereichsauswahl, kompakter Einstiegspunkt-Button & vollständige Vorschaubilder (`transfer_tab.py`, `culling_tree.py`):**
  - **Shift-Bereichsauswahl:** Beim Markieren/Abwählen einer zweiten Datei mit gedrückter `Shift`-Taste werden alle dazwischenliegenden Dateien in Listen- und Kachelansicht automatisch mitmarkiert bzw. abgewählt.
  - **Einstiegspunkt in oberer Leiste:** `btn_change_root` sitzt nun als kompaktes Ordner-Icon neben *„Ordner neu laden“* in der oberen Kopfzeile des Verzeichnisbaums; die separate Pfad-Anzeigezeile (`lbl_root_path`) entfällt (aktueller Pfad wird weiterhin im Tooltip angezeigt).
  - **Vorschau für alle Dateien:** Das 150-Dateien-Limit in `_request_visible_thumbnails()` wurde entfernt, sodass Vorschaubilder nun für alle Dateien im Ordner generiert werden (mit Duplikatschutz über `_pending_thumb_paths`).

## [0.34.4] - 2026-11-20

### Behoben
- **Klick auf Spaltenkopf „Alle auswählen“ aktiviert (`transfer_tab.py`):**
  - `horizontalHeader().setSectionsClickable(True)` auf `QTableWidget` gesetzt, sodass Mausklicks auf Spaltenkopf `0` (`☐`/`☑`) sowie auf die Sortier-Spaltenköpfe zuverlässig `sectionClicked` auslösen.

## [0.34.3] - 2026-11-20

### Geändert
- **Listenansicht im Sichern-Tab verbessert (`transfer_tab.py`):**
  - Spaltenkopf `Markiert` durch interaktiven *Alle auswählen / abwählen*-Kopf (`☐` / `☑`) ersetzt.
  - Überflüssige Zeilennummern-Spalte (`verticalHeader`) ausgeblendet und Checkbox-Spalte auf `36` px verschlankt, sodass kein zweites Feld mehr neben dem Häkchen erscheint.
  - Neue Statuszeile am unteren Rand der Dateiansicht (`X markiert von X Dateien (Größe)`) ergänzt.

## [0.34.2] - 2026-11-19

### Geändert
- **Hilfeseite auf aktuellen Stand gebracht (`help_dialog.py`):**
  - Dokumentation um alle drei Arbeitsbereiche (*1. Importieren*, *2. Sichten & Sortieren*, *3. Sichern & Archivieren*), den integrierten Bildbetrachter (Zoom, Panning, Drehung `L`/`R`, Öffnungsgröße, linke untere Bilddaten, Sterne `Strg+0..5`), Seitenleisten-Einstellungen sowie aktualisierte Tastaturkürzel (`Q`/`B`/`W` u. a.) ergänzt.
  - Theme-abhängige Farbgebung für Dark- und Light-Mode ergänzt.

## [0.34.1] - 2026-11-19

### Behoben
- **Fensterrelative Bildgröße im Bildbetrachter (`settings_dialog.py`, `quick_preview_dialog.py`):**
  - Optionen auf eindeutige fensterrelative Größen (`"fit"`, `"fit:90"`, `"fit:75"`, `"fit:50"`) sowie feste Pixel-Zooms (`"100"` = 1:1 Originalgröße, `"150"`, `"200"`) umgestellt, sodass z. B. *„75 % der Fenstergröße“* auch bei hochauflösenden Kamera-RAW/JPEG-Dateien und High-DPI-Displays sichtbar kleiner als *„Einpassen“* geöffnet wird.
  - `showEvent` skaliert per `QTimer.singleShot(0, ...)` nach dem Vollbild-/Fenster-Layout-Pass automatisch nach.

## [0.34.0] - 2026-11-19

### Hinzugefügt
- **Bildbetrachter – Konfigurierbare Öffnungsgröße, linke untere Bilddaten & Sterne-Bewertung (`quick_preview_dialog.py`, `settings_dialog.py`, `config.py`, `culling_tab.py`, `transfer_tab.py`):**
  - **Konfigurierbare Bildgröße beim Öffnen (`viewer_initial_zoom`):** In den Einstellungen (*Einzelansicht & Farbschema*) wählbar zwischen *„An Fenster anpassen (Einpassen)“*, `50 %`, `75 %`, *„Originalgröße (100 %)“*, `150 %` und `200 %`.
  - **Bilddaten-Overlay in der linken unteren Ecke:** Zeigt Dateiname/Endung, Sterne/Status, Kamera/Objektiv, Belichtungsdaten, Datum, Dateigröße/Dimensionen und Ordnerpfad genau nach den in den Einstellungen aktivierten Feldern (`single_view_show_*`).
  - **Sterne-Bewertung direkt im Bildbetrachter:** Interaktive 5-Sterne-Leiste (sowie `Strg+0..5`) speichert Bewertungen direkt via `sync_pair_xmp` in den XMP-Sidecar und synchronisiert Änderungen zurück in Sichten- & Sichern-Tab.

## [0.33.13] - 2026-11-19

### Geändert
- **Eigenes Umbenennen-Icon & einheitliche Button-Höhe (`icons.py`, `transfer_tab.py`, `dark_fluent.qss`, `light_fluent.qss`):**
  - Neues Vektor-Icon `get_rename_icon` (Stift + Textzeile) für `btn_rename` im Sichern-Tab ergänzt, sodass es sich klar vom Tag-Icon der Sortier-Auswahl (*„Name“*) unterscheidet.
  - `btn_rename` nutzt nun einheitlich `24` px Höhe und `11` px Schriftgröße analog zu den benachbarten Toolbar-Buttons.

## [0.33.12] - 2026-11-19

### Behoben
- **Sichtbare Icons & automatische Text-Rückkehr in Transfer-ComboBoxen (`transfer_tab.py`):**
  - `ResponsiveComboBox` eingeführt: `sizeHint()` orientiert sich wieder am vollständigen Text (sodass beim Auseinanderziehen alle Texte wie *„Alle Medien“*, *„Alle Status“*, *„Name“* und *„Liste“* sofort sichtbar werden), während `minimumSizeHint()` mindestens `50` px (`Icon + Pfeil`) garantiert, damit bei schmaler Leiste keine leeren Boxen entstehen.

## [0.33.11] - 2026-11-19

### Behoben
- **Import-Sidebar-Breitenbindung & adaptives Icon/Text-Umschalten im Sichern-Tab (`main_window.py`, `collapsible_box.py`, `culling_tree.py`, `transfer_tab.py`):**
  - **Import-Tab:** `CollapsibleBox`-Titel nutzt `ElidedLabel`; ein `eventFilter` auf dem Viewport von `sidebar_scroll` begrenzt `sidebar_scroll_content.setMaximumWidth()` exakt auf die sichtbare Viewport-Breite, sodass „Durchsuchen“-Buttons und Pfade nie mehr rechts abgeschnitten werden.
  - **Sichern-Tab:** Beide Teilbereiche (`tree_widget` und `files_container`) lassen sich nun bis auf ihre vollständige Icon-Breite zusammenschieben (`btn_change_root`, `btn_rename` und Filter-ComboBoxen blenden Texte automatisch aus und beim Auseinanderziehen wieder ein).
  - **Tooltips bei gekürzten/ausgeblendeten Texten:** Alle adaptiven Buttons und Filter-Dropdowns aktualisieren ihre Tooltips dynamisch mit dem vollständigen Text für Mouseover-Anzeige.

## [0.33.10] - 2026-11-19

### Behoben
- **Vollständige Behebung von Seitenleisten-Abschnitten beim Laden & in schmalen Bereichen (`main_window.py`, `culling_tab.py`, `culling_tree.py`, `transfer_tab.py`, `elided_label.py`, `storage_bar.py`, `path_selector.py`, `general_settings.py`):**
  - **Import-Tab:** `ElidedLabel` überschreibt nun `minimumSizeHint()` (Breite `0`), `StorageBarWidget` nutzt `ElidedLabel`, `PathSelectorWidget` & `GeneralSettingsWidget` verhindern horizontales Aufblähen durch lange Checkboxen/ComboBoxen, sodass die „Durchsuchen“-Buttons vollständig in der Sidebar bleiben.
  - **Sichten & Sortieren:** `lbl_scan_status` und `lbl_folder_path` in `CullingTabView` umbrechen und ignorieren horizontale Mindestbreiten (`setWordWrap(True)`, `setMinimumWidth(0)`, `QSizePolicy.Ignored`), sodass lange Scan-Statusmeldungen (`„Lese Fotos ein: ... – lade Vorschau...“`) die mittlere Leiste während des Einlesens nicht mehr links und rechts abschneiden.
  - **Sichern-Tab:** `CullingDirectoryTreeWidget`-Titel nutzt `ElidedLabel`, damit alle 6 Header-Icons sichtbar bleiben; `TransferPane` setzt `btn_rename` kompakt als `28×24` Icon-Button ein und berechnet seine Gesamtmindestbreite inklusive `tree_widget` + `files_container`, um Überlappungen und abgeschnittene Filter-Controls zu verhindern.

## [0.33.9] - 2026-11-19

### Behoben
- **Dynamische Mindestbreiten & vollständige Icon-Darstellung in allen drei Tabs (`main_window.py`, `culling_tab.py`, `transfer_tab.py`):**
  - **Import-Tab:** `sidebar_container` berechnet die erzwungene Mindestbreite nun dynamisch anhand von `action_bar.minimumSizeHint()` und `profile_bar.minimumSizeHint()`, sodass keine Buttons mehr bei DPI-Skalierung abgeschnitten werden.
  - **Sichten & Sortieren:** Tippfehler `self.culling_tab` -> `self.culling_tab_view` in `MainWindow` korrigiert sowie `QTimer.singleShot(0, ...)` und Splitter-Breitenkorrektur in `CullingTabView` ergänzt, damit die mittlere Leiste bereits beim ersten Anzeigen vor dem Laden eines Bildes vollständig unbeschnitten bleibt.
  - **Sichern-Tab:** `files_container` richtet seine erzwungene Mindestbreite dynamisch an `filter_card.minimumSizeHint()` aus (mit `WA_StyledBackground`), sodass keine Überlappung mit der Baumleiste auftritt; kompakte Toolbar-Buttons (`btn_clear_filter`, `btn_sel_all`, `btn_sel_none`, `btn_sel_inv`, `btn_sort_dir`, `btn_rename`) auf `28x24` px mit `compactToolBtn`-Styling vereinheitlicht, damit alle Icons vollständig sichtbar bleiben.

## [0.33.8] - 2026-11-19

### Hinzugefügt
- **Konfigurierbare Mindestbreite für Seitenleisten (`enforce_sidebar_min_width`):**
  - Neue Option `enforce_sidebar_min_width` in `AppConfig` (Standard: `True` / *nicht unterschreiten*).
  - Konfigurierbar im Einstellungsdialog (*„Mindestbreite für Seitenleisten erzwingen“*) sowie als Schnellschalter im Zahnrad-Menü der Kopfleiste.
  - Bei deaktivierter Option können Seitenleisten in allen drei Tabs (Import-Sidebar, Culling-Leisten inkl. horizontalem Scrollbalken bei Bedarf, Transfer-Bereiche) flexibel unterhalb ihrer Mindestbreite zusammengeschoben werden.

## [0.33.7] - 2026-11-19

### Hinzugefügt
- **Integrierter Bildbetrachter (`quick_preview_dialog.py`, `single_view.py`):**
  - `QuickPreviewDialog` zum vollwertigen internen Bildbetrachter ausgebaut: stufenloser Zoom per Mausrad oder Buttons (`+`, `−`, `1:1`, `Einpassen`), Verschieben (Panning per Mausziehen im Zoom), `90°`-Drehung (`↺` / `↻` bzw. `L` / `R`) sowie Live-Zoom-Anzeige.
  - Zweistufiger interner Dekodier-Fallback: Relaxtes `PIL.Image.MAX_IMAGE_PIXELS`-Limit für übergroße Panoramen sowie nativer Qt-`QImageReader`-Fallback (inkl. EXIF-Auto-Rotation) für Formate wie SVG, WebP, TIFF-Varianten, TGA, BMP, GIF, ICO u. v. m. sowohl im integrierten Betrachter als auch in der Tab-1-Einzelansicht (`MediaSingleView`), sodass kein externes Programm mehr geöffnet werden muss.

## [0.33.6] - 2026-11-19

### Behoben
- **Mindestbreite der mittleren Aktionsleiste in „Sichten & Sortieren“ (`culling_tab.py`):**
  - Dynamische Mindestbreiten-Synchronisation (`_sync_sidebar_min_width`) ergänzt, die `sidebar_scroll.setMinimumWidth()` exakt an das tatsächliche `minimumSizeHint()` der enthaltenen Buttons und Karten (inkl. Scrollbar-Abstand) koppelt.
  - Gespeicherte Splitter-Größen (`culling_splitter_sizes`) werden beim Laden auf dieses Mindestmaß begrenzt, sodass Buttons und Rahmen der mittleren Leiste nicht mehr abgeschnitten werden können.

## [0.33.5] - 2026-11-19

### Verbessert
- **Gestochen scharfe HiDPI-Vektor-Icons (`icons.py`, `header_banner.py`):**
  - Alle 43 programmatischen Vektor-Icons in `gui_qt/styles/icons.py` auf eine eigene `QIconEngine`-Implementierung (`_VectorIconEngine`) umgestellt. Dadurch rendert Qt jedes Icon bei jeder DPI-Skalierung (100 %, 125 %, 150 %, 200 %, 4K) nativ und ohne Bitmap-Unschärfe (inkl. automatischer Abdunkelung im `Disabled`-Status).
  - Header-Logo in `HeaderBanner` nutzt nun die hochauflösende `vitrina.png`-Quelle mit `devicePixelRatio`-Skalierung für scharfe Darstellung auf HiDPI-Bildschirmen.

## [0.33.4] - 2026-11-19

### Behoben & Verbessert
- **Spalten-Synchronisation & Dynamische Breitenanpassung im Verzeichnisbaum (`culling_tree.py`):**
  - Alle Verzeichnisbaum-Instanzen (Tab 2 Culling, Tab 3 Quelle/Ziel) synchronisieren ihren sichtbaren Spaltenzustand nun sofort untereinander sowie beim Anzeigen (`showEvent`) mit der Konfiguration, sodass Haken im Menü und tatsächliche Spaltenansicht stets übereinstimmen.
  - Automatische Breitenverteilung (`_recalculate_column_widths`): Ausgeblendete Spalten geben ihren Platz nahtlos an die verbleibenden sichtbaren Spalten (insbesondere *Ordner*) ab; beim Wiedereinblenden wird stets die volle Viewport-Breite genutzt, und erst bei Unterschreiten der Mindestspaltenbreiten (`110px / 44px / 40px / 40px`) wird auf horizontales Scrollen umgeschaltet.

## [0.33.3] - 2026-11-19

### Behoben
- **Spalten-Menü im Verzeichnisbaum (`culling_tree.py`):**
  - Fehler behoben, bei dem ein Klick auf den Button *„Spalten ein-/ausblenden (Bilder, RAW, JPG)“* das Auswahlmenü nicht öffnete (`QPushButton.clicked(bool)` übergab `False` als `global_pos`, was zu einem `TypeError` in `QMenu.exec` führte).

### Verbessert & Aufgeräumt
- **Import-Sidebar entschlackt (`general_settings.py`, `main_window.py`):**
  - Tab-fremde Optionen (Culling-Aussortier-Aktion, NAS-/Familienalbum-Pfade) aus der Tab-1-Sidebar entfernt und durch einen direkten Link *„Weitere Einstellungen (NAS, Culling, Editoren)…“* zum zentralen Einstellungsdialog ersetzt.
- **Culling-Sidebar gestrafft (`culling_tab.py`):**
  - Permanente Tastaturkürzel-Karte entfernt und Statistik-Anzeige kompakt zusammengefasst, sodass alle Aktionen auch auf kleineren Bildschirmen ohne Scrollen erreichbar sind.
- **Header- & Filterleiste aufgeräumt (`header_banner.py`, `filter_bar.py`):**
  - Kompaktmodus-Schwelle auf `< 1280px` erweitert sowie Tooltips für *Historie* und *Hilfe* ergänzt.
  - Auswahl-Buttons (*Alle*, *Keine*, *Neue*) in der Filterleiste in ein kompaktes Dropdown-Menü *„Auswahl ▾“* gebündelt, um dem Suchfeld mehr Platz zu geben.
- **Einheitliche Vektor-Icons statt System-Emojis (`filter_bar.py`, `culling_tab.py`, `culling_filter.py`):**
  - System-Emojis in Dropdowns, Buttons, Suchfeldern und Sektions-Überschriften durch einheitliche Fluent-Vektor-Icons ersetzt.

## [0.33.2] - 2026-11-18

### Behoben & Verbessert
- **Optimierung der Benutzeroberfläche & Responsive Schriftgrößen:**
  - Standard-Basisschriftgröße in Stylesheets (`dark_fluent.qss`, `light_fluent.qss`) von 13px auf 12px optimiert und feiner abgestufte Typografie-Tokens (micro 9.5px, caption 10.5px, body 11.5px, subheading 13px, title 15px) eingeführt, um ein aufgeräumtes Layout auf kleineren Bildschirmen und Laptops zu erzielen.
  - Horizontale Schaltflächen-Paddings für Standard- und Aktionsbuttons (`#primaryBtn`, `#scanBtn`, `#secondaryBtn`, `#compactToolBtn`) verringert, um Text- und Icon-Abschneidungen auf schmalen Viewports zu verhindern.
  - Leere Tool- und Header-Buttons im Kompaktmodus mit minimalem Innenabstand versehen, sodass Icons stets unbeschnitten dargestellt werden.
  - Button-Texte in Import-Sidebar und Culling-Ansicht harmonisiert und gestrafft (z. B. *„🎨 Darktable (RAW) [Strg+D]“*, *„✨ Topaz Photo (JPEG) [Strg+T]“*, *„⬇ {count} Importieren ({size})“*).
- **Individuelle Vektor-Icons für Dropdown-Menüs:**
  - Neue differenzierte Vektor-Icons `get_grid_small_icon` (3x3 Kacheln) und `get_grid_large_icon` (Großbild-Rahmen) implementiert, sodass „Vorschau: Klein“, „Vorschau: Mittel“ und „Vorschau: Groß“ visuell klar unterscheidbar sind.
  - Abgleichsmenü (Reconcile) im Transfer-Tab mit typgerechten Icons für JPGs (Kamera), RAWs (Filmstreifen) und beides (Dateistapel) ausgestattet.
  - Format-, Status- und Sortier-Dropdowns im Transfer-Tab sowie Farbschema-Auswahl in den Einstellungen mit passenden Icons verfeinert.

## [0.33.1] - 2026-11-17

### Hinzugefügt
- **Vollendung der Desktop- und Icon-Umstellung auf Vitrina:**
  - Desktop-Starter `Vitrina.lnk` mit dem neuen 3D-Glas-Vitrinen-Icon und `pythonw.exe`-Direktaufruf ohne störendes Konsolenfenster auf dem Desktop eingerichtet; altes `FotoDown.lnk` automatisch bereinigt.
  - Vollständige Suite von Multi-Resolution-Icon-Assets (16, 32, 48, 64, 128, 256, 512 px) generiert und in `%LOCALAPPDATA%\Vitrina\vitrina.ico` lokal für sofortige Verfügbarkeit gesichert.
  - Multi-Resolution `QIcon`-Unterstützung in `MainWindow` und `gui_qt/app.py` für gestochen scharfe Darstellung in Taskleiste, Titelleiste und Alt-Tab bei beliebigen High-DPI-Skalierungen.
  - Standard-Zielordner in `AppConfig` auf `Vitrina_Imports` und `Vitrina_Videos` umgestellt.
  - Tkinter-Fallback-GUI (`gui/app.py`), Hilfetexte und Docstrings konsistent auf Vitrina finalisiert.
  - Installationsskripte (`install_windows.bat`, `install_linux.sh`) um automatische Bereinigung alter `FotoDown`-Starter erweitert.

## [0.33.0] - 2026-11-17

### Hinzugefügt
- **Vollständiges Rebranding zu Vitrina & Neues Anwendungs-Icon:**
  - Vollständige Umbenennung der Anwendung von *FotoDown* zu **Vitrina** in allen Modulen, GUI-Dialogen, Headern und Fenstertiteln.
  - Neues 3D-Vitrinen-Icon mit Filmstreifen-Negativ in allen Auflösungen (16px bis 770px) als PNG (`assets/vitrina.png`, `assets/icon.png` etc.) und Multi-Resolution-ICO (`assets/vitrina.ico`).
  - Neue primäre Programmeinstiegspunkte: [`vitrina.py`](vitrina.py), [`Vitrina.bat`](Vitrina.bat) und [`vitrina.sh`](vitrina.sh).
  - Automatische Desktop-Integration via [`install_windows.bat`](install_windows.bat) (`Vitrina.lnk`) und [`install_linux.sh`](install_linux.sh) (`vitrina.desktop`).
  - Nahtlose automatische Konfigurations- & Historiemigration von Legacy-`FotoDown`-Pfade in moderne `Vitrina`-Pfade ohne Datenverlust.
  - Erweiterte XMP-Workflow-Status-Tags: schreibt standardmäßig `vitrina:WorkflowStatus` und liest abwärtskompatibel sowohl `vitrina:` als auch `fotodown:`.
  - Vollständige Dokumentationsaktualisierung (`README.md`, `INSTALL.md`) und Packaging-Umstellung auf `Vitrina-v0.33.0-*`.

### Behoben
- **Fehlender `QPixmap`-Import in `header_banner.py` behoben:**
  - `QPixmap` in `gui_qt/widgets/header_banner.py` importiert, um saubere Logo-Skalierung im Header zu gewährleisten.
- **Konsistente XMP-Aktualisierung bei vorhandenen Sidecars (`xmp_sync.py`):**
  - Aktualisierung beider Tags (`vitrina:WorkflowStatus` und `fotodown:WorkflowStatus`) bei Re-Write eines existierenden Sidecars.

### Behoben
- **PySide6 C++ Shutdown Segfault behoben (`run_tests.py`, `.github/workflows/release.yml`):**
  - Dedizierten Test-Runner `run_tests.py` hinzugefügt, der nach erfolgreichem Durchlauf aller Tests `os._exit(0)` ausführt. Dies verhindert den bekannten Qt6/PySide6 Segmentation Fault (Exit-Code 139) während der Garbage-Collection-Teardown-Phase des Python-Interpreters in CI-Umgebungen.

## [0.32.12] - 2026-11-17

### Behoben
- **Fehlender `QImage`-Import in `main_window.py` behoben:**
  - `QImage` in `PySide6.QtGui` sowie `from __future__ import annotations` in [`gui_qt/main_window.py`](gui_qt/main_window.py) ergänzt. Dies behebt den `NameError: name 'QImage' is not defined` unter Python 3.11 auf den CI-Runnern.
- **Validierungsreihenfolge in `external_tools.py` korrigiert:**
  - Dateitypprüfung (RAW/JPEG) erfolgt in `launch_darktable` und `launch_topaz_photo` nun vor der Pfadprüfung der ausführbaren Datei, wodurch fehlerhafte Ablehnungen bei nicht installierten Tools vermieden werden.

## [0.32.11] - 2026-11-17

### Behoben
- **Gezielte Pfad-Traversierung in `CullingDirectoryTreeWidget.select_folder` (`culling_tree.py`):**
  - Vor der Traversierung wird geprüft, ob der Zielordner innerhalb des Baum-Wurzelverzeichnisses (`root_path`) liegt.
  - Anstelle eines rekursiven Komplettscans aller Verzeichnisse des gesamten Dateisystems werden nur die Pfadkomponenten des Zielordners schrittweise expandiert. Dies verhindert Speicherüberläufe und extreme Laufzeiten.
- **Vermeidung von verwaisten Prozessen im Headless-Modus (`quick_preview_dialog.py`):**
  - Öffnen von Originaldateien via `QDesktopServices.openUrl` wird während Headless-Tests (`FOTODOWN_HEADLESS_TEST`) unterdrückt, sodass keine externen Viewer (`xdg-open`, `vim`) im CI-Runner gestartet werden.

## [0.32.10] - 2026-11-17

### Behoben
- **PySide6 / Shiboken6 Refcount-Fehler behoben (`culling_tree.py`, `tree_view.py`, `rename_dialog.py`):**
  - Explizites Instanziieren von `QBrush(QColor(...))` bei `setForeground()`-Aufrufen in allen Standard-Items und Views anstelle der impliziten Konvertierung von `QColor`. Dies behebt den fatalen Fehler `Fatal Python error: none_dealloc: deallocating None` (Exit-Code 134) unter PySide6 auf Linux-Runnern.

## [0.32.9] - 2026-11-17

### Behoben
- **Release-Workflow im CI (`.github/workflows/release.yml`):**
  - Direkte Ausführung von `xvfb-run -a -s "-screen 0 1920x1080x24" python -m unittest discover -v tests` ohne Subshell-Piping (`| tee`), wodurch Hänger durch offene Datei-Deskriptoren im Ubuntu-Runner vermieden werden.
  - Umgebungsvariablen `PYTHONUNBUFFERED=1` und `QT_LOGGING_RULES="*.debug=false"` für sofortiges Logging und reduzierte Debug-Meldungen hinzugefügt.

## [0.32.8] - 2026-11-17

### Behoben
- **Hintergrund-Thread im Testlauf deaktiviert (`gui_qt/main_window.py`):**
  - Automatischer Start von `DriveWatcherThread` wird während Headless-Unit-Tests (`FOTODOWN_HEADLESS_TEST`) übersprungen, um zu verhindern, dass ein endloser Thread-Loop die Test-Suite im CI-Runner blockiert.
  - Explizites Beenden und Freigeben von `MainWindow`- und `TransferTabView`-Instanzen in den Unit-Tests ergänzt.
  - `timeout-minutes: 10` im Release-Workflow hinzugefügt.

## [0.32.7] - 2026-11-17

### Behoben
- **Fehlender `Set`-Typimport in `culling_model.py` behoben:**
  - `Set` in `from typing import ...` sowie `from __future__ import annotations` in [`gui_qt/models/culling_model.py`](gui_qt/models/culling_model.py) ergänzt. Dies behebt den `NameError: name 'Set' is not defined` unter Python 3.11 auf den GitHub Actions CI-Runnern.

## [0.32.6] - 2026-11-17

### Verbessert
- **Detaillierte GitHub Actions Fehlerdiagnose (`.github/workflows/release.yml`):**
  - Ausgabe des Testprotokolls bei Testfehlern direkt in das GitHub Step-Summary (`$GITHUB_STEP_SUMMARY`) integriert, um CI-Fehlschläge sofort transparent einzusehen.

## [0.32.5] - 2026-11-17

### Behoben
- **Stabilität der GitHub Actions Test-Suite (`.github/workflows/release.yml`, Test-Dateien):**
  - Installation von `libfontconfig1`, `fonts-dejavu-core` und `libgl1-mesa-dri` im Ubuntu-Runner hinzugefügt, um Font-Rendering-Abstürze (SIGSEGV Exit-Code 139) zu verhindern.
  - Python-Aufruf mit `-X faulthandler` und `-v` für lückenlose Absturzdiagnostik ausgestattet.
  - Harte `offscreen`-Erzwingung in `test_responsive_and_typography.py`, `test_theme_and_icons.py` und `test_qt_and_linux.py` flexibilisiert, sodass bei vorhandenem Xvfb-Display (`DISPLAY`) nativer X11/XCB-Betrieb ohne Display-Konflikte genutzt wird.

## [0.32.4] - 2026-11-17

### Behoben & Verbessert
- **Korrektur der GitHub Actions Release-Pipeline (`.github/workflows/release.yml`):**
  - **Headless Linux-Abhängigkeiten:** Installation der für PySide6 und Qt6 unter Ubuntu erforderlichen XCB-, EGL- und Grafikbibliotheken (`libegl1`, `libgl1`, `libxkbcommon-x11-0`, `libxcb-*`) und Xvfb hinzugefügt.
  - **Headless Testausführung:** Test-Suite wird nun mit `xvfb-run --auto-servernum` und `QT_QPA_PLATFORM=offscreen` ausgeführt, wodurch Fehler wie `Could not load the Qt platform plugin "xcb"` im CI-Lauf behoben sind.
  - **Manueller Workflow-Trigger:** `workflow_dispatch` ergänzt, sodass Release- und Paketierungs-Builds bei Bedarf auch manuell im GitHub Actions Webinterface gestartet werden können.
- **Vollständigkeit der Paketierung (`package.py`):**
  - Einbindung der Fluent-Stylesheets (`dark_fluent.qss`, `light_fluent.qss`) in die erzeugten ZIP- und TAR.GZ-Installationsarchive sichergestellt (bisher wurden nur reine `.py`-Dateien erfasst).
  - Einbindung der Tkinter-Fallback-Module (`gui/`) in die Pakete aufgenommen.
  - Neuer automatisierter Test `test_collect_project_files_includes_stylesheets_and_fallbacks` zur Sicherung der Paket-Vollständigkeit.

## [0.32.3] - 2026-11-17

### Verbessert
- **Dezente, zeilenweise abwechselnde Hintergrundfarben (Zebra-Striping) für Tabellen und Verzeichnisbäume:**
  - **Verzeichnisbäume (`gui_qt/views/culling_tree.py`, `gui_qt/views/tree_view.py`):**
    - `setAlternatingRowColors(True)` im zentralen Verzeichnisbaum aktiviert, sodass die Baumansicht im Sichten-Tab sowie in beiden Hälften von „Sichern & Archivieren“ nun zeilenweise abwechselnde Hintergrundtöne erhält.
  - **Listen- und Tabellenansichten (`gui_qt/views/table_view.py`, `gui_qt/views/transfer_tab.py`, `gui_qt/dialogs/history_dialog.py`, `gui_qt/dialogs/rename_dialog.py`):**
    - Durchgängig aufeinander abgestimmte Zebra-Farben für alle Datei-, Übertragungs- und Vorschautabellen.
  - **Optimierte Farbwerte in den Themes (`light_fluent.qss`, `dark_fluent.qss`):**
    - **Heller Modus:** Sanfter Wechsel zwischen Basis-Weiß (`#ffffff`) und feinem Schiefergrau (`alternate-background-color: #f1f5f9;`), ergänzt durch dezente Hover- (`#e2e8f0`) und Selection-Zustände (`#bae6fd`).
    - **Dunkler Modus:** Feine Kontrastierung zwischen tiefem Dunkelblau (`#090d16`) und weichem Nachtblau (`alternate-background-color: #162032;`), mit passenden Hover-Effekten (`#1e293b`).

## [0.32.2] - 2026-11-17

### Behoben & Verbessert
- **Blendfreies, augenschonendes Farbschema für den Hellen Modus (Fluent Light):**
  - **Sanfter Schiefer-Neutral-Hintergrund (`#f1f5f9`):** Das bisherige sterile und blendende Reinweiß als Basishintergrund wurde durch ein augenschonendes, sanftes Neutralgrau (`#f1f5f9`, Slate 100) für Fenster und Arbeitsbereiche ersetzt (analog Fluent 2 / macOS System Light).
  - **Strukturierte Oberflächen & Karten:** Karten (`#cullingSidebarCard`, `#folderCard`, `#filterCard`, `#treeHeaderCard`, `#storageCard`, `#renameConfigCard`) heben sich nun als saubere weiße Oberflächen mit dezenten, klaren Rändern (`#cbd5e1`) weich vom Basishintergrund ab.
  - **Kopfzeile (`#headerBanner`):** Nutzt nun ein sanftes Off-White (`#f8fafc`) mit Schiefer-Trennlinie (`#cbd5e1`), um visuelle Harmonie zu gewährleisten.
- **Vollständige Beseitigung aller verbliebenen dunklen Buttons im Hellen Modus:**
  - **Sichten & Sortieren (`gui_qt/views/culling_tab.py`):**
    - Alle 7 Seitenleisten-Karten von starren Inline-Dunkelstilen (`#0f172a` / `#1e293b`) befreit; sie erben nun über `#cullingSidebarCard` das aktive Farbschema.
    - Buttons für Aktualisieren (`#compactToolBtn`), RAW/JPG-Umschaltung (`#cullingToggleRawJpg`), Vor/Zurück (`#cullingNavBtn`), 100%-Schärfelupe (`#cullingZoomBtn`), Sterne-Bewertung (`#cullingStarBtn`), Behalten (`#cullingPickBtn`), Ablehnen (`#cullingRejectBtn`), Workflow-Status (`#cullingWfBtn`), externe Editoren (`#cullingDarktableBtn`, `#cullingTopazBtn`) und Ablehnungs-Aktion (`#cullingApplyRejectBtn`) komplett auf adaptive Hell-/Dunkel-Stylesheets umgestellt.
    - Dynamische Bewertungs- und Workflow-Zustände passen Hintergrund und Textfarbe im Hellen Modus an, sodass keine unlesbaren dunklen Flächen mehr verbleiben.
    - Minimaler Toolbar-Streifen über der Leinwand (`#cullingCanvasTopStrip`) und Filmstreifen-Toggle-Button erstrahlen im Hellen Modus in freundlichen Hellgrau-Tönen.
    - Horizontaler Filmstreifen (`FilmstripBar`): Dunkle Inline-Hintergründe entfernt; Filmstreifen (`#cullingFilmstrip`) und Thumbnail-Karten (`#filmstripCard`) adaptieren sich nativ an Hell und Dunkel.
  - **Sichern & Archivieren (`gui_qt/views/transfer_tab.py`):**
    - Die Aktionsbuttons der Mittelsäule (`Abgleich ▾`, `Alle kopieren`, `Alle verschieben`, `Kopieren`, `Verschieben`) besitzen keine starren `#1e293b`-Inline-Stile mehr, sondern werden über `#btnReconcile`, `#btnCopyAll`, `#btnMoveAll`, `#btnCopySel` und `#btnMoveSel` im Stylesheet für Hell und Dunkel geführt.
    - Im Hellen Modus erscheinen sie nun auf sanft getönten Flächen (`#fffbeb`, `#f0f9ff`, `#f0fdfa`) mit kräftigen Akzentfarben.
    - Splitter-Griffe und Trennlinien von `#334155` befreit.
  - **Einstellungen & Profil (`gui_qt/dialogs/settings_dialog.py`, `gui_qt/widgets/profile_bar.py`):**
    - `QGroupBox`-Container und Vorschaukarten (`#settingsPreviewCard`) im Hellen Modus mit hellem Hintergrund und passenden Randfarben versehen.
    - Harte Cyan-Schriftzüge (`#38bdf8`) durch kontrastreiches Blau (`#0284c7`) im Hellen Modus ersetzt.
  - **Automatische Icon-Farbpalette (`gui_qt/styles/icons.py`):**
    - Alle Standard-Vektor-Icons (`get_plus_icon`, `get_minus_icon`, `get_collapse_panel_icon`, `get_expand_panel_icon`, `get_filmstrip_icon`, `get_gear_icon`, `get_columns_icon`, `get_sort_icon`, `get_files_icon`, `get_list_icon`, `get_grid_icon`, `get_check_all_icon`, `get_uncheck_all_icon`, `get_invert_icon`, `get_quick_icon`, `get_clear_icon`, `get_swap_icon`) passen ihre Standardfarbe nun automatisch an das aktive Farbschema an (`#334155` bei Hell, `#cbd5e1` bei Dunkel).

## [0.32.1] - 2026-11-17

### Behoben
- **Helles Farbschema (Fluent Light) für Verzeichnisbaum, Seitenleiste und Panels vollständig harmonisiert:**
  - **Verzeichnisbaum (`gui_qt/views/culling_tree.py`):** Bisherige starre Inline-Hintergründe (`#090d16` und `#0f172a`) entfernt; der Verzeichnisbaum erbt nun dynamisch den sauberen hellen Hintergrund (`#ffffff`) und die Kopfzeile (`#f1f5f9`) aus `light_fluent.qss`.
  - **Dynamische Text- und Icon-Farben im Baum:** Die Zähler (Bilder gesamt, RAW, JPG) passen sich nun dynamisch an das Farbschema an: Im Light Mode dunkle, kontraststarke Schrift (`#0f172a`, `#be185d`, `#0284c7`) statt unsichtbarem Weiß (`#f8fafc`). Ordner-Icons und Toolbar-Buttons aktualisieren sich bei Schemaumschaltung ohne Neustart.
  - **Einklappbare Seitenleiste (`gui_qt/views/culling_left_dock.py`):** Entfernen harter Dunkelstile aus dem 36px-Streifen und dem Tab-Widget; beide passen sich nativ an das Hell- und Dunkel-Stylesheet an (`#cullingLeftDockStrip`, `#cullingLeftDockTabs`).
  - **Filter-Panel (`gui_qt/views/culling_filter.py`):** Kopfzeile, Filterkarten und Dropdown-Menüs von starren Inline-Dunkelstilen befreit; Filterkarten erscheinen im Light Mode nun als weiße Karten mit dezentem Rahmen (`#cbd5e1`).
  - **Sichern & Archivieren (`gui_qt/views/transfer_tab.py`):** Ordner-Karten (`#folderCard`), Filterleiste (`#filterCard`), Mittelsäule (`#centerActionPanel`) und Thumbnail-Gitter erben nun das globale Farbschema; Platzhalter-Thumbnails verwenden im Light Mode hellgrauen Hintergrund (`#e2e8f0`).
  - **EXIF-Inspektor & Histogramm (`gui_qt/widgets/exif_inspector.py`):** Dynamischer heller Hintergrund (`#f8fafc`) und Rasterlinien für das Histogramm im Light Mode; Vorschaukarten und Metadaten-Chips adaptiv gestaltet.
  - **Empty-State-Widget (`gui_qt/widgets/empty_state.py`):** Weißer Kartenhintergrund im Light Mode und neues Vektor-Kamera-Icon (`get_camera_icon()`) anstelle roher Emojis.
  - **Dialoge (`gui_qt/dialogs/settings_dialog.py`, `gui_qt/dialogs/rename_dialog.py`, `gui_qt/dialogs/quick_preview_dialog.py`):** Entfernen dunkler Inline-Hintergründe von Konfigurationskarten, Buttons und Chips; einheitliche Lesbarkeit bei hellen Hintergründen garantiert.

## [0.32.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Responsive Breakpoints & Laptop-Kompaktmodus ([`gui_qt/main_window.py`](gui_qt/main_window.py), [`gui_qt/widgets/header_banner.py`](gui_qt/widgets/header_banner.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - Automatischer **Kompaktmodus** auf kleineren Bildschirmen und Fenstern (`< 1180px`, z. B. 1366x768 oder 1080p @ 125–150% Skalierung):
    - **Header:** Verkürzte Quellordner-Beschriftung (*„Quelle:“* statt *„Speicherkarte / Laufwerk:“*), prägnante Tab-Titel (*„1. Import“*, *„2. Sichten“*, *„3. Sichern“*) und platzsparende Icon-Buttons für Neu laden, Auswerfen, Historie und Hilfe sparen über 220px horizontalen Platz.
    - **Tab 1 (Importieren):** Schlankere Sidebar-Mindestbreite (von 390px auf 280px herabgesetzt) und dynamische Splitter-Startbreite (300px auf Laptops), wodurch dem Foto-Arbeitsbereich deutlich mehr Raum bleibt.
    - **Tab 3 (Sichern & Archivieren):** Kompakte Aktionsspalte (Schrumpfung von 110px auf 46px mit zentrierten Vektor-Icon-Buttons) und verkürzte Suchplatzhalter (*„Suchen...“*) verhindern Überlauf und horizontales Scrollen auf 1280px-Laptops.
- **Typografie-Standardisierung & Tokens ([`gui_qt/styles/dark_fluent.qss`](gui_qt/styles/dark_fluent.qss), [`gui_qt/styles/light_fluent.qss`](gui_qt/styles/light_fluent.qss)):**
  - Einführung einer 5-stufigen, modularen Typografie-Skala (`.microText` 10px, `.captionText` 11px, `.bodyText` 12px, `.subheadingText` 14px, `.titleText` 16px) sowie `.textMuted`, `.textAccent` und `.textMono`.
  - Konsistente Anwendung in Dark- und Light-Stylesheets.
- **Automatisches Text-Eliding ([`gui_qt/widgets/elided_label.py`](gui_qt/widgets/elided_label.py)):**
  - Neues wiederverwendbares Widget `ElidedLabel`: Kürzt überlange Dateipfade und Namen automatisch in der Mitte (`Qt.TextElideMode.ElideMiddle`), behält Dateiendungen sichtbar und zeigt den vollständigen Pfad im Tooltip.
  - Integriert in `MediaSingleView`, `PatternEditorWidget`, `ExifInspectorWidget` und `QuickPreviewDialog`.
- **Ultrawide-Ergonomie (21:9 & 32:9 Monitore):**
  - Begrenzung der Sidebar-Maximalbreite auf 480px in Tab 1, damit Formulare und Namensmuster auf Breitbildmonitoren nicht unlesbar auseinandergezogen werden.
  - Maximale Begrenzungen für Dialoge (`SettingsDialog` max 950x850, `BatchRenameDialog` max 1200x850), um ermüdende Augenbewegungen auf Ultrawide-Monitoren zu vermeiden.

## [0.31.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Vollständig durchgängige Vektor-Icons ([`gui_qt/styles/icons.py`](gui_qt/styles/icons.py)):**
  - Alle bisherigen rohen Text-Emojis in Haupt-Tabs, Toolbars, Buttons und Dialogen wurden durch native, pixelgenaue QPainter-Vektor-Icons ersetzt.
  - Neue Vektor-Icons: `get_import_icon()`, `get_culling_icon()`, `get_archive_icon()`, `get_tag_icon()`, `get_fullscreen_icon()`, `get_fullscreen_exit_icon()`, `get_zoom_icon()`, `get_zoom_fit_icon()`, `get_info_icon()`, `get_save_icon()`, `get_trash_icon()`, `get_folder_open_icon()`, `get_theme_icon()`, `get_eject_icon()`, `get_history_icon()`, `get_help_icon()`, `get_star_icon()`.
  - Plattformübergreifend stabil ohne fehlende Glyphen oder Tofu-Kästchen (`[?]`) auf Linux.
  - Dynamische Farb-Paletten: Icons passen ihre Standardfarben automatisch an das aktive Farbschema an (helles Grau/Blau im Dark Mode, dunkles Schiefergrau/Himmelblau im Light Mode).
- **Zwei-Farbschema-Architektur & Light-Mode ([`gui_qt/styles/light_fluent.qss`](gui_qt/styles/light_fluent.qss), [`gui_qt/styles/theme.py`](gui_qt/styles/theme.py)):**
  - Neues offizielles **Fluent Light Theme** (`light_fluent.qss`) mit dunkler Schrift (`#0f172a`) auf weißem/hellgrauem Hintergrund (`#ffffff` / `#f8fafc`) für hervorragenden Kontrast (WCAG AAA 14.8:1).
  - Neuer `ThemeManager` mit automatischer Erkennung des Betriebssystem-Farbschemas (Windows & Linux).
  - Farbschema-Umschaltung (*Dunkel (Fluent Dark)*, *Hell (Fluent Light)*, *Automatisch (System)*) direkt über das Header-Zahnradmenü sowie im Einstellungsdialog unter *„Einzelansicht & Farbschema“*.
  - Das gewählte Farbschema wird dauerhaft in der `config.json` (`theme`) gespeichert und beim nächsten Start automatisch wiederhergestellt.
- **Konsistente UI-Aktualisierung:**
  - Header-Tabs (`1. Importieren`, `2. Sichten & Sortieren`, `3. Sichern & Archivieren`) nutzen nun das zentrale Stylesheet via `#headerTabBtn` anstelle starrer Inline-Styles.
  - Aktualisierte Buttons in `FilterBarWidget` (`EXIF`), `ProfileBarWidget` (Vektor-Icons für Speichern, Neu, Löschen), `QuickPreviewDialog` (*„Original öffnen“*, *„Schließen“*) und `BatchRenameDialog`.

## [0.30.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Versionsübergreifende Einstellungsübernahme & Konfigurations-Migration ([`core/config.py`](core/config.py)):**
  - Automatisches Auffinden und Migrieren bestehender Konfigurationen über Versionen und Pfade hinweg (Windows `LOCALAPPDATA`, `APPDATA`, Linux XDG/Home, portable Installationsverzeichnisse und Vorversionen-Ordner).
  - Beim Starten einer neuen Programmversion bleiben alle bisherigen individuellen Einstellungen, Pfade, Namensmuster und Ansichten vollständig erhalten; neu hinzugekommene Einstellungsoptionen werden nahtlos mit Standardwerten ergänzt.
  - Versions-Tracking (`last_known_version`) speichert die jeweils aktive Version in `config.json`.
- **Automatisches Öffnen der Originaldatei bei fehlender interner Vorschau ([`gui_qt/dialogs/quick_preview_dialog.py`](gui_qt/dialogs/quick_preview_dialog.py)):**
  - Kann für eine Datei in der Vollbilddarstellung keine interne Vorschau erzeugt werden (z. B. bei bestimmten RAW-Formaten oder Videos), wird die Originaldatei nun automatisch im Standardprogramm des Betriebssystems geöffnet.
  - Neuer Button *„📂 Original öffnen“* im Vorschaufenster erlaubt jederzeit das direkte Öffnen der Originaldatei im externen Editor / Bildbetrachter.
- **Batch-Umbenennungsfunktion in „Sichern und Archivieren“ ([`gui_qt/dialogs/rename_dialog.py`](gui_qt/dialogs/rename_dialog.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - Neue Schaltfläche *„🏷️ Umbenennen“* in beiden Seiten (Quelle und Ziel/NAS) von Tab 3.
  - Übernimmt alle markierten Dateien in den neuen Dialog [`BatchRenameDialog`](gui_qt/dialogs/rename_dialog.py).
  - Volle Konfiguration wie im Importieren-Tab: Dateinamen-Muster mit klickbaren Platzhaltern (`{YYYY}`, `{MM}`, `{DD}`, `{hh}`, `{mm}`, `{ss}`, `{camera}`, `{orig_name}`, `{num:04d}`, `{ext}`) und Startnummer.
  - Interaktive Live-Vorschautabelle mit Status aller umzubenennenden Dateien.
  - Synchrones Umbenennen von Begleitdateien (RAW/JPG-Paare und `.xmp`-Sidecars) sowie integrierter Kollisionsschutz (`_1`, `_2`).

## [0.29.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Gekoppelte Spaltenbreitenänderung in Listenansichten ([`gui_qt/widgets/paired_header.py`](gui_qt/widgets/paired_header.py), [`gui_qt/views/table_view.py`](gui_qt/views/table_view.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py), [`gui_qt/dialogs/history_dialog.py`](gui_qt/dialogs/history_dialog.py)):**
  - Neuer `PairedHeaderView`: Beim Ziehen am rechten Rand einer Spalte nach rechts wird die Spalte links breiter und die direkt rechts angrenzende Spalte um denselben Betrag kleiner (Splitter-Verhalten).
  - Beim Ziehen nach links verhält es sich umgekehrt: Die linke Spalte wird schmaler und die rechte Spalte breiter.
  - Berücksichtigt automatisch Mindestbreiten (`minimumSectionSize`), unsichtbare/ausgeblendete Spalten und verhindert unerwünschte Nebeneffekte bei programmatischen Tabellen-Setups.
- **Vollbildvorschau in eigenem Fenster bei Doppelklick ([`gui_qt/dialogs/quick_preview_dialog.py`](gui_qt/dialogs/quick_preview_dialog.py), [`gui_qt/views/single_view.py`](gui_qt/views/single_view.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - Doppelklick mit der linken Maustaste auf eine beliebige Bildvorschau öffnet nun sofort eine gestochen scharfe Vollbildvorschau des Bildes in einem eigenständigen neuen Fenster (`QuickPreviewDialog.showFullScreen()`).
  - Unterstützt in allen Workflows:
    - **Tab 1 (Importieren):** Galerie-Kacheln, Tabellenzeilen, Einzelansicht und Zielstruktur.
    - **Tab 2 (Sichten & Sortieren):** Großes Vorschaubild (`CullingCanvasWidget`) und Filmstreifen-Miniaturbilder (`FilmstripBar`).
    - **Tab 3 (Sichern & Archivieren):** Vorschau-Kacheln (Klein/Mittel/Groß) und Tabellenzeilen für Quelle und Ziel.
  - Doppelklick auf das Bild im Vollbildmodus schaltet bequem zwischen Vollbild und normalem Fenstermodus um (alternativ per Taste `F11`).
  - Unterstützung für `ScanItem`, `CullingItem`, `TransferItem` sowie reguläre Dateipfade mit EXIF-Chips, Schärfebetrachtung bis 4K und Tastaturnavigation.

## [0.28.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Installations- & Verteilungspakete für Windows und Linux ([`package.py`](package.py), [`.github/workflows/release.yml`](.github/workflows/release.yml)):**
  - Automatisches Erstellen von eigenständigen Installationsarchiven für Windows (`FotoDown-v0.28.0-Windows.zip`) und Linux (`FotoDown-v0.28.0-Linux.tar.gz`) inklusive automatischer Prüfsummenberechnung (`SHA256SUMS-v0.28.0.txt`).
  - GitHub Actions Workflow zum automatisierten Testen, Packen und Bereitstellen als Release-Assets bei Tag-Pushs.
- **Vollständige Persistenz aller Ansichten, Layouts und Einstellungen ([`core/config.py`](core/config.py), [`gui_qt/main_window.py`](gui_qt/main_window.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/culling_left_dock.py`](gui_qt/views/culling_left_dock.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - **Fensterzustand & Geometrie:** Fenstergröße (`window_width`, `window_height`), Vollbildmodus (`window_fullscreen`), Maximiert-Status (`window_maximized`) und der zuletzt aktive Haupt-Workflow-Tab (`active_tab`) werden beim Beenden gespeichert und beim nächsten Programmstart exakt wiederhergestellt.
  - **Tab 1 (Importieren):** Aktive Ansichtsart (`import_view_mode`: Tabelle, Galerie, Einzelansicht, Zielstruktur), Zoomgröße der Galerie-Kacheln (`import_gallery_thumb_size`), Ein-/Ausklappzustände der drei Seitenleisten-Abschnitte (`box_paths`, `box_patterns`, `box_general`), Splitter-Breiten und Sichtbarkeit des EXIF-Inspektors werden persistent gesichert.
  - **Tab 2 (Sichten & Sortieren):** Filmstreifen-Sichtbarkeit (`culling_show_filmstrip`), Zustand des linken Navigationsdocks (`culling_dock_collapsed`, `culling_dock_tab`: Verzeichnisse vs. Filter), Splitter-Größen und Ordnersortierung (A-Z / Z-A) bleiben erhalten.
  - **Tab 3 (Sichern & Archivieren):** Datei-Anzeige (Dateien ein-/ausblenden `transfer_source_show_files` / `transfer_target_show_files`), Darstellungsmodus (Liste vs. Kacheln 80/140/200 px), Sortierkriterium & Sortierrichtung, Verzeichnisbaum-Sichtbarkeit und Splitter-Aufteilungen werden für Quelle und Ziel getrennt gespeichert und wiederhergestellt.

## [0.27.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Dauerhafte Speicherung & Wiederherstellung aller Einstiegspunkte ([`core/config.py`](core/config.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - Alle gewählten Einstiegspunkte (Root-Verzeichnisse) der Navigationsbäume in *2. Sichten & Sortieren* (`culling_root_folder`) sowie in *3. Sichern & Archivieren* für Quelle (`transfer_source_dir`) und Ziel/NAS (`transfer_target_dir`) werden nun persistent gespeichert und beim nächsten Programmstart garantiert als Einstiegspunkt wiederhergestellt.
  - Fehler behoben, bei dem ein statischer `default_root`-Fallback konfigurierte Einstiegspunkte überschrieben hat.
  - Zuletzt geöffnete Ordner für Quelle (`transfer_source_last_folder`) und Ziel (`transfer_target_last_folder`) werden ebenfalls gespeichert und beim Wechseln der Tabs oder erneutem Öffnen direkt geladen.
  - Direkte Synchronisation: Wird ein neuer Einstiegspunkt im Verzeichnisbaum gewählt, wird er sofort in der Konfiguration persistiert und bei Bedarf im Arbeitsbereich geöffnet.

## [0.26.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Vollbildmodus per F11 ([`gui_qt/main_window.py`](gui_qt/main_window.py), [`gui_qt/widgets/header_banner.py`](gui_qt/widgets/header_banner.py), [`gui_qt/dialogs/quick_preview_dialog.py`](gui_qt/dialogs/quick_preview_dialog.py)):**
  - Globale Taste **F11** schaltet nun das Hauptanwendungsfenster unterbrechungsfrei in den Vollbildmodus (`showFullScreen()`) und beim erneuten Drücken wieder zurück in den vorherigen Fenstermodus (maximiert oder normale Fenstergröße).
  - Zusätzlicher Menüeintrag *„⛶ Vollbildmodus (F11)“* im Konfigurationsmenü des Headers.
  - Vollbild-Umschaltung per **F11** auch im Dialog der Schnellvorschau (`QuickPreviewDialog`) integriert.
  - Dokumentation aller Tastaturkürzel inklusive F11 im Hilfe-Dialog (`HelpDialog`) sowie in der `README.md`.

## [0.25.0] - 2026-11-17

### Hinzugefügt & Verbessert
- **Massiver Performance- & Darstellungs-Boost bei Vorschauen und Culling:**
  - **7,5-mal schnellere Thumbnail-Konvertierung ([`gui_qt/workers/thumb_worker.py`](gui_qt/workers/thumb_worker.py)):**
    - Ersatz der CPU-intensiven PNG-Zwischencodierung im RAM durch direkte, verlustfreie Speicherübergabe (`QImage(raw_bytes, ...)`).
  - **Vollständig asynchrones Multithreading im Filmstrip ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
    - Filmstrip-Miniaturbilder werden nun parallel über Hintergrund-Threads (`QThreadPool.globalInstance()`) geladen. Der Haupt-GUI-Thread bleibt zu 100 % flüssig und frei von Rucklern.
  - **LRU-Speichercache & Lookahead-Prefetching ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/single_view.py`](gui_qt/views/single_view.py)):**
    - Hochauflösende Vorschau-Pixmaps werden im RAM gecacht. Hin- und Herwechseln zwischen Fotos (z. B. zum Schärfevergleich mit `A`/`D`) erfolgt verzögerungsfrei in **0 ms ohne erneuten Festplattenzugriff**.
    - Während ein Foto betrachtet wird, lädt ein Hintergrund-Worker benachbarte Bilder ($N+1$, $N-1$, $N+2$) im Voraus in den Cache, sodass das nächste Bild beim Tastendruck sofort bereitsteht.
  - **Skalierungs-Caching in Galerie-Karten ([`gui_qt/views/delegates.py`](gui_qt/views/delegates.py)):**
    - Vermeidet teure Neuberechnungen von `SmoothTransformation` bei jedem einzelnen Scroll-Frame der Galerie.
  - **High-DPI-Schärfe & 4K-UHD-Vorschauqualität ([`core/thumbnail.py`](core/thumbnail.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/single_view.py`](gui_qt/views/single_view.py)):**
    - Berücksichtigung von `devicePixelRatioF()` verhindert Interpolationsunschärfen auf 4K-, UHD- und 125%/150%-skalierten Bildschirmen.
    - Anhebung der maximalen Vorschaudimension von 2560px auf 3840px (4K) für deutlich höhere Detailtreue. Volle native Auflösung ohne Skalierung bei `max_dim <= 0`.
  - **In-Memory-Beschleunigung beim Ordnerscan ([`gui_qt/models/culling_model.py`](gui_qt/models/culling_model.py)):**
    - Tausende redundante `os.path.exists()`-Netzwerkzugriffe auf NAS- und Dateisysteme werden durch In-Memory-Sets und Monatsordner-Caching ersetzt.

## [0.24.0] - 2026-11-15

### Hinzugefügt & Verbessert
- **Konfigurierbare Abgleich-Methoden im Einstellungsmenü ([`gui_qt/dialogs/settings_dialog.py`](gui_qt/dialogs/settings_dialog.py), [`core/config.py`](core/config.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - Neue Konfigurationsoption *„Dateiabgleich-Methode (Sichern & Archivieren)“* (`transfer_reconcile_method`) im Einstellungsmenü unter *„🏠 NAS & Archivierung“*:
    - **📁 Namensgleichheit (Dateiname):** Blitzschneller Abgleich über Dateinamen (Groß-/Kleinschreibung tolerant).
    - **📅 EXIF-Aufnahmezeit (`DateTimeOriginal`):** Gleicht Fotos über ihren exakten Metadaten-Aufnahmezeitpunkt ab. Erkennt Fotos auch dann zuverlässig als vorhanden, wenn sie beim Import oder Archivieren umbenannt wurden.
    - **🔒 SHA-256 Prüfsumme:** Bit-genauer Inhaltsabgleich zur 100%igen Duplikatserkennung (optimiert mit Dateigrößen-Vorfilterung zur Minimierung von Netzwerklasten).
  - Anzeige der aktuell aktiven Methode im Ausklappmenü des Abgleich-Buttons inklusive Schnellzugriff auf die Programmeinstellungen.
  - Das Status-Label im Aktionsbereich zeigt nun transparent die verwendete Methode an (z. B. *„✓ 14 fehlende RAWs markiert (EXIF-Zeit)“* oder *„✓ Ziel aktuell (0 fehlen, SHA-256)“*).

## [0.23.0] - 2026-11-13

### Hinzugefügt & Verbessert
- **Dateiabgleich & automatische Markierung fehlender Dateien (JPG, RAW, beide) ([`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py), [`gui_qt/styles/icons.py`](gui_qt/styles/icons.py)):**
  - Neuer Button *„Abgleich ▾“* im zentralen Aktionsbereich von *3. Sichern & Archivieren*:
    - **Fehlende JPGs markieren:** Ermittelt alle JPG-Dateien, die links vorhanden sind, aber im rechten Zielordner noch fehlen, und markiert sie.
    - **Fehlende RAWs markieren:** Ermittelt alle RAW-Dateien, die links vorhanden sind, aber rechts noch fehlen, und markiert sie.
    - **Beides (RAW & JPG) markieren:** Ermittelt alle fehlenden Bilddateien auf einmal und markiert sie für den Transfer.
  - Die nicht vorhandenen Dateien werden direkt links zur Übertragung ausgewählt, sodass sie mit einem einzigen Klick auf *„Kopieren“* (oder *„Verschieben“*) gesichert werden können.
  - Sofortiges visuelles Feedback über ein Status-Label im Aktionsbereich (z. B. *„✓ 14 fehlende RAWs links markiert“* oder *„✓ Ziel aktuell (0 fehlen)“*).
  - Neues Vektor-Icon `get_search_icon` in `gui_qt/styles/icons.py` für Lupe/Abgleich.
- **Vollständige Pfadanzeige beim Einstiegspunkt der Ordnerauswahl ([`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py)):**
  - Beim Einstiegspunkt im Verzeichnisbaum (sowohl in *2. Sichten & Sortieren* als auch in *3. Sichern & Archivieren*) wird nun der vollständige Pfad angezeigt statt nur der Ordnername.
  - Das Einstiegspunkt-Label neben der Schaltfläche *„Einstiegspunkt...“* zeigt den vollständigen Pfad mit automatischem Zeilenumbruch und Textselektion per Maus an.
  - Der Wurzelknoten des Verzeichnisbaums selbst stellt ebenfalls den vollständigen Pfad dar, während Unterordner weiterhin übersichtlich als relative Ordnernamen dargestellt werden.

## [0.22.0] - 2026-11-10

### Hinzugefügt & Verbessert
- **Spalten-Konfiguration im Verzeichnisbaum (`Bilder`, `RAW`, `JPG`) ([`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py), [`core/config.py`](core/config.py)):**
  - Neues Spalten-Menü (Symbolbutton in der Header-Leiste sowie Rechtsklick auf die Tabellenkopfzeile) zum individuellen Ein- und Ausschalten der Spalten **Bilder**, **RAW** und **JPG**.
  - Die gewählten Spalteneinstellungen (`tree_show_col_bilder`, `tree_show_col_raw`, `tree_show_col_jpg`) werden dauerhaft in der Konfiguration gespeichert.
- **Vektor-Icons statt Emojis & Laptop-optimiertes Kompakt-Layout ([`gui_qt/styles/icons.py`](gui_qt/styles/icons.py), [`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - Einheitliche, gestochen scharfe QPainter-Vektoricons (`get_sort_icon`, `get_columns_icon`, `get_files_icon`, `get_list_icon`, `get_grid_icon`, `get_check_all_icon`, `get_uncheck_all_icon`, `get_invert_icon`, `get_quick_icon`, `get_clear_icon`, `get_arrow_right_icon`, `get_move_icon`, `get_swap_icon`) für alle Buttons.
  - **Anzeigearten über eine einzige Dropdown-Liste (`combo_view_mode`):** Zusammenfassung von *Liste*, *Vorschau: Klein*, *Vorschau: Mittel* und *Vorschau: Groß* in eine kompakte Auswahlbox statt mehrerer separater Buttons.
  - Kompakte Icon-Schaltflächen für Markierung (*Alle*, *Keine*, *Invertieren*) sowie schmalere Aktionsspalte (`156px`) und niedrigere Mindestbreiten (`260px` je Seite) für optimale Bedienbarkeit auch auf kleineren Laptopbildschirmen.

## [0.21.0] - 2026-11-10

### Hinzugefügt
- **Ein-/Ausschaltbare Dateianzeige und flexible Sortierreihenfolge ([`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py)):**
  - **Dateianzeige in den Ordnern ein-/ausschalten (*„📄 Dateien“*):**
    - Sowohl auf der Quell- als auch auf der Zielseite (NAS) lässt sich der Dateibereich in der oberen Ordnerleiste per Klick auf *„📄 Dateien“* ein- oder ausblenden.
    - Beim Ausblenden erweitert sich der Verzeichnisbaum auf die volle Breite der jeweiligen Seite, und unnötiges Scannen großer Ordner (z. B. beim reinen Navigieren durch NAS-Zielordner) wird übersprungen. Beim Wiedereinschalten werden die Dateien sofort geladen; *„Alle kopieren / verschieben“* scannt bei Bedarf automatisch.
  - **Frei wählbare Sortierreihenfolge für Dateien (Listen- & Vorschauansicht):**
    - Auswahlfeld *„Sortierung“*: Sortieren nach **Name**, **Datum (Änderung)**, **Größe**, **Dateityp** oder **Bewertung (★)**.
    - Umschaltbutton **„↑ Auf.“ / „↓ Ab.“** für aufsteigende oder absteigende Reihenfolge – wirkt synchron auf Tabellen- und Kachel-Vorschau.
    - Klicks auf die Spaltenüberschriften in der Listenansicht aktualisieren Sortierkriterium und -richtung direkt mit.
  - **Sortierreihenfolge im Verzeichnisbaum (`CullingDirectoryTreeWidget`):**
    - Neue Schaltfläche **„↑“ / „↓“** im Verzeichnisbaum-Header (sowohl in *2. Sichten & Sortieren* als auch in *3. Sichern & Archivieren*) zum Umschalten der Ordnersortierung zwischen Aufsteigend (A–Z) und Absteigend (Z–A).

## [0.20.3] - 2026-11-10

### Behoben
- **Verzeichnisbaum-Größenänderung und Wiederherstellung im Tab „3. Sichern & Archivieren“ ([`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - `setChildrenCollapsible(False)` für sowohl den inneren Teiler (`pane_splitter`) als auch den Hauptteiler (`main_splitter`) aktiviert, damit der Verzeichnisbaum beim Ziehen über den Splitter nicht mehr auf `0 px` einklappt.
  - Verbreiterter, gut sichtbarer Splitter-Griff (`6px`) mit Hover-Hervorhebung sowie sinnvolle Mindestbreiten (`140px` für den Verzeichnisbaum, `180px` für die Dateiansicht).
  - Ein-/Ausklappen des Baums (*„📂 Baum“* bzw. Klapp-Symbol) speichert die letzte gültige Breite und stellt diese beim erneuten Öffnen zuverlässig wieder her.

## [0.20.2] - 2026-11-08

### Verbessert
- **Horizontale Anordnung der Verzeichnisbäume jeweils links neben den Bildern ([`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py)):**
  - **Quellseite (Laptop / Bearbeiten):** Der Verzeichnisbaum (`CullingDirectoryTreeWidget`) befindet sich nun auf der linken Seite des Quellbereichs; rechts daneben liegt die Bildansicht (Liste/Kacheln mit Filtern und Markierungs-Tools).
  - **Zielseite (NAS / Archiv):** Ebenso befindet sich der Verzeichnisbaum auf der linken Seite des Sicherungsbereichs mit den Zielbildern auf der rechten Seite.
  - **Horizontaler Teiler:** Beide Seiten nutzen einen stufenlos verschiebbaren horizontalen Splitter inklusive Ein-/Ausblend-Möglichkeit (*„📂 Baum“*).

## [0.20.1] - 2026-11-08

### Verbessert
- **Einheitliche Verzeichnisauswahl im Schritt „3. Sichern & Archivieren“ identisch zu „Sichten & Sortieren“ ([`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py)):**
  - **Hierarchischer Verzeichnisbaum (`CullingDirectoryTreeWidget`):** Sowohl auf der Quellseite (Laptop) als auch auf der Zielseite (NAS/Speicher) ist nun exakt derselbe interaktive Verzeichnisbaum wie im Sichten-Tab integriert.
  - **Live-Zähler pro Ordner:** Zeigt auch beim Übertragen für jedes Verzeichnis direkt die getrennten Bildzähler (`Bilder`, `RAW`, `JPG`) an.
  - **Einstellbarer Einstiegspunkt & Navigation:** Freie Wahl des Basisordners via *„Einstiegspunkt...“*, Ausklappen/Einklappen (`+`/`-`), Aktualisieren (`🔄`) und direkte Ordnerauswahl per Mausklick.
  - **Vertikaler Teiler (Splitter):** Flexibles Verschieben des Teilers zwischen Verzeichnisbaum und Bildansicht sowie 1-Klick-Schaltfläche zum Ein-/Ausblenden des Baums (*„📂 Baum“*) für maximale Bildhöhe.

## [0.20.0] - 2026-11-08

### Hinzugefügt
- **Neuer Workflow-Schritt „3. Sichern & Archivieren“ (Tab 3) für NAS- & Speicher-Transfer ([`gui_qt/views/transfer_tab.py`](gui_qt/views/transfer_tab.py), [`gui_qt/workers/transfer_worker.py`](gui_qt/workers/transfer_worker.py)):**
  - **2-geteilte Benutzeroberfläche (Dual-Pane):**
    - **Linke Seite (PC / Laptop / Quelle):** Ordnerauswahl mit Schnellzugriff (letzter Culling-Ordner, Import-Ziel, Windows-Bilder), Dateiliste mit Vorschaubildern, anpassbare Filter (RAW, JPG, RAW+JPG, Videos, Bearbeitet mit XMP) und Textsuchfeld.
    - **Rechte Seite (NAS / Speicher / Archiv / Album):** Zielordnerauswahl mit Schnellzugriff (NAS-Archiv, Familienalbum, Unterordner erstellen), identische Filter- und Darstellungsoptionen.
    - **Mittlere Aktionsspalte:** Schaltflächen mit Richtungspfeilen für *„▶ Kopieren (Auswahl)“*, *„➔ Verschieben (Auswahl)“*, *„▶▶ Alle kopieren“* und *„➔➔ Alle verschieben“*, Button *„⇄ Seiten tauschen“* sowie Fortschrittsanzeige mit Abbrechen-Funktion.
  - **Flexible Anzeige- und Markierungs-Tools:**
    - Umschaltung zwischen detaillierter **Listenansicht** (Tabelle mit Checkbox, Dateiname, Typ, Größe, Änderungsdatum, Status/Rating) und **Vorschau-Kachelansicht** (Grid mit asynchron nachladenden Thumbnails).
    - Einstellbare Vorschaubild-Größen: *Klein (80px)*, *Mittel (140px)*, *Groß (200px)*.
    - Markierungswerkzeuge: *☑ Alle auswählen*, *☐ Keine*, *🔄 Invertieren* sowie interaktive Checkboxen und Standard-Mehrfachauswahl mit Live-Zähler (*„X von Y markiert (Z MB)“*).
  - **Sichere Übertragungs-Engine (`TransferWorker`):**
    - Kopiert oder verschiebt Mediendateien im Hintergrund ohne Einfrieren der Benutzeroberfläche.
    - Vollständige automatische Synchronisation von Begleitdateien (*`.xmp`*-Sidecars für RAW/Darktable).
    - Sicherheitsvalidierung beim Verschieben (Überprüfung der geschriebenen Dateigröße am Ziel vor dem Löschen der Quelldateien).
  - **Integration in Hauptfenster und Kopfleiste ([`gui_qt/widgets/header_banner.py`](gui_qt/widgets/header_banner.py), [`gui_qt/main_window.py`](gui_qt/main_window.py)):**
    - Neuer Reiter *„💾 3. Sichern & Archivieren“* in der Kopfleiste.
    - Nahtlose Verknüpfung im 3-Stufen-Workflow (1. Importieren ➔ 2. Sichten & Sortieren ➔ 3. Sichern & Archivieren).

## [0.19.3] - 2026-11-08

### Verbessert
- **Optimierung der Benutzeroberfläche vor und während des Foto-Ladevorgangs ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/key_navigation.py`](gui_qt/key_navigation.py)):**
  - **Bildarbeitsfläche (Canvas):** Anstelle eines leeren schwarzen Bereichs wird vor und während des Ladevorgangs ein ansprechender, zentrierter Platzhalter mit passendem Status angezeigt (*„Kein Foto ausgewählt“*, *„Fotos werden eingelesen...“* bzw. *„Vorschau wird vorbereitet...“*).
  - **Seitenleiste vor dem Laden bereinigt:**
    - Die Aktions-Schaltflächen (Vorheriges, Nächstes, 100% Zoom, Sterne 1–5, Pick/Reject, Workflow-Status, externe Editoren) sind im Leerzustand sauber deaktiviert.
    - Vorzeitige Anzeige von *„Ansicht: Auto“* ohne geladene Fotos entfernt.
    - Leere Textzeilen unter dem Dateinamen ausgeblendet.
    - Statistikkarte zeigt vor dem Laden *„Kein Ordner geöffnet“* und während des Einlesens präzise den aktuellen Fortschritt anstelle eines statischen *„Scan läuft: 100%“*.
  - **Button-Beschriftung ohne Textüberlauf:**
    - Kompakte, lesbare Navigationsbeschriftungen (*„◀ Zurück [←/A]“*, *„Weiter ▶ [→/D]“*) verhindern unschönes Abschneiden des Weiter-Buttons in der Seitenleiste.
  - **Konsistente Statusmeldungen:** Der Fortschrittsbalken und die Statusmeldungen behalten durchgängig das Schema *„Lese Fotos ein...“* bei.

## [0.19.2] - 2026-11-08

### Verbessert
- **Pulsierender / blinkender Ladebalken während der Bildvorbereitung ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
  - Nach Abschluss des Verzeichnis-Scans („Lese Fotos ein: 100%“) bleibt der Fortschrittsbalken nun aktiv sichtbar und blinkt/pulsiert sanft (`QPropertyAnimation` auf `QGraphicsOpacityEffect`), während im Hintergrund die Ordnerdaten, Filter, der Filmstreifen initialisiert und das erste Foto gerendert werden.
  - Sobald das erste Foto auf der Arbeitsfläche angezeigt wird, wird das Blinken gestoppt und der Fortschrittsbalken automatisch ausgeblendet.

## [0.19.1] - 2026-11-08

### Verbessert
- **Bereinigung Lade-Rückmeldung beim Foto-Scan ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
  - Separater Schriftzug *„Lade Fotos...“* auf der Bildfläche und in der Seitenleiste entfernt.
  - Der Fortschrittsbalken mit Statusanzeige *„Lese Fotos ein: X von Y (Z%) • Dateiname“* liefert bereits präzises, kontinuierliches Feedback, sodass keine redundante zusätzliche Ladeanzeige mehr eingeblendet wird.

## [0.19.0] - 2026-11-07

### Hinzugefügt
- **Konfigurierbare Tastenbelegung für Bildwechsel / Weiterschalten ([`gui_qt/key_navigation.py`](gui_qt/key_navigation.py), [`core/config.py`](core/config.py)):**
  - Neues modulares Navigationssystem mit frei wählbaren Tasten-Schemata für das Weiterschalten zwischen Fotos in der Einzelansicht und beim Sichten:
    - **Nur Pfeiltasten (← Links / → Rechts):** Reine Pfeiltastennavigation, verhindert versehentliches Schalten über A/D.
    - **Pfeiltasten & A / D (Kombiniert - Standard):** Parallele Unterstützung von Pfeiltasten und Tastaturkürzeln `A` (Vorheriges) und `D` (Nächstes).
    - **Pfeiltasten alle Richtungen (← / → & ↑ / ↓):** Weiterschalten über Links/Rechts oder Oben/Unten.
    - **Nur A / D Tasten (A = Zurück, D = Vor):** Kompakte Einhand-Tastaturnavigation.
    - **Bild auf / Bild ab (Page Up / Page Down):** Schnelles Blättern über die Standard-Dokumentnavigationstasten.
    - **Alle gängigen Navigationstasten:** Unterstützung sämtlicher Navigationsvarianten.
- **Mausrad-Weiterschalten ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/single_view.py`](gui_qt/views/single_view.py)):**
  - Optionale Einstellung `navigation_enable_mouse_wheel`: Erlaubt das komfortable Durchblättern von Fotos mit dem Mausrad (solange nicht vergrößert / 100% Zoom aktiv ist).
- **Zahnrad-Menü Direktumschaltung ([`gui_qt/widgets/header_banner.py`](gui_qt/widgets/header_banner.py)):**
  - Schnelle 1-Klick-Auswahl des gewünschten Navigationsschemas direkt im Dropdown-Menü des oberen Einstellungs-Zahnrads über exklusive Radio-Aktionen.
- **Einstellungsdialog Integration ([`gui_qt/dialogs/settings_dialog.py`](gui_qt/dialogs/settings_dialog.py)):**
  - Gruppe *„Tastatur & Bild-Navigation (Weiterschalten)“* im Tab *„👁️ Einzelansicht“* mit Auswahlliste, dynamischem Hinweistext und Mausrad-Option.
- **Dynamische Button-Beschriftungen & Tooltips:**
  - Die Navigations-Buttons (`btn_prev` und `btn_next`) in Tab 1 und Tab 2 aktualisieren ihre Beschriftung (`◀ Vorheriges [←]`, `Nächstes ▶ [→]`) sowie Tooltips automatisch anhand des gewählten Schemas.
  - Das Viewport-Widget leitet Tastaturereignisse zuverlässig an die übergeordnete Ansicht weiter, auch wenn die Bildfläche Fokus besitzt.

## [0.18.2] - 2026-11-07

### Verbessert
- **Bereinigung redundanter Hinweis-Symbole ([`gui_qt/widgets/header_banner.py`](gui_qt/widgets/header_banner.py), [`gui_qt/views/single_view.py`](gui_qt/views/single_view.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
  - **Zahnrad-Button rechts oben:** Doppeltes Zahnradsymbol entfernt; die Schaltfläche zeigt nun ausschließlich das saubere Vektor-Zahnradicon ohne redundanten Text `"⚙️"`.
  - **Bewertungsanzeige:** Überflüssiges Präfix-Symbol `⭐` vor den eigentlichen Sternen entfernt. Bewertungen werden direkt als Sterne (`★★★`, `0★` bzw. mit Pick/Reject/Workflow-Status) dargestellt.
  - **Belichtungsanzeige:** Unnötiges `⚙️`-Symbol vor den Belichtungswerten (Blende, Verschlusszeit, ISO) entfernt.

## [0.18.1] - 2026-11-07

### Verbessert
- **Pulsierende Lade-Animation bei „Lade Fotos...“ ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
  - Sanftes, langsames Blinken/Atmen (`QPropertyAnimation` mit `InOutSine`-Kurve, 1400ms Zyklus) des Schriftzugs *„Lade Fotos...“* in der Seitenleiste sowie mittig auf der Bildarbeitsfläche während des Ordnereinlesens.
  - Verhindert den Eindruck eines hängenden Programms bei großen Verzeichnissen mit hunderten RAW- und Bilddateien.
  - Sauberes Beenden der Animation und Wiederherstellung voller Deckkraft, sobald der Scan abgeschlossen oder abgebrochen wird.

## [0.18.0] - 2026-11-06

### Hinzugefügt
- **Zentrales Konfigurationsmenü & Zahnrad-Symbol ([`gui_qt/widgets/header_banner.py`](gui_qt/widgets/header_banner.py), [`gui_qt/dialogs/settings_dialog.py`](gui_qt/dialogs/settings_dialog.py)):**
  - **Zahnrad-Button rechts oben:** Neuer Button `[ ⚙️ ]` in der oberen Kopfzeile mit Vektor-Zahnrad-Icon ([`gui_qt/styles/icons.py`](gui_qt/styles/icons.py)) und Dropdown-Konfigurationsmenü.
  - **Schnellzugriffs-Menü:** Direktes Umschalten sichtbarer Einzelansicht-Optionen per 1-Klick-Checkboxen im Menü sowie Direktsprünge zu Einstellungsbereichen.
  - **Umfassender Einstellungsdialog (`SettingsDialog`):** Strukturierte Konfiguration in 5 übersichtlichen Tabs:
    - 👁️ **Einzelansicht:** Konfiguration aller sichtbaren Datei- und Metadaten-Felder mit interaktivem Live-Vorschaubereich.
    - 📥 **Import & Organisation:** RAW/JPG-Kopplung, Sidecars, Duplikatsprüfung, Prüfsummen.
    - 🏠 **NAS & Familienalbum:** Zielpfade und Struktur mit Ordnerauswahl.
    - 🎨 **Externe Editoren:** Darktable & Topaz Pfade, Aussortieren-Aktion.
    - ✍️ **IPTC & Copyright:** Urheberrecht-Einbettung beim Import.
- **Konfigurierbare Einzelansicht ([`gui_qt/views/single_view.py`](gui_qt/views/single_view.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`core/config.py`](core/config.py)):**
  - Granulare Anzeige-Optionen für die Großbildanzeige in Tab 1 und Tab 2:
    - **Name des Bildes:** Dateiname ein- oder ausblenden.
    - **Dateiendung:** Format (.JPG, .ORF, .CR3...) anzeigen oder ausblenden.
    - **Sterne und sonstige Bewertungen:** Sterne (1–5★), Behalten [P], Abgelehnt [X] und Workflow-Status (SOOC, Zu bearbeiten, Bearbeitet).
    - **Speicherort:** Ordnerpfad auf der Festplatte / SD-Karte / NAS.
    - **Kamera & Objektiv:** Kameramodell und verwendetes Objektiv.
    - **Belichtungsdaten:** Blende, Verschlusszeit, ISO, Brennweite.
    - **Aufnahmedatum & Uhrzeit.**
    - **Dateigröße & Dimensionen (Megapixel).**
  - Echtzeit-Aktualisierung: Änderungen im Menü oder Dialog werden sofort ohne Neustart auf das aktuell angezeigte Foto angewendet.

## [0.17.0] - 2026-11-06

### Hinzugefügt
- **Foto-Workflow & Bearbeitungsstatus in Tab 2 („Sichten & Sortieren“):**
  - **Neue Workflow-Steuerungskarte in der linken Seitenleiste ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
    - Direkte Klassifizierung des Bearbeitungsstandes für jedes Foto bzw. RAW+JPG-Paar:
      - 📸 **SOOC ok [Q]:** Qualität passt direkt aus der Kamera (keine RAW-Entwicklung nötig).
      - 🎨 **Zu bearbeiten [B]:** Zur RAW-/KI-Nachbearbeitung in Darktable oder Topaz vorgemerkt.
      - ✔ **Bearbeitung fertig [E]:** Bild wurde bereits entwickelt, optimiert und exportiert.
    - Schnelle Einhandbedienung über Tastaturkürzel <kbd>Q</kbd>, <kbd>B</kbd>, <kbd>E</kbd> mit optischer Hervorhebung der aktiven Schaltflächen.
    - Farblich kodierte Status-Badges im aktiven Bildheader und im Filmstreifen.
  - **Automatische Darktable-Bearbeitungserkennung ([`core/xmp_sync.py`](core/xmp_sync.py)):**
    - Auswertung von `darktable:history_end` in `.xmp`-Sidecars: Fotos mit bestehender Bearbeitungshistorie werden automatisch als *„In Bearbeitung (Darktable)“* erkannt.
  - **Automatische Erkennung von Familienalbum-Exporten ([`gui_qt/models/culling_model.py`](gui_qt/models/culling_model.py)):**
    - Prüft automatisch, ob für ein Bild bereits ein entwickelter Export im NAS-Familienalbum (`0001_Unsere_Fotos/{YYYY}/{MM}/`) oder als lokale Exportdatei (`_edit.jpg`, `_dt.jpg`, `darktable_exported/`) vorliegt.
    - Automatisches Setzen des Status auf *„✔ Album-Export“* mit Tooltip zum genauen NAS-Dateipfad.
  - **XMP-Metadaten-Synchronisierung ([`core/xmp_sync.py`](core/xmp_sync.py)):**
    - Speichert den Workflow-Status standardkonform im Tag `fotodown:WorkflowStatus` im XMP-Sidecar, sodass der Bearbeitungsstand systemunabhängig und dateibasiert erhalten bleibt.
  - **Workflow-Filter im Filter-Tab ([`gui_qt/views/culling_filter.py`](gui_qt/views/culling_filter.py)):**
    - Neuer Filterbereich *„📋 Workflow-Stand“*: Ermöglicht das sofortige Herausfiltern nach *Alle*, *⚪ Ungeprüft*, *📸 Qualität passt (SOOC)*, *🎨 Zu bearbeiten*, *⚙️ In Bearbeitung* oder *✔ Bearbeitet*.
  - **Konfiguration für NAS & Familienalbum ([`core/config.py`](core/config.py), [`gui_qt/widgets/general_settings.py`](gui_qt/widgets/general_settings.py)):**
    - Einstellungen für `family_album_dir` und `nas_archive_dir` inklusive Ordner-Durchsuchen-Dialogen in den allgemeinen Einstellungen.

## [0.16.0] - 2026-11-06

### Hinzugefügt
- **Neuer Tab „Filter“ im linken Navigations-Dock ([`gui_qt/views/culling_filter.py`](gui_qt/views/culling_filter.py), [`gui_qt/views/culling_left_dock.py`](gui_qt/views/culling_left_dock.py)):**
  - **Umschaltbare Tabs im linken Dock:** Das linke Dock vereint nun *„Verzeichnisse“* (Ordnerbaum) und den neuen *„Filter“*-Tab als saubere Reiter, die gemeinsam nach links in die 36px-Leiste eingeklappt werden können.
  - **Schnellzugriff in der 36px-Dockleiste:** Direktes Ausklappen und Aktivieren des Filters per `[ 🔍 ]` oder des Baums per `[ 📁 ]`.
  - **Filterung nach Dateityp (RAW / JPEG):** Einschränkung auf *Alle Formate*, *Nur RAW (inkl. RAW+JPG)*, *Nur JPEG*, *Nur RAW+JPEG Paare*, *Reine RAWs* oder *Reine JPEGs*.
  - **Filterung nach Bewertung & Status (Tags):**
    - Sterne: *Mindestens 1 bis 5 Sterne* oder *Ohne Bewertung (0★)*.
    - Status: *Nur Behalten [P]*, *Nur Abgelehnt [X]* oder *Nicht abgelehnt*.
    - Farblabels: *Rot, Gelb, Grün, Blau, Lila* oder *Ohne Farblabel*.
  - **Filterung nach Kamera (Camera):** Dynamisches Dropdown, das automatisch mit allen im aktuellen Ordner erkannten Kamera-Modellen und deren Bildanzahl gefüllt wird.
  - **Erweiterte EXIF-Filter & Volltextsuche (vorbereitet & aktiv):**
    - Textsuche nach Dateinamen, Kamera- oder Objektiv-Bezeichnung.
    - Dropdown für erkannte Objektive (Lenses).
    - ISO-Bereichsfilter (Niedrig ≤400, Mittel 400-1600, Hoch 1600-6400, Sehr hoch >6400).
  - **Echtzeit-Synchronisierung ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
    - Filmstreifen, Canvas-Bildanzeige und Vor/Zurück-Blättern passen sich sofort an die gefilterte Auswahl an.
    - Statusanzeige zeigt gefilterte Treffer: z. B. *„Filter: 42 von 120 Fotos (78 ausgeblendet)“*.
    - Schaltfläche *„✕ Zurücksetzen“* stellt jederzeit alle Bilder wieder her.

## [0.15.4] - 2026-11-06

### Behoben
- **Volle Unterstützung für Olympus / OM System ORI-Dateien ([`core/thumbnail.py`](core/thumbnail.py), [`gui_qt/models/culling_model.py`](gui_qt/models/culling_model.py), [`core/config.py`](core/config.py)):**
  - **Erkennung im Ordner-Scan & Culling-Modell:** `.ori`-Dateien (die hochauflösenden Einzelaufnahmen aus Olympus High-Res-Shot-Serien) werden nun verlässlich erkannt und als vollwertige RAW-Bilder in die Bildauswahl aufgenommen.
  - **Olympus TIFF-Container Header-Unterstützung:** Der native TIFF-Parser in `core/thumbnail.py` erkennt nun zusätzlich zu den Standard-TIFF-Signaturen auch Olympus-eigene Signaturen (`IIRO`, `IIRS`, `MMOR`).
  - **Embedded-Preview-Extraktion:** Eingebettete Vollauflösungs- und Vorschau-JPEGs werden aus `.ori`-Dateien blitzschnell direkt aus dem Container bzw. per LibRaw-Stream extrahiert.
  - **Parallele Erhaltung bei High-Res-Serien:** Bei Vorhandensein von zusammengesetzten High-Res-RAWs (`.ORF`) und Einzelframe-RAWs (`.ORI`) mit identischem Basisnamen (z. B. `P1010001.ORF` und `P1010001.ORI`) werden beide Dateien sauber nebeneinander als eigenständige Culling-Objekte dargestellt und können individuell bewertet, angezeigt und an Darktable übergeben werden.
  - **Metadaten & RAW-Klassifizierung ([`core/exif_reader.py`](core/exif_reader.py)):** `.ori`-Dateien werden korrekt als `RAW` eingestuft.
  - **Hilfe & Dokumentation ([`gui_qt/dialogs/help_dialog.py`](gui_qt/dialogs/help_dialog.py)):** `.ori` als unterstütztes Olympus-Kamera-RAW-Format gelistet.

### Behoben
- **Kein unbenutzbarer Leerraum beim Einklappen ([`gui_qt/views/culling_left_dock.py`](gui_qt/views/culling_left_dock.py)):**
  - Beim Einklappen des linken Docks auf 36px wird der gesamte gewonnene Platz direkt und millimetergenau an den Bildbetrachter (`Canvas`) übergeben.
  - Die mittlere Seitenleiste behält exakt ihre optimale Breite, wodurch kein toter/grauer Zwischenraum mehr entsteht und der Splitter nicht mehr manuell nachgezogen werden muss.

### Verbessert
- **Fokussierter Workflow & Bereinigung ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/culling_left_dock.py`](gui_qt/views/culling_left_dock.py)):**
  - **Quellordner-Auswahl entfernt:** Die redundante Quellordner-Auswahl wurde entfernt; die Ordnerauswahl erfolgt nun zentral und einheitlich über den Verzeichnisbaum.
  - **Aufgeräumte Bild-Kopfzeile:** Die Schaltfläche zum Ein-/Ausklappen in der Bildansicht wurde entfernt, um dem Foto maximale Höhe und Ruhe einzuräumen. Das Einklappen erfolgt direkt am Verzeichnisbaum (`[ ◀ ]`), an der 36px-Dockleiste (`[ ▶ ]` / `[ 📁 ]`) oder per Shortcut <kbd>V</kbd>.

## [0.15.2] - 2026-11-06

### Verbessert
- **Linkes Navigations-Dock mit Tabs & Einklappen nach Links ([`gui_qt/views/culling_left_dock.py`](gui_qt/views/culling_left_dock.py), [`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
  - **Zusammenklappen nach Links:** Der Verzeichnisbaum wird nicht mehr komplett ausgeblendet, sondern faltet sich nach links zu einer schmalen 36px-Dockleiste zusammen.
  - **Schnellzugriff in der eingeklappten Leiste:** Die 36px-Leiste bietet direkte Schaltflächen zum Ausklappen (`▶`), für den Verzeichnisbaum (`📁`) und das Quellverzeichnis (`📂`).
  - **Gemeinsame linke Ordner-Navigation:** Sowohl *„Verzeichnisse“* (Baumstruktur mit Zählern) als auch *„Quellordner“* (Direktwahl mit Scan-Fortschritt) sind als Umschalt-Tabs im linken Dock vereint und klappen gemeinsam nach links zusammen.
  - **Aufgeräumte Bewertungs-Seitenleiste:** Die mittlere Seitenleiste bleibt exklusiv auf den Culling- und Bewertungs-Workflow (Foto-Details, Bewertung, Darktable/Topaz, Statistik, Shortcuts) fokussiert.

## [0.15.1] - 2026-11-06

### Behoben
- **Plattformunabhängige Vektor-Icons für Verzeichnisbaum- und Aktions-Buttons ([`gui_qt/styles/icons.py`](gui_qt/styles/icons.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py)):**
  - Ersetzung nativer Unicode-Emojis durch saubere, hochauflösende Vektor-Icons (`QPainter`):
    - *Aktualisieren*: Runder Reload-Pfeil (`⟳`)
    - *Unterordner ausklappen*: Crisp Plus (`+`)
    - *Alle Ordner einklappen*: Crisp Minus (`−`)
    - *Verzeichnisbaum-Leiste einklappen*: Einklapp-Pfeil (`◀`)
    - *Ordner in der Baumansicht*: Fluent-Folder-Icons für alle Zeilen und Ordnerwahl-Buttons
  - Beseitigt fehlende Glyphen, gelbe Rechtecke und Emoji-Fallback-Artefakte auf Windows und Linux vollständig.

### Verbessert
- **Einklappbare Bereiche für Verzeichnisse und Quellordner ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py), [`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py)):**
  - **Einklappbares Quellverzeichnis:** Die Sektion *„Ordner & Quellverzeichnis“* in der Seitenleiste wurde in eine interaktive `CollapsibleBox` umgewandelt und kann per Klick auf den Header oder `[ Einklappen ▲ ]` / `[ Ausklappen ▼ ]` platzsparend zusammengefaltet werden.
  - **Verzeichnisbaum einklappen:** Der gesamte Verzeichnisbaum kann nun direkt über den Header-Button `[ ◀ ]` im Verzeichnisbaum selbst oder über die obere Symbolleiste bzw. Shortcut <kbd>V</kbd> vollständig ein- und ausgeklappt werden.

## [0.15.0] - 2026-11-06

### Hinzugefügt
- **Interaktiver Verzeichnisbaum mit Bild-, RAW- und JPEG-Zählern ([`gui_qt/views/culling_tree.py`](gui_qt/views/culling_tree.py)):**
  - **Hierarchischer Verzeichnisbaum:** Ermöglicht die flexible Navigation durch Ordner und Unterverzeichnisse direkt im Tab *„Sichten & Sortieren“*.
  - **Präzise Bildzählung je Ordner:** Zeigt für jedes Verzeichnis übersichtlich getrennte Spalten für:
    - `Bilder`: Gesamtzahl aller erkannten Bilddateien
    - `RAW`: Anzahl der RAW-Sensordaten (z. B. CR2/CR3, NEF, ARW, DNG, RAF, RW2 etc.) in auffälligem Magenta/Pink
    - `JPEG`: Anzahl der JPEG-Dateien in Sky-Blue
  - **Frei wählbarer Einstiegspunkt (Root-Verzeichnis):**
    - Der Einstiegspunkt kann über die Schaltfläche *„Einstiegspunkt...“* oder das Kontextmenü jederzeit beliebig gewechselt werden (z. B. spezifische Jahres- oder Projektordner).
    - Die Auswahl bleibt sitzungsübergreifend in der Konfiguration (`culling_root_folder`) gespeichert.
  - **High-Performance Lazy Loading:** Unterordner werden bedarfsgerecht und ohne Ladezeiten expandiert – selbst bei riesigen Archiven oder Netzlaufwerken bleibt FotoDown sofort reaktionsfähig.
  - **Kontextmenü & Schnellzugriff:**
    - Per Rechtsklick: Ordner als neuen Einstiegspunkt setzen, im System-Dateimanager öffnen oder Zähler aktualisieren.
    - Schaltflächen zum Aktualisieren (`🔄`) sowie Ein- und Ausklappen (`➕` / `➖`).
  - **Nahtlose 3-Spalten-Workstation für Ultrawide-Monitore:**
    - Pane 1: Verzeichnisbaum (Breite anpassbar, ein-/ausblendbar mit <kbd>V</kbd>)
    - Pane 2: Steuerung, Bewertungen, Darktable/Topaz Export und Statistiken
    - Pane 3: Bildbetrachter mit maximaler vertikaler Monitorhöhe und einklappbarem Filmstreifen (<kbd>T</kbd>)

## [0.14.2] - 2026-11-05

### Verbessert
- **Ultrawide-optimiertes Layout für maximale Bildhöhe im Sichten-Tab ([`gui_qt/views/culling_tab.py`](gui_qt/views/culling_tab.py)):**
  - **Neues 2-Spalten-Layout mit horizontalem Splitter:**
    - Alle Bedienelemente (Ordnerwahl, Fortschrittsbalken, Navigation, Sternebewertung, Behalten/Ablehnen, externe Editoren Darktable & Topaz Photo sowie Statistiken) wurden in eine übersichtliche, vertikale linke Seitenleiste verlegt.
  - **Maximale Bildhöhe für das Hauptfoto:**
    - Über und unter dem Bild befinden sich keine sperrigen horizontalen Leisten mehr, sodass die volle Bildschirmhöhe auf 21:9 / 32:9 Monitoren dem Foto zur Verfügung steht.
  - **Einklappbarer Filmstreifen:**
    - Der untere Filmstreifen kann per Knopfdruck oder Shortcut <kbd>T</kbd> vollständig ein- und ausgeblendet werden, um dem angezeigten Foto 100% der vertikalen Monitorhöhe einzuräumen.
  - **Tastatur-Schnellzugriff:** Integrierte Übersicht der Shortcuts direkt in der linken Seitenleiste.

## [0.14.1] - 2026-11-05

### Behoben
- **Asynchroner Ladefortschritt beim Öffnen von Ordnern im Sichten-Tab (`gui_qt/views/culling_tab.py`, `gui_qt/workers/culling_worker.py`, `gui_qt/models/culling_model.py`):**
  - **Kein Einfrieren der Benutzeroberfläche:** Das Einlesen von Bilddateien, EXIF-Metadaten und XMP-Sidecars erfolgt nun in einem dedizierten Hintergrund-Thread (`CullingScanWorker`).
  - **Live-Fortschrittsbalken:** Während des Einlesens wird ein Fortschrittsbalken mit Prozentangabe, aktuellem Dateinamen und Zähler (`Lese Fotos ein: X von Y (Z%)...`) angezeigt.
  - **Abbruchmöglichkeit:** Über die Schaltfläche *„✕ Abbrechen“* kann das Einlesen sehr großer Ordner jederzeit ohne UI-Hänger gestoppt werden.
  - Schaltflächen für Ordnerauswahl und Neuladen werden während des Scan-Vorgangs geschützt deaktiviert.

## [0.14.0] - 2026-11-05

### Hinzugefügt
- **2. Hauptfunktion: Tab „Sichten & Sortieren“ (Culling, Bewertung & Editor-Export):**
  - **Zwei-Phasen-Workflow:** Hauptumschaltung im Header zwischen *„📥 1. Importieren“* und *„👁️ 2. Sichten & Sortieren“*.
  - **Direkter Absprung nach Import:** Nach erfolgreichem Kopiervorgang bietet FotoDown die Schaltfläche *„👁️ Jetzt sichten & bewerten ➔“*, die den Zielordner direkt im 2. Tab öffnet.
  - **High-Performance Culling-Workspace ([`CullingTabView`](gui_qt/views/culling_tab.py)):**
    - Schneller Bildbetrachter mit stufenloser Anpassung und 100%-Schärfelupe (<kbd>F</kbd> / Doppelklick).
    - Horizontaler Filmstreifen mit synchronisierter Kartenvorschau, Bewertungssternen und Statusanzeige.
    - Schnelle Tastaturnavigation (<kbd>◀</kbd> / <kbd>▶</kbd>, <kbd>A</kbd> / <kbd>D</kbd>).
  - **Logische RAW + JPEG Koppelung:**
    - RAW und JPEG werden als eine konsolidierte Einheit geführt.
    - Mit Taste <kbd>J</kbd> / <kbd>R</kbd> kann unterbrechungsfrei zwischen der Kamera-JPEG-Farbwiedergabe und der RAW-Sensor-Vorschau umgeschaltet werden.
  - **Standard-XMP-Synchronisation ([`core/xmp_sync.py`](core/xmp_sync.py)):**
    - Bewertungen (1–5 Sterne mit Tasten <kbd>1</kbd>–<kbd>5</kbd>, <kbd>0</kbd> zum Zurücksetzen) sowie Pick (<kbd>P</kbd>) und Reject (<kbd>X</kbd>) werden sofort und synchron in standardkonforme `.xmp`-Sidecar-Dateien geschrieben.
    - Voll kompatibel mit Darktable, Lightroom und DigiKam.
  - **Direkte Übergabe an externe Programme ([`core/external_tools.py`](core/external_tools.py)):**
    - 🎨 **Darktable-Übergabe (<kbd>Strg+D</kbd>):** Übergibt selektierte oder 3★+ bewertete **ausschließlich als RAW-Dateien** an Darktable.
    - ✨ **Topaz Photo Übergabe (<kbd>Strg+T</kbd>):** Übergibt selektierte oder 3★+ bewertete **ausschließlich als JPEG-Dateien** an Topaz Photo zur KI-Optimierung.
    - Automatische Programmerkennung unter Windows (`C:\Program Files\...`) und Linux.
  - **Konfigurierbares Reject-Handling:**
    - In den Einstellungen wählbar: *In Unterordner verschieben (`_Abgelehnt/`)*, *In den Papierkorb / Löschen* oder *Nur in Metadaten als abgelehnt markieren*.
    - Button *„🗑️ Aussortierte verarbeiten“* mit Sicherheitsabfrage.

## [0.13.0] - 2026-11-03

### Hinzugefügt
- **Umfassende Vorschau- und Thumbnail-Unterstützung für RAW-Formate (`core/thumbnail.py`, `requirements.txt`):**
  - **Unterstützung aller gängigen Kamera-RAW-Formate:** Canon (`.cr2`, `.cr3`, `.crw`), Nikon (`.nef`, `.nrw`), Sony (`.arw`, `.srf`, `.sr2`), Fujifilm (`.raf`), Olympus/OM System (`.orf`, `.ori`), Panasonic/Lumix (`.rw2`, `.raw`), Pentax (`.pef`), Adobe DNG (`.dng`), Samsung (`.srw`), Hasselblad (`.3fr`, `.fff`), Phase One (`.iiq`), Kodak (`.kdc`, `.dcr`), Minolta (`.mrw`), Epson (`.erf`) und Sigma (`.x3f`).
  - **Multi-Level Extraktions-Pipeline:**
    1. **Begleit-JPEG-Priorität:** Automatische Verwendung vorhandener RAW+JPG Begleitdateien für sofortige Latenzfreiheit.
    2. **Direkte Container-Parser:** Blitzschnelle Extraktion eingebetteter JPEG-Vorschauen aus Fujifilm RAF-Headern, Canon CR3 (ISOBMFF `PRVW`/`thmb` Boxen) sowie TIFF-basierten Formaten (CR2, NEF, ARW, DNG, ORF, PEF) über SubIFD-, ExifIFD- und StripOffsets-Tags.
    3. **LibRaw / rawpy Integration:** Volle Unterstützung von `rawpy` zur direkten Extraktion von embedded Previews oder schnellem Sensor-Demosaicing (`half_size`), falls kein JPEG eingebettet ist.
    4. **Robuster Pure-Python-Stream-Scan:** Fehlertoleranter SOI-Marker-Scan (`\xff\xd8\xff`) mit dynamischer Pillow-Auflösungsanalyse als Ausfallsicherung.
  - **Durchgängige Anzeige im gesamten Programm:**
    - Miniatur-Kacheln in der Galerieansicht ([`MediaGalleryView`](file:///192.168.1.20/Daten\Developement\FotoDown\gui_qt\views\gallery_view.py)).
    - Hochauflösende Einzelbild-Betrachtung ([`MediaSingleView`](file:///192.168.1.20/Daten\Developement\FotoDown\gui_qt\views\single_view.py)).
    - Vollbild-Vorschau ([`QuickPreviewDialog`](file:///192.168.1.20/Daten\Developement\FotoDown\gui_qt\dialogs\quick_preview_dialog.py)).
    - EXIF-Inspektor-Vorschau und Histogramm-Berechnung ([`ExifInspectorWidget`](file:///192.168.1.20/Daten\Developement\FotoDown\gui_qt\widgets\exif_inspector.py)).
  - **Abhängigkeiten aktualisiert:** `rawpy>=0.20.0` und `numpy>=1.26.0` in `requirements.txt` ergänzt.

## [0.12.2] - 2026-11-03

### Behoben
- **Vorschau beim Auswerfen leeren (`gui_qt/widgets/header_banner.py`, `gui_qt/main_window.py`):**
  - Beim Klick auf „⏏ Auswerfen“ oder beim automatischen Entfernen eines Laufwerks werden alle geladenen Bilder und Vorschaudaten vollständig aus dem Arbeitsbereich entfernt:
    - Tabellenmodell, Galerieansicht und Einzelbildansicht werden geleert.
    - Die Zielordner-Vorschau (Ziel-Baum) wird zurückgesetzt.
    - Miniaturbild-Cache wird bereinigt und freigegeben.
    - EXIF-Inspektor wird geschlossen/zurückgesetzt.
    - Status- und Statistikleiste sowie Quellpfad werden auf den Ausgangszustand („Bereit“) zurückgesetzt.
    - Der Arbeitsbereich wechselt zurück auf die Willkommens- und Leeransicht („Noch keine Fotos eingelesen“).

## [0.12.1] - 2026-11-03

### Hinzugefügt
- **Umfassende Installationsanleitung & 1-Klick-Installer (`INSTALL.md`, `install_windows.bat`, `install_linux.sh`):**
  - **Detaillierte Installationsanleitung ([`INSTALL.md`](INSTALL.md)):** Strukturierte Anleitungen für Windows 10/11 und alle Linux-Systeme.
  - **Spezifischer Support für alle Arch Linux Varianten:** Arch Linux, Manjaro, EndeavourOS, Garuda Linux, ArcoLinux, CachyOS etc. inklusive Pacman-Direktinstallation (`python-pyside6`, `python-pillow`), PEP-668-konformer venv-Einrichtung, Wayland/X11-Support (`qt6-wayland`) und Speicherkarten-Berechtigungen (`udisks2`).
  - **1-Klick-Assistent für Linux (`install_linux.sh`):** Automatische Erkennung der Distribution, Einrichtung von `.venv`, Installation der Abhängigkeiten und Erstellung eines `.desktop`-Starters mit Icon für das Anwendungsmenü (KDE Plasma, GNOME, etc.).
  - **1-Klick-Assistent für Windows (`install_windows.bat`):** Automatische `.venv`-Erstellung, Paketinstallation und Anlegen einer Desktop-Verknüpfung mit Kamera-Icon.
  - **Starter-Optimierung (`FotoDown.bat`, `fotodown.sh`):** Erkennt und verwendet automatisch `.venv`, sofern vorhanden.

## [0.12.0] - 2026-11-03

### Hinzugefügt
- **Bereichsauswahl mit STRG / Shift (`gui_qt/views/gallery_view.py`, `gui_qt/views/table_view.py`, `gui_qt/main_window.py`):**
  - **Bereichsauswahl (Range Selection) in Galerie- und Tabellenansicht:** Durch Klicken auf ein erstes Bild und anschließendes Klicken auf ein zweites Bild bei gedrückter <kbd>STRG</kbd>- (oder <kbd>Umschalt</kbd>-)Taste werden automatisch alle dazwischen liegenden Fotos für den Import ausgewählt (`selected = True`).
  - Visuelle Aktualisierung aller Kärtchen (Checkboxen & Umrandung) und synchrone Neuberechnung der Statistik-Leiste (Anzahl und Gesamtgröße).
  - Synchronisation mit Qts `QItemSelectionModel`, sodass auch die Fokus- und Tastaturmarkierung für den gesamten Bereich gesetzt wird.
  - Shortcut <kbd>S</kbd> in der Tabellenansicht zum Umschalten aller markierten Zeilen ergänzt.

## [0.11.1] - 2026-11-03

### Behoben
- **Absturz beim Umschalten auf die Galerie-Ansicht behoben (`gui_qt/workers/thumb_worker.py`, `gui_qt/main_window.py`, `gui_qt/views/delegates.py`):**
  - **Thread-sichere Signal-Architektur:** Beseitigung eines kritischen Race-Conditions-/Dangling-Pointer-Absturzes in Qt/PySide6. Bisher wurde in `ThumbnailTask` (einem `QRunnable` mit `autoDelete=True`) ein ephemeres `ThumbnailSignals`-Objekt ohne festen Qt-Parent erstellt, das nach Beendigung des Worker-Threads in C++ zerstört wurde, während die Signal-Events noch in der Qt-Ereignisschleife des Hauptthreads verarbeitet wurden.
  - `MainWindow` verwaltet nun eine langlebige, threadsichere Instanz `thumb_signals`, die direkt und ohne fehleranfällige Lambda-Closures mit dem Galerie-Delegate kommuniziert.
  - **Sichere QImage-Konvertierung:** Thumbnails werden nun über einen In-Memory-PNG-Bytestrom via `QImage.loadFromData()` instanziiert, wodurch Puffer-Lebenszeitprobleme und Zugriffsverletzungen (Access Violation) bei asynchronen Threadpool-Ladevorgängen vollständig ausgeschlossen werden.
  - **Robuste Delegaten-Absicherung:** `GalleryDelegate.paint()` validiert `index.isValid()` und stellt sicher, dass nur skalierte Pixmaps mit positiven Dimensionen gezeichnet werden.

## [0.11.0] - 2026-11-03

### Hinzugefügt
- **Integrierte Einzelansicht (`gui_qt/views/single_view.py`, `gui_qt/widgets/filter_bar.py`, `gui_qt/main_window.py`):**
  - Neuer Ansichtsmodus *„🔍 Einzelansicht“* im Hauptarbeitsbereich.
  - Ermöglicht das Betrachten von Fotos in voller Pracht direkt im Hauptfenster mit bequemer Tastaturnavigation (`◀` / `▶` bzw. `A` / `D`), Bildzähler und Titelleiste.
  - Umschaltung per Klick oder Tastenkombination (`F` / Doppelklick) zwischen *„Einpassen“* (skaliert an Anzeigefläche) und *„100% Originalgröße“* (1:1 Pixeldarstellung mit Scrollbereich zur Schärfe- und Fokusbeurteilung).
  - Direkte Auswahl-Checkbox (`Für Import ausgewählt [S]`) sowie Schnell-Absprung in den Vollbild-Vorschaudialog (`Leertaste`).
  - Detaillierte Metadaten-Leiste am unteren Rand (Kameramodell, Objektiv, Belichtungswerte, Megapixel, Dateigröße, Datum).

### Behoben
- **Kristallklare Bilddarstellung & Schärfe-Optimierung (`core/thumbnail.py`, `gui_qt/workers/thumb_worker.py`, `gui_qt/views/delegates.py`, `gui_qt/dialogs/quick_preview_dialog.py`):**
  - **Erhöhte Thumbnail-Auflösung:** Vorschaubilder in der Galerie werden nun nativ in 480x480 Pixeln mit `Image.Resampling.LANCZOS` generiert (zuvor 160x160), wodurch Fotos auch bei hoher Zoomstufe und auf Windows-HiDPI-Displays gestochen scharf dargestellt werden.
  - **Glattes Rendering aktiviert:** `QPainter.RenderHint.SmoothPixmapTransform` in `GalleryDelegate` hinzugefügt, um Unschärfen und Moiré-Artefakte beim Zeichnen von Miniaturbildern zu verhindern.
  - **Verbesserte RAW-Vorschauextraktion:**
    - Behebung eines Problems, bei dem für RAW-Dateien fälschlicherweise das winzige 160x120-IFD0-Thumbnail verwendet wurde.
    - `extract_raw_embedded_jpeg` prüft nun vorrangig vorhandene Begleit-JPGs und durchsucht den RAW-Datenstrom (bis 24 MB) nach den hochauflösenden eingebetteten JPEG-Vorschaubildern der Kamera.
    - Sortierung aller gefundenen Bildkandidaten nach maximaler Auflösung (`width * height`), sodass stets die schärfste Vorschau gewählt wird.
  - **Zentrale Vorschau-Ladefunktion (`load_preview_image`):** Lädt Vorschauen für Einzelansicht und Quick Look in bis zu 2560px Auflösung mit automatischer EXIF-Ausrichtung.

## [0.10.5] - 2026-11-03

### Behoben
- **Profil-Persistenz & Muster-Synchronisation (`core/config.py`, `gui_qt/main_window.py`, `gui_qt/widgets/pattern_editor.py`, `gui_qt/widgets/path_selector.py`, `gui_qt/widgets/general_settings.py`):**
  - **Namens- und Ordnerstruktur-Muster werden zuverlässig im Profil gespeichert:**
    - Beim Wechseln oder Speichern von Profilen wurden zuvor Signale während des Ladens (`load_config`) ausgelöst, die noch unvollständige Formulareingaben zurück in die Konfiguration spiegelten und Muster mit leeren Strings überschreiben konnten.
    - `load_config` blockiert nun in allen Einstellungs-Widgets (`PatternEditorWidget`, `PathSelectorWidget`, `GeneralSettingsWidget`) vorübergehend die Signale, und `MainWindow` verhindert mit einem Lade-Guard (`_is_loading_config`) vorzeitiges oder zirkuläres Zurückschreiben in die Konfiguration während Profilwechseln.
    - Muster-Felder fallen bei leeren Eingaben automatisch auf gültige Standardmuster zurück (`{YYYY}/{YYYY}-{MM}-{DD}` bzw. `{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}`), sodass niemals ungültige oder leere Muster in Profilen gespeichert werden.
    - **Automatische Profil-Migration:** Bestehende Konfigurationen aus älteren Versionen werden beim Laden automatisch mit allen Profil-Schlüsseln (inklusive IPTC, Dual-Backup und Muster) abgeglichen und nachgepflegt.
    - Änderungen an Mustern oder allgemeinen Einstellungen im UI werden sofort im aktuell aktiven Profil hinterlegt und gesichert.

## [0.10.4] - 2026-11-03

### Behoben
- **Sidebar-Layout & Proportionen (`gui_qt/main_window.py`, `gui_qt/widgets/path_selector.py`, `gui_qt/widgets/pattern_editor.py`, `gui_qt/widgets/collapsible_box.py`):**
  - **Architektur der Seitenleiste optimiert:** Aufteilung in einen feststehenden Kopfbereich (Profil-Auswahl), einen flexiblen scrollbaren Mittelteil für die einklappbaren Konfigurationsblöcke (`QScrollArea` mit vertikalem Scrollbalken bei Bedarf) und eine fest am unteren Rand verankerte Aktionsleiste (`[Scannen]`, `[Importieren]`, Speicherwarnungen und Fortschrittsbalken). Dadurch sind die Hauptaktionen stets direkt erreichbar und werden nie verdeckt oder nach unten weggescrollt.
  - **Größen- und Abschneideprobleme behoben:**
    - `PatternEditorWidget`: Platzhalter-Chips wurden von einer 10-Elemente-Horizontalzeile (die über 640px Mindestbreite erzwang) in ein kompaktes 2-Zeilen-Raster (2x5) umorganisiert.
    - `PathSelectorWidget`: Text der 2. Backup-Checkbox gekürzt auf `🛡️ Gleichzeitig 2. Backup erstellen (NAS/Festplatte)` mit erklärendem Tooltip.
    - `CollapsibleBox`: Feste Layout-Größenbeschränkung (`SetMinimumSize`) verhindert, dass eingeklappte oder ausgeklappte Boxen auf wenige Pixel zusammengestaucht werden.
  - Die Mindestbreite und Initialaufteilung des Hauptsplitters (`420px / 860px`) sorgt dafür, dass alle Schaltflächen (`Durchsuchen`, `Einklappen`, `Ausklappen`, Profil-Buttons) und Labels vollständig ohne Abschneiden lesbar sind.

## [0.10.3] - 2026-11-03

### Behoben
- **Galerie-Ansicht Rendering (`gui_qt/views/delegates.py`):**
  - Behebung eines `AttributeError` in `GalleryDelegate.paint()`, bei dem `option.State_MouseOver` fälschlicherweise auf `QStyleOptionViewItem` statt auf `QStyle.StateFlag.State_MouseOver` referenziert wurde.
  - Dieser Laufzeitfehler führte dazu, dass Qt den Zeichenvorgang für jedes Galeriekärtchen abbrach und die Galerieansicht beim Umschalten vollständig leer blieb.
  - Unit-Test zur Absicherung des Rendering-Vorgangs der `MediaGalleryView` hinzugefügt.

## [0.10.2] - 2026-11-03

### Behoben
- **Layout-Aufteilung im rechten Arbeitsbereich (`gui_qt/main_window.py`, `gui_qt/widgets/filter_bar.py`):**
  - Korrektur der vertikalen Größenverteilung im Medien-Arbeitsbereich: Die Filterleiste war unbeabsichtigt vertikal auf ~380px expandiert und hatte den gesamten Ansichtsbereich mit Tabelle/Galerie/Baum bzw. den Leeren Zustand nach unten gedrückt.
  - `FilterBarWidget` erhält jetzt eine feste vertikale Größenpolitik (`QSizePolicy.Fixed`), und `workspace_splitter` erhält den vollen vertikalen Dehnungsfaktor (`stretch=1`).
  - Die Filterleiste sitzt nun wieder schlank und bündig oben (Höhe ~36px), während die Inhaltsansichten den gesamten verbleibenden vertikalen Raum einnehmen.

## [0.10.1] - 2026-11-03

### Behoben
- **Profil-Aktionsbuttons in der Profilleiste (`gui_qt/widgets/profile_bar.py`, `gui_qt/styles/dark_fluent.qss`):**
  - Behebung eines Darstellungsfehlers, durch den das Standard-Button-Padding (`padding: 6px 14px`) den Inhalt von kompakten 28x28-Buttons komplett abgeschnitten hatte und alle drei Buttons als leere graue Quadrate erschienen.
  - Spezifische Objekt-IDs (`profileBtnSave`, `profileBtnNew`, `profileBtnDelete`) mit `padding: 0px` und zentrierter Glyph-Darstellung (`Segoe UI Emoji` / `Segoe UI Symbol`).
  - Semantische Farbkodierung zur klaren visuellen Unterscheidung:
    - *Speichern* (`💾`): Blauer Akzentrahmen (`#0369a1`) und Icon-Farbe (`#38bdf8`) mit blauem Hover-Effekt.
    - *Neu anlegen* (`➕`): Grüner Akzentrahmen (`#047857`) und Icon-Farbe (`#34d399`) mit smaragdgrünem Hover-Effekt.
    - *Löschen* (`🗑️`): Roter Akzentrahmen (`#991b1b`) und Icon-Farbe (`#f87171`) mit rotem Danger-Hover-Effekt.
  - Eindeutige, informative Tooltips für jede Aktion.

## [0.10.0] - 2026-11-03

### Hinzugefügt
- **Interaktive Zielstruktur-Baumvorschau (`gui_qt/views/tree_view.py`):**
  - Neuer Ansichtsmodus *„📁 Ordnerstruktur“* in der Ansichts-Umschaltung der Filterleiste.
  - Hierarchische Baumdarstellung (`QTreeView`) aller geplanten Zielverzeichnisse und Dateien vor dem Kopiervorgang.
  - Zeigt exakte Ordnerhierarchien, Dateigrößen-Badges, RAW+JPG-Paar-Zuordnung und Status pro Datei an.
  - Doppelklick öffnet direkt die Großbild-Vorschau; Auswahl synchronisiert mit dem EXIF-Inspektor.
  - Komfort-Schaltflächen für *„➕ Alle ausklappen“* und *„➖ Alle einklappen“*.
- **IPTC- & Copyright-Metadaten-Injektion beim Import (`core/metadata_writer.py`, `core/config.py`, `core/importer.py`):**
  - Automatische Injektion von Urheberdaten (Fotografenname, Copyright-Hinweis mit `{year}` / `{creator}` Platzhaltern und Schlagwörtern / Keywords) während des Kopiervorgangs.
  - Erstellung und Anreicherung von Adobe-kompatiblen standardisierten XMP/Dublin-Core-Sidecars (`.xmp`) für Bilder und RAW-Dateien.
  - Konfigurierbar in den Allgemeinen Einstellungen sowie in Import-Profilen sicherbar.
- **Integrierter EXIF-Detail-Inspector als ausklappbares Seiten-Panel (`gui_qt/widgets/exif_inspector.py`):**
  - Schnelles Ein- und Ausblenden über die Filterleiste (`ℹ️ EXIF`).
  - Umfassende Anzeige aller technischen Aufnahmedaten (Kamera, Objektiv, Belichtungs-Chip `ƒ/2.8 | 1/500s | ISO 200 | 50mm`, Auflösung in Megapixeln, Dateigröße).
  - Integriertes, antialiastes RGB- und Luminanz-Histogramm (`HistogramWidget`).
  - GPS-Koordinaten-Anzeige mit Direkt-Button *„In OpenStreetMap öffnen ↗“*.
- **Automatische Foto-Rotation nach EXIF-Orientierung:**
  - Konsequente Anwendung von `ImageOps.exif_transpose` in allen Vorschaukomponenten (Gallery, Quick Preview, EXIF Inspector), sodass Hochformat- und gedrehte Fotos stets aufrecht dargestellt werden.
- **Vorbereitung für v1.0.0:**
  - Alle Kernfunktionen vollständig implementiert und mit 44 Unit-Tests abgesichert.

## [0.9.0] - 2026-11-03

### Hinzugefügt
- **Import-Profile & Voreinstellungen (Presets) (`core/config.py`, `gui_qt/widgets/profile_bar.py`):**
  - Schnelles Umschalten zwischen vorkonfigurierten Profilen: *„Standard“*, *„Urlaub & Reise“*, *„Studio & Shooting“* und *„Drohne & Actioncam“*.
  - Jedes Profil sichert Zielordner, Video-Ablage, 2. Backup, Dateinamen-Muster, Ordnerstruktur, RAW+JPG-Organisation und Sicherheitsoptionen.
  - Profile können direkt über die Profil-Leiste gespeichert (`💾`), neu angelegt (`➕`) oder gelöscht (`🗑️`) werden.
- **Eigene einklappbare Sektion für Allgemeine Einstellungen (`gui_qt/widgets/general_settings.py`):**
  - Trennung der Konfiguration in logische Blöcke:
    - *1. Quell- und Zielordner* (Pfade & Speicherplatzbalken)
    - *2. Namens- und Ordnerstruktur-Muster* (Dateinamen, Ordner und Tags)
    - *3. Allgemeine Einstellungen & Optionen* (JPG/RAW-Organisation, RAW+JPG Kopplung, XMP-Sidecars, Hotplug-Erkennung, Duplikatsprüfung, Bit-Integritätsprüfung).
- **Interaktive, intuitive Ein-/Ausklapp-Balken (`gui_qt/widgets/collapsible_box.py`):**
  - Der gesamte Header-Balken ist jetzt klickbar und signalisiert die Interaktivität mit Hand-Cursor (`PointingHandCursor`) und deutlicher Hover-Hervorhebung.
  - Rechter Hand zeigt ein deutlicher Aktions-Button (`[ Einklappen ▲ ]` bzw. `[ Ausklappen ▼ ]`) unmissverständlich an, wo geklickt werden kann.
  - Visuelle Chevron-Icons (`▼` / `▶`) auf der linken Seite.

## [0.8.0] - 2026-11-03

### Hinzugefügt
- **Automatische Speicherkartenerkennung bei Einstecken (Hotplug / Auto-Detect):**
  - **Hintergrund-Laufwerksüberwachung (`DriveMonitor` & `DriveWatcherThread`):** Asynchrone Erkennung neu verbundener oder entfernter Wechsellaufwerke und SD-Karten in Echtzeit.
  - **Hotplug-Benachrichtigungsbanner (`CardNotificationBanner`):** Sobald eine SD-Karte (insb. mit `DCIM`-Kamera-Ordner) eingesteckt wird, erscheint am oberen Bildschirmrand ein dezentes, elegantes Banner mit Laufwerksbuchstaben, Label, freiem Speicherplatz und einem **„🔍 Jetzt Fotos scannen“**-Button.
  - **1-Klick-Scan:** Ein Klick auf das Banner übernimmt direkt den DCIM-Quellpfad und startet den Scanvorgang sofort.
  - **Automatisches Aushängen / Entfernen:** Beim Abziehen der Karte wird das Banner automatisch geschlossen und die Laufwerksauswahl aktualisiert.
  - **Konfigurierbar:** Option in den Einstellungen (`auto_detect_drives`) zum Aktivieren/Deaktivieren der automatischen Erkennung.

## [0.7.0] - 2026-11-03

### Hinzugefügt
- **RAW + JPG Kopplung als logische Einheit (`core/importer.py`, `core/config.py`):**
  - Beim Scannen werden RAW- und JPG-Dateien desselben Motivs (gleicher Stammname im selben Quellordner) automatisch zu einem einzelnen Eintrag (`is_pair=True`) gekoppelt.
  - Einheitliche Umbenennung: Beide Dateien erhalten exakt denselben neuen Namen und dieselbe fortlaufende Nummer.
  - Selektiert der Benutzer das Foto, werden stets RAW und JPG gemeinsam ausgewählt und importiert.
  - Vollständige Unterstützung für getrennte Unter- oder Hauptordner (`.../RAW` und `.../JPG`) bei simultaner Kopplung.
  - Beide Dateien werden in der Historie-Datenbank mit ihren SHA-256 Hashes erfasst, damit künftige Scans Duplikate lückenlos erkennen.
- **XMP-Sidecar-Synchronisation (`.xmp`):**
  - Vorhandene `.xmp`-Metadatendateien (z.B. von Lightroom, Capture One oder Kamera-Bewertungen) werden automatisch erkannt und mitkopiert.
  - Die `.xmp`-Dateien werden exakt synchron zum neuen Zieldateinamen umbenannt.
  - Beim optionalen Löschen von der Quelle nach erfolgreichem Import werden Sidecars erst dann gelöscht, wenn alle Kopiervorgänge und Prüfsummenvalidierungen erfolgreich waren.
- **UI-Integration für RAW+JPG & XMP:**
  - Neue Konfigurations-Checkboxen in der Seitenleiste: *„RAW & JPG als logische Einheit koppeln“* und *„XMP-Sidecars (.xmp) synchron mitführen“*.
  - Galerieansicht zeigt einen visuellen Badge (`RAW+JPG`, `RAW+JPG+XMP`, `+XMP`) auf den Fotokarten.
  - Tabellenansicht zeigt im Typfeld `RAW+JPG` sowie die kombinierte Gesamtdateigröße.
  - Schnellvorschau (`QuickPreviewDialog`) nutzt bei RAW+JPG-Paaren automatisch das Begleit-JPG für sofortigen, gestochen scharfen Bildaufbau.
  - Speicherkapazitätsprüfung berechnet das Gesamtdatenvolumen inklusive Begleitdateien und Sidecars.

## [0.6.0] - 2026-11-03

### Hinzugefügt
- **Duales Backup / 2. Sicherungsziel (`core/importer.py`, `gui_qt/widgets/path_selector.py`):**
  - Option zum automatischen simultanen Kopieren auf ein zweites Ziel (z.B. NAS oder externe Backup-Festplatte) direkt während des Imports.
  - Eigener Füllstandsbalken mit Speicherplatzprüfung für das 2. Backup-Ziel.
  - Quelllöschung (sofern aktiviert) erfolgt erst nach erfolgreichem Schreiben und Verifizieren *beider* Ziele.
- **Bit-genaue Integritätsprüfung (SHA-256 Checksum Verification):**
  - Automatischer Vergleich der SHA-256 Prüfsummen nach dem Schreibvorgang zwischen Quell- und Zieldatei (sowie Backup-Datei).
  - Erkennt Übertragungsfehler oder Dateibeschädigungen sofort und schützt vor Datenverlust.

## [0.5.1] - 2026-11-03

### Behoben & Verbessert
- **Sidebar-Layout (Vertikales Form-Design):**
  - Umstellung der Quell- und Zielpfade auf ein vertikales Layout (Label oben, breites Eingabefeld mit Durchsuchen-Button darunter).
  - Beseitigung aller horizontalen Stauchungen und Textüberhänge.
  - JPG/RAW-Organisation als kompaktes, vollwertiges Dropdown-Menü (`QComboBox`) umgesetzt.
- **Speicherplatzbalken (`StorageBarWidget`):**
  - Entzerren von Titel und Speicherdetails (Prozentanzeige rechts oben, Füllstandsbalken und vollständige GB-Details vollflächig darunter).
- **Responsive Filterleiste (`FilterBarWidget`):**
  - Mindestbreite für das Suchfeld garantiert; kein Zusammenschrumpfen mehr auf `...`.
  - Kompakte Beschriftungen und Schaltflächen.
- **Empty-State-Platzhalter (`EmptyStateWidget`):**
  - Anstelle eines leeren schwarzen Tabellenfeldes wird vor dem ersten Scan ein elegantes Platzhalter-Widget mit Hilfetext und Direkt-Scan-Button angezeigt.

## [0.5.0] - 2026-11-03

### Hinzugefügt
- **Quick-Look / Vollbild-Schnellvorschau (`gui_qt/dialogs/quick_preview_dialog.py`):**
  - Schnelle Tastatur- und Mausvorschau für Fotos und RAWs per **Leertaste (Space)** oder **Doppelklick**.
  - Flüssiges Blättern mit den Pfeiltasten (Links/Rechts) und Schließen per Leertaste oder Escape.
  - Direkte Auswahl/Abwahl für den Import über die Taste `S` oder Checkbox direkt im Vorschaufenster.
  - Integrierter EXIF-Inspektor mit Kamera-Name, Aufnahmedatum, Dateigröße und Status.
  - Extrem schnelles Rendern von RAW-Dateien über eingebettete JPEG-Previews.
- **Echtzeit-Durchsatz (MB/s) & verbleibende Restzeit (ETA) beim Import:**
  - Während des Importvorgangs wird kontinuierlich die Übertragungsgeschwindigkeit und die verbleibende Restzeit berechnet und im Statusbalken visualisiert.

### Behoben
- **Kompakte Kopfzeile & Versionsanzeige:**
  - Vertikaler Platzbedarf der Titelleiste (`HeaderBanner`) und des Versionsabzeichens (`#versionBadge`) drastisch reduziert (von ~65px auf schlanke 42px).
  - Saubere vertikale Zentrierung von Logo, App-Titel, Versions-Badge und Aktions-Buttons.

## [0.4.0] - 2026-11-03

### Hinzugefügt
- **Modernisierter Fluent Dark Splashscreen (`gui_qt/widgets/splash_screen.py`):**
  - Eleganter Startbildschirm beim App-Start mit Logo, Versionsanzeige und Ladefortschritt (`QSplashScreen`).
  - Asynchrone Statusanzeige während der Initialisierung von Ressourcen, Hardware-Erkennung und Datenmodellen.
- **Speicherplatz-Visualisierung (`gui_qt/widgets/storage_bar.py`):**
  - Dynamische Anzeige des belegten und freien Speichers für Quelllaufwerke (SD-Karten/Ordner) und Ziellaufwerke (Festplatten/Netzwerkfreigaben).
  - Farbcodierte Füllstandsbalken (Normal, Warnung bei >85%, Kritisch bei >95%).
  - **Pre-Flight-Speicherkapazitätsprüfung:** Automatische Vorab-Prüfung, ob auf der Zielfestplatte genügend freier Speicher für die ausgewählten Fotos vorhanden ist, mit visueller Warnung und Sperre bei Speicherengpässen.
- **Stufenloser Zoom-Slider für die Fotogalerie:**
  - Schieberegler in der Filterleiste zum Skalieren der Galerie-Vorschaubilder zwischen 110px und 320px.
  - Dynamische Anpassung des `GalleryDelegate`-Rasters und flüssiges Reflow.
- **Neues 2-Spalten-Layout (Sidebar links, Medienbereich rechts):**
  - Vertikaler Splitter durch horizontalen Splitter ersetzt: Einstellungen, Laufwerksauswahl und Aktionen befinden sich in einer scrollbaren Sidebar links, wodurch der Foto- und Tabellenbereich die maximale Fensterhöhe erhält.
- **Erweiterte Speicherplatz-Erkennung (`core/drive_detector.py`):**
  - Neues Datenmodell `DiskSpaceInfo` und Hilfsfunktionen `get_disk_space()` und `format_size()`.
  - Unterstützung für lokale Festplatten, Wechsellaufwerke und UNC-Netzwerkpfade.

## [0.3.2] - 2026-10-22
