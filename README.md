# Collegamento RoboAmico a Supabase

## Flusso

- `robot.py` invia una riga a `robot_results` per ogni risposta selezionata, anche se il robot chiede di riprovare.
- Il sito legge i riepiloghi dalla vista `robot_quiz_stats` ogni due secondi.
- I dati passano da Supabase; il sito può essere pubblicato come pagina statica GitHub Pages e non richiede Flask online.

## 1. Crea le tabelle Supabase

Nel progetto Supabase apri **SQL Editor**, crea una query e incolla `supabase_schema.sql`. Eseguila una volta. Lo script crea tabelle separate con prefisso `robot_`, così non sovrascrive eventuali tabelle già presenti.

## 2. Pubblica il sito

Metti nella cartella pubblicata da GitHub Pages `index.html`, `app_progetto.html`, `supabase-config.js`, `manifest.json`, `sw.js`, `sfondo.jpg` e `icon.svg`. Il file di configurazione contiene la chiave **publishable** del progetto, pensata per il codice pubblico. Le regole SQL abilitano l'accesso anonimo alle sole tabelle RoboAmico.

## 3. Avvia il robot

Metti `robot.py` e `supabase_config.py` nella stessa cartella sul Raspberry Pi. Installa le dipendenze già indicate in testa a `robot.py` e avvia il programma come prima. La configurazione usa il profilo `RoboAmico` e il quiz `Quiz Robotica`; si possono cambiare con le variabili d'ambiente `ROBOT_PROFILE` e `ROBOT_QUIZ`.

## Accesso ai dati

Le policy di questo schema consentono a chiunque abbia la pagina e l'URL del progetto di leggere, aggiungere e modificare profili, quiz e risultati RoboAmico. Usa soprannomi, non dati personali. Per proteggere dati individuali serve aggiungere autenticazione e policy per utente prima della pubblicazione.
