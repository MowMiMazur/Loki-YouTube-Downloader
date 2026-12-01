/* ============================================================
   Loki — translations (i18n). Single source of truth for UI copy.
   Use t("key", { var: value }); static nodes: data-i18n="key".
   ============================================================ */
"use strict";

const I18N = {
  en: {
    /* Header / tabs */
    app_sub: "download from YouTube",
    tab_download: "Download",
    tab_settings: "Settings",
    tab_console: "Console",

    /* Download */
    url_ph: "https://www.youtube.com/watch?v=...",
    check: "Check",
    info_channel: "Channel",
    info_length: "Length",
    format: "Format",
    quality: "Quality",
    codec: "Codec",
    video: "Video",
    audio: "Audio",
    download: "Download",
    pause: "Pause",
    resume: "Resume",
    cancel: "Cancel",
    best_available: "Best available",

    /* Settings */
    save_folder: "Download folder",
    browse: "Browse",
    open: "Open",
    language: "Language",
    default_format: "Default format",
    audio_quality: "Audio quality",
    video_codec: "Video codec",
    audio_codec: "Audio codec",

    cookies_head: "Cookies — sign-in / age-restricted (18+)",
    cookies_intro: "Needed for age-restricted videos and content available after signing in.",
    cookies_file_title: "cookies.txt file <b>(recommended)</b>",
    cookies_not_loaded: "Not loaded",
    cookies_loaded: "Loaded (encrypted)",
    cookies_import: "Load file…",
    cookies_change: "Change file…",
    cookies_remove: "Remove",
    cookies_file_hint:
      "The file is <b>encrypted</b> (Windows DPAPI) and stored locally — you can delete the original. " +
      "Set up once, <b>no need to close the browser</b>. Export with the “Get cookies.txt LOCALLY” extension.",
    cookies_browser_title: "…or cookies from a browser",
    cookies_browser_none: "None",
    cookies_browser_hint:
      "Used only when no file is loaded. The selected browser must be <b>closed</b> before each download.",

    ffmpeg_label: "FFmpeg component",
    ffmpeg_checking: "Checking…",
    ffmpeg_download: "Download FFmpeg",
    ffmpeg_ready: "Detected — ready.",
    ffmpeg_missing: "Not detected. Required to merge video and convert audio.",

    engine_label: "Download engine (yt-dlp)",
    engine_update: "Update",

    copy: "Copy",
    copied: "Copied ✓",
    clear_console: "Clear console",
    console_empty: "Console is empty.",

    /* Statuses / progress */
    ready: "Ready",
    fetching_info: "Fetching info…",
    ready_to_download: "Ready to download.",
    info_error_status: "Failed to fetch info.",
    initializing: "Initializing…",
    processing: "Processing (merging / converting)…",
    downloading: "Downloading…",
    remaining: "{eta} left",
    done_check: "Completed ✓",
    dl_complete_status: "Download complete.",
    dl_error_status: "Download error.",
    resuming: "Resuming…",
    paused_status: "Paused.",
    cancelled_status: "Download cancelled.",
    cancelled_progress: "Cancelled",
    error_progress: "Error",

    /* Dialogs */
    dlg_ok: "OK",
    dlg_finished_title: "Download complete",
    dlg_finished_text: "File saved to:\n{folder}",
    dlg_saved_generic: "The file has been saved.",
    open_folder: "Open folder",
    dlg_error_title: "Error",
    dlg_info_error_text: "Failed to fetch video info.",
    unknown_error: "Unknown error.",
    dlg_cookie_locked_title: "Cannot read the browser cookies",
    dlg_cookie_locked_text:
      "The system denied access to the cookie database. Two possible reasons:\n\n" +
      "1. The browser is running — close it COMPLETELY (all windows, check the system tray).\n" +
      "2. Your antivirus protects browser data (ESET, Bitdefender, Kaspersky and others block " +
      "other programs from reading the profile, even with the browser closed).\n\n" +
      "If the browser is closed, use a cookies.txt file instead — export it with the " +
      "“Get cookies.txt LOCALLY” extension and load it in Settings. That path works regardless of the antivirus.",
    dlg_forbidden_title: "YouTube refused the stream (403)",
    dlg_forbidden_text:
      "YouTube is currently serving high-quality streams only to players that pass its new " +
      "anti-bot check, and it rejects everything else after a few kilobytes. Neither your link " +
      "nor your connection is at fault.\n\n" +
      "One stream is still served in full: progressive 360p (video with sound). " +
      "You can download that now, or wait for a yt-dlp update that restores the rest.",
    dlg_forbidden_action: "Download in 360p",
    dlg_forbidden_text_final:
      "YouTube refused the 360p stream as well. Try again in a few minutes — and if you have " +
      "a cookies.txt file for a signed-in account, load it in Settings; that often helps.",
    dl_progressive_status: "Downloading the fallback stream (360p)…",
    dlg_needs_cookies_title: "Sign-in required (cookies)",
    dlg_needs_cookies_text:
      "This video requires signing in — e.g. an age restriction (18+) or content available only " +
      "after logging in.\n\nGo to Settings → Cookies, pick the browser where you are signed in to " +
      "YouTube, CLOSE it and try again.",

    /* FFmpeg modal */
    ff_modal_title: "FFmpeg component required",
    ff_modal_text:
      "FFmpeg is required to merge video with audio (quality above 720p) and to convert audio. " +
      "Download it automatically now?",
    ff_modal_yes: "Download FFmpeg",
    ff_modal_no: "Close app",
    ff_progress: "Downloading FFmpeg… {pct}%",
    ff_done: "Done ✓",
    ff_ready_status: "FFmpeg ready.",
    ff_fail_status: "FFmpeg download error.",
    ff_fail_title: "Failed to download FFmpeg",
    ff_fail_text: "Error: {detail}. Try again or close the app.",
    ff_notinzip: "ffmpeg.exe not found in the archive.",
    ff_retry: "Try again",
    ff_deny_title: "FFmpeg is required",
    ff_deny_text:
      "Without FFmpeg the app cannot merge video with audio or convert audio. The app will now close.",

    /* yt-dlp engine */
    engine_version: "Version {v}",
    engine_checking: "Version {v} — checking…",
    engine_update_avail: "Newer version available: {cur} → {latest}",
    engine_current: "Version {v} — up to date",
    engine_updating: "Updating… this may take a while.",
    engine_update_err: "Update error: {detail}",
    ytdlp_updated_status: "yt-dlp updated — please restart the app.",
    ytdlp_frozen: "Update works only when running from source (python main.py).",
    ytdlp_updated: "Updated. Restart the app to use the new version.",

    /* App update (signed releases, installed by the app itself) */
    upd_badge: "New v{v}",
    upd_badge_downloading: "Downloading v{v} · {pct}%",
    upd_badge_ready: "v{v} ready — restart",
    upd_badge_hint: "A newer version is available — click for details.",
    upd_title: "A new version is available",
    upd_text_install: "A newer release of Loki has been published. It is downloaded, checked " +
      "(signature and SHA-256) and installed by the app itself.",
    upd_text_source: "A newer release has been published. Running from source, the app does not " +
      "replace itself — update the repository or download the new version.",
    upd_text_readonly: "Loki's folder is read-only ({folder}), so the app can't replace itself. " +
      "Instead, it can download the new version to your Downloads folder — checked the same way " +
      "(signature, SHA-256, start-up test).",
    upd_text_os: "A newer release has been published. Download it from the program page.",
    upd_title_downloading: "Downloading the update",
    upd_text_downloading: "The new version downloads in the background — you can keep using the app.",
    upd_title_verifying: "Checking the update",
    upd_text_verifying: "Checking the downloaded version before installing it…",
    upd_title_ready: "Update ready",
    upd_text_ready: "Version {v} has been downloaded and verified. Restart Loki to switch to it — " +
      "or keep working: it installs itself when you close the app.",
    upd_title_restarting: "Installing the update",
    upd_text_restarting: "Starting version {v}… This window closes once it is up.",
    upd_title_failed: "Update failed",
    upd_current: "Installed",
    upd_latest: "Available",
    upd_released: "Released {date}",
    upd_get: "Open the download page",
    upd_install: "Download and install",
    upd_restart: "Restart now",
    upd_on_close: "When I close the app",
    upd_hide: "Hide",
    upd_later: "Later",
    upd_close: "Close",
    upd_busy_download: "Wait for the current download to finish, then restart.",
    upd_progress: "Downloaded {pct}%",
    upd_verifying_progress: "Checking…",
    upd_installing_progress: "Installing…",
    upd_status: "New version {v} is available.",
    upd_done_title: "Updated",
    upd_done_text: "Loki has been updated to version {v}.",
    /* Read-only program folder (e.g. Program Files) */
    upd_save: "Download to Downloads",
    upd_admin: "Run as administrator",
    upd_admin_install: "Install as administrator",
    upd_reveal: "Show in folder",
    upd_note_admin: "Tip: run Loki as administrator and it updates itself automatically — " +
      "no copying files by hand.",
    upd_text_downloading_saved: "The new version is being downloaded to your Downloads folder — " +
      "you can keep using the app.",
    upd_title_saved: "New version in your Downloads folder",
    upd_text_saved: "Version {v} has been downloaded and checked (signature, SHA-256, start-up test):\n{path}",
    upd_note_saved_admin: "To install it, choose “Install as administrator”: Loki restarts with " +
      "administrator rights (Windows asks for permission), takes this file and updates itself.",
    upd_note_saved_manual: "To install it, close Loki and replace the program file in {folder} with " +
      "this one (keep the current file name).",
    upd_busy_admin: "Restarting as administrator is possible once the current download has finished.",
    upd_title_elevating: "Restarting as administrator",
    upd_text_elevating: "Confirm in the Windows prompt (User Account Control). Loki restarts with " +
      "administrator rights and installs version {v} by itself.",
    upd_elevating_progress: "Waiting for permission…",
    upd_notice_elevation_cancelled: "Administrator rights were not granted, so nothing changed. " +
      "You can try again or install the update yourself.",
    upd_notice_elevation_failed: "Loki could not restart as administrator. Try right-clicking " +
      "the program file → “Run as administrator”.",
    upd_badge_saved: "v{v} in Downloads",

    appupd_label: "Program updates",
    appupd_check: "Check now",
    appupd_idle: "Version {cur}. Checked automatically once a day.",
    appupd_checking: "Checking…",
    appupd_up_to_date: "You have the latest version ({cur}).",
    appupd_available: "Version {v} is available.",
    appupd_downloading: "Downloading version {v}: {pct}%",
    appupd_verifying: "Checking the downloaded version {v}…",
    appupd_ready: "Version {v} is ready — it installs on restart.",
    appupd_restarting: "Installing version {v}…",
    appupd_downloading_saved: "Downloading version {v} to Downloads: {pct}%",
    appupd_saved: "Version {v} is waiting in your Downloads folder.",
    appupd_elevating: "Restarting as administrator…",
    appupd_rejected: "Version {v} failed to start and was rolled back; it will not be installed again automatically.",

    upd_err_retry_later: "The update server asked to try again later (in about {min} min).",
    upd_err_maintenance: "The update server is under maintenance. Try again in about {min} min.",
    upd_err_network: "Could not reach the update server. The app will try again later.",
    upd_err_not_found: "The update server does not know this program. Please report it to the author.",
    upd_err_server_refused: "The update server refused the request. Next try tomorrow.",
    upd_err_verify_failed: "The published release failed verification and was not installed.",
    upd_err_download_failed: "The update could not be downloaded. The app will try again later.",
    upd_err_download_invalid: "The downloaded file did not match the signed release and was deleted.",
    upd_err_self_test_failed: "The new version failed its start-up test and was not installed.",
    upd_err_install_failed: "The update could not be installed. The current version stays.",
    upd_err_rollback_failed: "The new version failed to start and the previous one could not be restored. " +
      "Download Loki again from the program page.",
    upd_err_start_failed: "Version {v} failed to start, so the previous version was restored.",
    upd_err_internal: "Unexpected updater error — see the console.",
    upd_err_save_failed: "The new version could not be saved to the Downloads folder.",

    /* Cookies — dialogs */
    cookies_import_ok_title: "Cookies loaded",
    cookies_import_ok_text:
      "The cookies file was encrypted (Windows DPAPI) and stored locally. You can now delete the original file.",
    cookies_import_fail_title: "Not loaded",

    /* Backend error codes */
    err_no_url: "Enter a video link.",
    err_busy: "A download is already in progress.",
    err_no_folder: "The download folder does not exist.",
    err_not_cookies: "This doesn't look like a cookies.txt file (Netscape format).",

    footer_credit: "Created with ❤️ by MAZNET Mateusz Mazur",
  },

  pl: {
    app_sub: "pobieranie z YouTube",
    tab_download: "Pobieranie",
    tab_settings: "Ustawienia",
    tab_console: "Konsola",

    url_ph: "https://www.youtube.com/watch?v=...",
    check: "Sprawdź",
    info_channel: "Kanał",
    info_length: "Długość",
    format: "Format",
    quality: "Jakość",
    codec: "Kodek",
    video: "Wideo",
    audio: "Audio",
    download: "Pobierz",
    pause: "Pauza",
    resume: "Wznów",
    cancel: "Anuluj",
    best_available: "Najlepsza dostępna",

    save_folder: "Folder zapisu",
    browse: "Przeglądaj",
    open: "Otwórz",
    language: "Język",
    default_format: "Domyślny format",
    audio_quality: "Jakość audio",
    video_codec: "Kodek Video",
    audio_codec: "Kodek Audio",

    cookies_head: "Cookies — logowanie / filmy 18+",
    cookies_intro: "Potrzebne do filmów z ograniczeniem wieku oraz treści dostępnych po zalogowaniu.",
    cookies_file_title: "Plik cookies.txt <b>(zalecane)</b>",
    cookies_not_loaded: "Nie wczytano",
    cookies_loaded: "Wczytano (zaszyfrowane)",
    cookies_import: "Wczytaj plik…",
    cookies_change: "Zmień plik…",
    cookies_remove: "Usuń",
    cookies_file_hint:
      "Plik jest <b>szyfrowany</b> (Windows DPAPI) i przechowywany lokalnie — oryginał możesz usunąć. " +
      "Konfiguracja raz, <b>bez zamykania przeglądarki</b>. Eksport: wtyczka „Get cookies.txt LOCALLY”.",
    cookies_browser_title: "…albo cookies z przeglądarki",
    cookies_browser_none: "Brak",
    cookies_browser_hint:
      "Używane tylko gdy nie wczytano pliku. Wybraną przeglądarkę trzeba <b>zamknąć</b> przed każdym pobieraniem.",

    ffmpeg_label: "Składnik FFmpeg",
    ffmpeg_checking: "Sprawdzanie…",
    ffmpeg_download: "Pobierz FFmpeg",
    ffmpeg_ready: "Wykryto — gotowy.",
    ffmpeg_missing: "Nie wykryto. Wymagany do łączenia wideo i konwersji audio.",

    engine_label: "Silnik pobierania (yt-dlp)",
    engine_update: "Aktualizuj",

    copy: "Kopiuj",
    copied: "Skopiowano ✓",
    clear_console: "Wyczyść konsolę",
    console_empty: "Konsola jest pusta.",

    ready: "Gotowy",
    fetching_info: "Pobieranie informacji…",
    ready_to_download: "Gotowe do pobrania.",
    info_error_status: "Nie udało się pobrać informacji.",
    initializing: "Inicjowanie…",
    processing: "Przetwarzanie (łączenie / konwersja)…",
    downloading: "Pobieranie…",
    remaining: "pozostało {eta}",
    done_check: "Ukończono ✓",
    dl_complete_status: "Pobieranie ukończone.",
    dl_error_status: "Błąd pobierania.",
    resuming: "Wznawianie…",
    paused_status: "Wstrzymano.",
    cancelled_status: "Pobieranie anulowane.",
    cancelled_progress: "Anulowano",
    error_progress: "Błąd",

    dlg_ok: "OK",
    dlg_finished_title: "Pobieranie ukończone",
    dlg_finished_text: "Plik został zapisany w:\n{folder}",
    dlg_saved_generic: "Plik został zapisany.",
    open_folder: "Otwórz folder",
    dlg_error_title: "Błąd",
    dlg_info_error_text: "Nie udało się pobrać informacji o filmie.",
    unknown_error: "Nieznany błąd.",
    dlg_cookie_locked_title: "Brak dostępu do cookies przeglądarki",
    dlg_cookie_locked_text:
      "System odmówił dostępu do bazy cookies. Dwie możliwe przyczyny:\n\n" +
      "1. Przeglądarka jest uruchomiona — zamknij ją CAŁKOWICIE (wszystkie okna, sprawdź zasobnik).\n" +
      "2. Antywirus chroni dane przeglądarki (ESET, Bitdefender, Kaspersky i podobne blokują odczyt " +
      "profilu przez inne programy, nawet przy zamkniętej przeglądarce).\n\n" +
      "Jeśli przeglądarka jest zamknięta, użyj pliku cookies.txt — wyeksportuj go wtyczką " +
      "„Get cookies.txt LOCALLY” i wczytaj w Ustawieniach. To obejście działa niezależnie od antywirusa.",
    dlg_forbidden_title: "YouTube odmówił strumienia (403)",
    dlg_forbidden_text:
      "YouTube wydaje teraz strumienie w wysokiej jakości tylko odtwarzaczom, które przechodzą jego " +
      "nowe zabezpieczenie antybotowe — pozostałym przerywa transmisję po kilku kilobajtach. " +
      "Ani link, ani Twoje łącze nie są tu winne.\n\n" +
      "Jeden strumień nadal jest wydawany w całości: progresywne 360p (obraz z dźwiękiem). " +
      "Możesz pobrać go teraz albo poczekać na aktualizację yt-dlp, która przywróci resztę.",
    dlg_forbidden_action: "Pobierz w 360p",
    dlg_forbidden_text_final:
      "YouTube odmówił także strumienia 360p. Spróbuj ponownie za kilka minut — a jeśli masz plik " +
      "cookies.txt zalogowanego konta, wczytaj go w Ustawieniach; to często pomaga.",
    dl_progressive_status: "Pobieranie strumienia awaryjnego (360p)…",
    dlg_needs_cookies_title: "Wymagane logowanie (cookies)",
    dlg_needs_cookies_text:
      "Ten film wymaga zalogowania — np. ograniczenie wieku 18+ lub treść dostępna tylko po zalogowaniu.\n\n" +
      "Wejdź w Ustawienia → Cookies, wybierz przeglądarkę, w której jesteś zalogowany na YouTube, ZAMKNIJ ją i spróbuj ponownie.",

    ff_modal_title: "Wymagany składnik FFmpeg",
    ff_modal_text:
      "FFmpeg jest niezbędny do łączenia obrazu z dźwiękiem (jakość powyżej 720p) oraz konwersji audio. " +
      "Czy pobrać go teraz automatycznie?",
    ff_modal_yes: "Pobierz FFmpeg",
    ff_modal_no: "Zamknij program",
    ff_progress: "Pobieranie FFmpeg… {pct}%",
    ff_done: "Gotowe ✓",
    ff_ready_status: "FFmpeg gotowy.",
    ff_fail_status: "Błąd pobierania FFmpeg.",
    ff_fail_title: "Nie udało się pobrać FFmpeg",
    ff_fail_text: "Błąd: {detail}. Spróbuj ponownie lub zamknij program.",
    ff_notinzip: "Nie znaleziono ffmpeg.exe w archiwum.",
    ff_retry: "Spróbuj ponownie",
    ff_deny_title: "FFmpeg jest niezbędny",
    ff_deny_text:
      "Bez FFmpeg program nie może łączyć obrazu z dźwiękiem ani konwertować audio. Program zostanie zamknięty.",

    engine_version: "Wersja {v}",
    engine_checking: "Wersja {v} — sprawdzanie…",
    engine_update_avail: "Dostępna nowsza wersja: {cur} → {latest}",
    engine_current: "Wersja {v} — aktualna",
    engine_updating: "Aktualizowanie… może chwilę potrwać.",
    engine_update_err: "Błąd aktualizacji: {detail}",
    ytdlp_updated_status: "yt-dlp zaktualizowany — uruchom program ponownie.",
    ytdlp_frozen: "Aktualizacja działa tylko przy uruchomieniu ze źródeł (python main.py).",
    ytdlp_updated: "Zaktualizowano. Uruchom program ponownie, aby użyć nowej wersji.",

    upd_badge: "Nowa v{v}",
    upd_badge_downloading: "Pobieranie v{v} · {pct}%",
    upd_badge_ready: "v{v} gotowa — uruchom ponownie",
    upd_badge_hint: "Dostępna jest nowsza wersja — kliknij po szczegóły.",
    upd_title: "Dostępna nowa wersja",
    upd_text_install: "Ukazało się nowsze wydanie programu Loki. Program sam je pobierze, sprawdzi " +
      "(podpis i SHA-256) i zainstaluje.",
    upd_text_source: "Ukazało się nowsze wydanie. Uruchomiony ze źródeł program nie podmienia sam " +
      "siebie — zaktualizuj repozytorium albo pobierz nową wersję.",
    upd_text_readonly: "Folder programu jest tylko do odczytu ({folder}), więc Loki nie może sam się " +
      "podmienić. Zamiast tego pobierze nową wersję do folderu Pobrane — sprawdzoną tak samo " +
      "(podpis, SHA-256, test uruchomienia).",
    upd_text_os: "Ukazało się nowsze wydanie. Pobierz je ze strony programu.",
    upd_title_downloading: "Pobieranie aktualizacji",
    upd_text_downloading: "Nowa wersja pobiera się w tle — możesz dalej korzystać z programu.",
    upd_title_verifying: "Sprawdzanie aktualizacji",
    upd_text_verifying: "Sprawdzanie pobranej wersji przed instalacją…",
    upd_title_ready: "Aktualizacja gotowa",
    upd_text_ready: "Wersja {v} została pobrana i sprawdzona. Uruchom Lokiego ponownie, aby się na nią " +
      "przełączyć — albo pracuj dalej: zainstaluje się sama po zamknięciu programu.",
    upd_title_restarting: "Instalowanie aktualizacji",
    upd_text_restarting: "Uruchamianie wersji {v}… To okno zamknie się, gdy nowa wersja wstanie.",
    upd_title_failed: "Aktualizacja nie powiodła się",
    upd_current: "Zainstalowana",
    upd_latest: "Dostępna",
    upd_released: "Wydano {date}",
    upd_get: "Otwórz stronę pobierania",
    upd_install: "Pobierz i zainstaluj",
    upd_restart: "Uruchom ponownie",
    upd_on_close: "Przy zamknięciu",
    upd_hide: "Ukryj",
    upd_later: "Później",
    upd_close: "Zamknij",
    upd_busy_download: "Poczekaj, aż skończy się bieżące pobieranie, i wtedy uruchom ponownie.",
    upd_progress: "Pobrano {pct}%",
    upd_verifying_progress: "Sprawdzanie…",
    upd_installing_progress: "Instalowanie…",
    upd_status: "Dostępna nowa wersja {v}.",
    upd_done_title: "Zaktualizowano",
    upd_done_text: "Loki został zaktualizowany do wersji {v}.",
    /* Folder programu tylko do odczytu (np. Program Files) */
    upd_save: "Pobierz do folderu Pobrane",
    upd_admin: "Uruchom jako administrator",
    upd_admin_install: "Zainstaluj jako administrator",
    upd_reveal: "Pokaż w folderze",
    upd_note_admin: "Wskazówka: uruchom Lokiego jako administrator, a zaktualizuje się automatycznie — " +
      "bez ręcznego podmieniania plików.",
    upd_text_downloading_saved: "Nowa wersja pobiera się do folderu Pobrane — możesz dalej korzystać " +
      "z programu.",
    upd_title_saved: "Nowa wersja w folderze Pobrane",
    upd_text_saved: "Wersja {v} została pobrana i sprawdzona (podpis, SHA-256, test uruchomienia):\n{path}",
    upd_note_saved_admin: "Aby ją zainstalować, wybierz „Zainstaluj jako administrator”: Loki uruchomi się " +
      "ponownie z uprawnieniami administratora (Windows poprosi o zgodę), weźmie ten plik i sam się zaktualizuje.",
    upd_note_saved_manual: "Aby ją zainstalować, zamknij Lokiego i zastąp tym plikiem program w folderze " +
      "{folder} (zachowaj dotychczasową nazwę pliku).",
    upd_busy_admin: "Ponowne uruchomienie jako administrator będzie możliwe po zakończeniu bieżącego pobierania.",
    upd_title_elevating: "Uruchamianie jako administrator",
    upd_text_elevating: "Potwierdź w oknie Windows (Kontrola konta użytkownika). Loki uruchomi się ponownie " +
      "z uprawnieniami administratora i sam zainstaluje wersję {v}.",
    upd_elevating_progress: "Czekam na zgodę…",
    upd_notice_elevation_cancelled: "Nie przyznano uprawnień administratora, więc nic się nie zmieniło. " +
      "Możesz spróbować ponownie albo zainstalować aktualizację samodzielnie.",
    upd_notice_elevation_failed: "Nie udało się uruchomić Lokiego jako administrator. Spróbuj: prawy " +
      "przycisk na pliku programu → „Uruchom jako administrator”.",
    upd_badge_saved: "v{v} w Pobranych",

    appupd_label: "Aktualizacje programu",
    appupd_check: "Sprawdź teraz",
    appupd_idle: "Wersja {cur}. Sprawdzanie automatyczne raz dziennie.",
    appupd_checking: "Sprawdzanie…",
    appupd_up_to_date: "Masz najnowszą wersję ({cur}).",
    appupd_available: "Dostępna jest wersja {v}.",
    appupd_downloading: "Pobieranie wersji {v}: {pct}%",
    appupd_verifying: "Sprawdzanie pobranej wersji {v}…",
    appupd_ready: "Wersja {v} jest gotowa — zainstaluje się po ponownym uruchomieniu.",
    appupd_restarting: "Instalowanie wersji {v}…",
    appupd_downloading_saved: "Pobieranie wersji {v} do folderu Pobrane: {pct}%",
    appupd_saved: "Wersja {v} czeka w folderze Pobrane.",
    appupd_elevating: "Uruchamianie jako administrator…",
    appupd_rejected: "Wersja {v} nie uruchomiła się poprawnie i została wycofana; nie zainstaluje się ponownie automatycznie.",

    upd_err_retry_later: "Serwer aktualizacji prosi o ponowienie później (za ok. {min} min).",
    upd_err_maintenance: "Na serwerze aktualizacji trwają prace techniczne. Spróbuj za ok. {min} min.",
    upd_err_network: "Brak połączenia z serwerem aktualizacji. Program spróbuje ponownie później.",
    upd_err_not_found: "Serwer aktualizacji nie zna tego programu. Zgłoś to autorowi.",
    upd_err_server_refused: "Serwer aktualizacji odrzucił zapytanie. Kolejna próba jutro.",
    upd_err_verify_failed: "Opublikowane wydanie nie przeszło weryfikacji i nie zostało zainstalowane.",
    upd_err_download_failed: "Nie udało się pobrać aktualizacji. Program spróbuje ponownie później.",
    upd_err_download_invalid: "Pobrany plik nie zgadzał się z podpisanym wydaniem i został usunięty.",
    upd_err_self_test_failed: "Nowa wersja nie przeszła testu uruchomienia i nie została zainstalowana.",
    upd_err_install_failed: "Nie udało się zainstalować aktualizacji. Zostaje obecna wersja.",
    upd_err_rollback_failed: "Nowa wersja nie wystartowała, a poprzedniej nie udało się przywrócić. " +
      "Pobierz Lokiego ponownie ze strony programu.",
    upd_err_start_failed: "Wersja {v} nie wystartowała, więc przywrócono poprzednią wersję.",
    upd_err_internal: "Nieoczekiwany błąd aktualizacji — szczegóły w konsoli.",
    upd_err_save_failed: "Nie udało się zapisać nowej wersji w folderze Pobrane.",

    cookies_import_ok_title: "Cookies wczytane",
    cookies_import_ok_text:
      "Plik cookies został zaszyfrowany (Windows DPAPI) i zapisany lokalnie. Oryginalny plik możesz teraz usunąć.",
    cookies_import_fail_title: "Nie wczytano",

    err_no_url: "Wprowadź link do filmu.",
    err_busy: "Pobieranie jest już w toku.",
    err_no_folder: "Folder zapisu nie istnieje.",
    err_not_cookies: "To nie wygląda na plik cookies.txt (format Netscape).",

    footer_credit: "Stworzono z ❤️ przez MAZNET Mateusz Mazur.",
  },
};

let LANG = "en";

function setLangCode(code) {
  LANG = I18N[code] ? code : "en";
}

function t(key, vars) {
  let s = (I18N[LANG] && I18N[LANG][key]) || (I18N.en && I18N.en[key]) || key;
  if (vars) {
    for (const k in vars) s = s.replaceAll("{" + k + "}", vars[k]);
  }
  return s;
}

/* Apply translations to static nodes (data-i18n / data-i18n-ph). */
function applyStaticI18n() {
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.innerHTML = t(el.getAttribute("data-i18n"));
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
    el.setAttribute("placeholder", t(el.getAttribute("data-i18n-ph")));
  });
}
