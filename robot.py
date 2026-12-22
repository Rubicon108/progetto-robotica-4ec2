#!/usr/bin/env python3
# RoboAmico - Master Controller
# Dipendenze: pip install pygame gTTS flask pyserial   +   sudo apt install mpg123

import os
import sys
import time
import random
import hashlib
import threading
import subprocess
import json
import urllib.request

from supabase_config import SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, ROBOT_PROFILE, ROBOT_QUIZ

import pygame
import serial
from gtts import gTTS
from flask import Flask, render_template_string

# --- CONFIGURAZIONE ---
LINGUA = "it"            # 'it' oppure 'en'
FULLSCREEN = True        # False per provare su PC
MAX_TENTATIVI = 2        # dopo questi errori il robot dice la risposta giusta e va avanti
CARTELLA_AUDIO = os.path.expanduser("~/cache_audio")
PORTE_ARDUINO = ("/dev/ttyACM0", "/dev/ttyUSB0")

# Comandi inviati ad Arduino: adattali al tuo sketch
CMD_CORRETTO = "C"
CMD_ERRATO = "E"

MSG = {
    "it": {
        "avvio": "Ciao! Pronto per giocare con RoboAmico?",
        "ok": "Bravissimo! Risposta corretta!",
        "riprova": "Non è questa. Riproviamo insieme!",
        "giusta": "La risposta giusta era: {r}. Andiamo avanti!",
        "fine": "Che bel lavoro! Abbiamo finito. Bravo!",
        "esito_ok": "Corretto", "esito_no": "Errato",
        "report": "Report", "chiudi": "Chiudi", "titolo_report": "Report sessione",
        "corrette": "Corrette", "errate": "Errate", "ricomincia": "Ricomincia",
    },
    "en": {
        "avvio": "Hello! Ready to play with RoboAmico?",
        "ok": "Great job! That is correct!",
        "riprova": "Not this one. Let's try again together!",
        "giusta": "The right answer was: {r}. Let's move on!",
        "fine": "Well done! We have finished. Great work!",
        "esito_ok": "Correct", "esito_no": "Wrong",
        "report": "Report", "chiudi": "Close", "titolo_report": "Session report",
        "corrette": "Correct", "errate": "Wrong", "ricomincia": "Restart",
    },
}[LINGUA]

# --- ARDUINO (prova entrambe le porte) ---
seriale_arduino = None
for _porta in PORTE_ARDUINO:
    try:
        seriale_arduino = serial.Serial(_porta, 9600, timeout=1)
        time.sleep(2)
        print(f"Arduino connesso su {_porta}")
        break
    except Exception as e:
        print(f"Arduino non trovato su {_porta}: {e}")
if seriale_arduino is None:
    print("Avviso: il robot funzionerà senza muovere le braccia.")


def invia_arduino(comando):
    global seriale_arduino
    if seriale_arduino is None:
        return
    try:
        seriale_arduino.write(comando.encode() + b"\n")
    except Exception as e:
        print(f"Errore seriale (cavo staccato?): {e}")
        seriale_arduino = None


# --- WEB APP MONITOR ---
app = Flask(__name__)


def _supabase_request(path, payload):
    """Invia una richiesta REST con la chiave pubblicabile e RLS Supabase."""
    url = SUPABASE_URL.rstrip("/") + "/rest/v1/" + path
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "apikey": SUPABASE_PUBLISHABLE_KEY,
            "Authorization": f"Bearer {SUPABASE_PUBLISHABLE_KEY}",
            "Content-Type": "application/json",
            "Prefer": "resolution=ignore-duplicates,return=minimal",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def prepara_sync_supabase():
    """Crea il profilo e il quiz configurati se non sono già presenti."""
    _supabase_request("robot_profiles?on_conflict=name", {"name": ROBOT_PROFILE})
    _supabase_request(
        "robot_quizzes?on_conflict=profile_name,name",
        {"profile_name": ROBOT_PROFILE, "name": ROBOT_QUIZ},
    )


def salva_risultato_supabase(categoria, domanda, risposta, corretto):
    """Salva una risposta del robot; una chiamata separata non blocca Pygame."""
    try:
        prepara_sync_supabase()
        payload = {
            "profile_name": ROBOT_PROFILE,
            "quiz_name": ROBOT_QUIZ,
            "category": str(categoria),
            "question": str(domanda),
            "answer": str(risposta),
            "is_correct": bool(corretto),
        }
        _supabase_request("robot_results", payload)
    except Exception as error:
        print(f"Sincronizzazione Supabase non riuscita: {error}")


def avvia_sync_supabase(categoria, domanda, risposta, corretto):
    threading.Thread(
        target=salva_risultato_supabase,
        args=(categoria, domanda, risposta, corretto),
        daemon=True,
    ).start()

dati_monitoraggio = {
    "lingua": LINGUA.upper(),
    "categoria": "...",
    "domanda": "...",
    "risposta_data": "-",
    "esito": "-",
    "stato": "attesa",   # attesa | ok | no
    "corrette": 0,
    "errate": 0,
}

PAGINA_HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>RoboAmico - Monitor</title>
    <meta charset="utf-8">
    <meta http-equiv="refresh" content="2">
    <style>
        body { font-family: Arial, sans-serif; background: #f0f4f8; text-align: center; padding: 20px; }
        .card { background: white; padding: 25px; border-radius: 15px; box-shadow: 0 4px 10px rgba(0,0,0,0.1); max-width: 450px; margin: auto; }
        h2 { color: #3498db; }
        .cat { color: #9b59b6; font-size: 0.9em; font-weight: bold; }
        .lang { color: #e67e22; font-weight: bold; }
        .ok { color: #2ecc71; font-weight: bold; font-size: 1.2em; }
        .no { color: #e74c3c; font-weight: bold; font-size: 1.2em; }
        .attesa { color: #7f8c8d; font-weight: bold; font-size: 1.2em; }
        .stat { font-size: 1.1em; margin-top: 15px; }
    </style>
</head>
<body>
    <div class="card">
        <h2>🤖 RoboAmico Live [<span class="lang">{{ dati.lingua }}</span>]</h2>
        <p class="cat">Category / Categoria: {{ dati.categoria }}</p>
        <p><strong>Question / Domanda:</strong><br>{{ dati.domanda }}</p>
        <p><strong>Last Answer / Ultima Risposta:</strong> {{ dati.risposta_data }}</p>
        <p><strong>Result / Esito:</strong> <span class="{{ dati.stato }}">{{ dati.esito }}</span></p>
        <hr>
        <div class="stat">
            ✅ Correct / Corrette: <strong>{{ dati.corrette }}</strong> |
            ❌ Wrong / Errate: <strong>{{ dati.errate }}</strong>
        </div>
    </div>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(PAGINA_HTML, dati=dati_monitoraggio)


def avvia_server_web():
    # 0.0.0.0 = visibile a tutta la rete locale. Usa '127.0.0.1' se non ti serve il tablet.
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)


threading.Thread(target=avvia_server_web, daemon=True).start()


# --- VOCE: thread + coda (lock) + cache su disco ---
lock_voce = threading.Lock()


def parla(testo, lang=None):
    lang = lang or LINGUA

    def _run():
        with lock_voce:  # una frase alla volta, nell'ordine in cui arrivano
            try:
                nome = hashlib.md5(f"{lang}:{testo}".encode()).hexdigest()
                percorso = os.path.join(CARTELLA_AUDIO, f"{nome}.mp3")
                if not os.path.exists(percorso):
                    os.makedirs(CARTELLA_AUDIO, exist_ok=True)
                    gTTS(text=testo, lang=lang).save(percorso)
                subprocess.run(["mpg123", "-q", percorso])
            except Exception as e:
                print(f"Errore audio: {e}")

    threading.Thread(target=_run, daemon=True).start()


# --- PYGAME ---
pygame.init()
LARGHEZZA, ALTEZZA = 800, 480
if FULLSCREEN:
    schermo = pygame.display.set_mode((LARGHEZZA, ALTEZZA), pygame.FULLSCREEN)
    pygame.mouse.set_visible(False)
else:
    schermo = pygame.display.set_mode((LARGHEZZA, ALTEZZA))
pygame.display.set_caption("RoboAmico")

SFONDO = (240, 244, 248)
BLU_TESTATA = (52, 152, 219)
BIANCO = (255, 255, 255)
NERO = (44, 62, 80)
VERDE_SUCCESSO = (46, 204, 113)
ROSSO_ERRORE = (231, 76, 60)
VIOLA_TECNICO = (155, 89, 182)
COLORI_OPZIONI = [(241, 196, 15), (26, 188, 156), (230, 126, 34)]

font_categoria = pygame.font.SysFont(None, 24, bold=True)
font_domanda = pygame.font.SysFont(None, 28, bold=True)
font_opzioni = pygame.font.SysFont(None, 24, bold=True)
font_feedback = pygame.font.SysFont(None, 30, bold=True)
font_report = pygame.font.SysFont(None, 20)


def a_capo(testo, font, max_w):
    righe, corrente = [], ""
    for parola in testo.split():
        prova = (corrente + " " + parola).strip()
        if font.size(prova)[0] <= max_w:
            corrente = prova
        else:
            if corrente:
                righe.append(corrente)
            corrente = parola
    if corrente:
        righe.append(corrente)
    return righe


def tronca(testo, font, max_w):
    if font.size(testo)[0] <= max_w:
        return testo
    while len(testo) > 1 and font.size(testo + "...")[0] > max_w:
        testo = testo[:-1]
    return testo + "..."


class PulsanteColorato:
    def __init__(self, x, y, w, h, testo, colore, indice):
        self.rect = pygame.Rect(x, y, w, h)
        self.testo = testo
        self.colore = colore
        self.indice = indice

    def disegna(self, sup):
        pygame.draw.rect(sup, self.colore, self.rect, border_radius=15)
        pygame.draw.rect(sup, NERO, self.rect, width=2, border_radius=15)
        righe = a_capo(self.testo, font_opzioni, self.rect.width - 20)
        y = self.rect.centery - (len(righe) * 24) // 2 + 12
        for riga in righe:
            s = font_opzioni.render(riga, True, NERO)
            sup.blit(s, s.get_rect(center=(self.rect.centerx, y)))
            y += 24

    def e_cliccato(self, pos):
        return self.rect.collidepoint(pos)


# --- DATABASE: 11 categorie, 23 domande (IT / EN) ---
def q(cat_it, cat_en, d_it, a_it, o_it, d_en, a_en, o_en, giusta=0):
    return {
        "it": {"cat": cat_it, "domanda": d_it, "audio": a_it, "opzioni": o_it, "corretta": giusta},
        "en": {"cat": cat_en, "domanda": d_en, "audio": a_en, "opzioni": o_en, "corretta": giusta},
    }


database_esercizi = [
    # 1 - Oggetti scolastici
    q("Oggetti Scolastici", "School Objects",
      "Quale oggetto si usa per scrivere sul quaderno?", "Quale di questi oggetti si usa per scrivere sul quaderno?",
      ["Una matita", "Un paio di forbici", "Una mela"],
      "Which object is used for writing in a notebook?", "Which of these objects is used for writing in a notebook?",
      ["A pencil", "A pair of scissors", "An apple"]),
    q("Oggetti Scolastici", "School Objects",
      "Quale strumento si usa per tagliare la carta?", "Quale di questi strumenti si usa per tagliare la carta?",
      ["Una gomma", "Un paio di forbici", "Un righello"],
      "Which tool is used for cutting paper?", "Which of these tools is used for cutting paper?",
      ["An eraser", "A pair of scissors", "A ruler"], giusta=1),
    q("Oggetti Scolastici", "School Objects",
      "Quale oggetto serve per tracciare linee dritte?", "Quale di questi oggetti serve per tracciare linee dritte?",
      ["Un righello", "Una bottiglia", "Uno stick di colla"],
      "Which object is used to draw straight lines?", "Which of these objects is used to draw straight lines?",
      ["A ruler", "A water bottle", "A glue stick"]),
    # 2 - Emozioni
    q("Emozioni", "Emotion Recognition",
      "Quale di questi volti esprime felicità?", "Quale di questi volti esprime felicità?",
      ["Sorriso", "Pianto", "Serio"],
      "Which of these faces expresses happiness?", "Which of these faces expresses happiness?",
      ["A big smile", "A crying face", "A serious face"]),
    q("Emozioni", "Emotion Recognition",
      "Come sarà un bambino che riceve un bel regalo?", "Se un bambino riceve un bel regalo, come sarà?",
      ["Felice e sorridente", "Arrabbiato", "Spaventato"],
      "What expression will a child have after a gift?", "If a child receives a gift, what expression will they have?",
      ["Happy and smiling", "Very angry", "Frightened"]),
    # 3 - Azioni e contesti
    q("Azioni e Contesti", "Actions and Contexts",
      "Dove si buttano i rifiuti o la carta che non serve?", "Dove si buttano i rifiuti?",
      ["Nel cestino", "Sopra il letto", "Nella tazza"],
      "Where do you throw away garbage?", "Where do you throw away garbage or paper no longer needed?",
      ["In the trash can", "On the bed pillow", "Inside the mug"]),
    q("Azioni e Contesti", "Actions and Contexts",
      "Cosa si indossa sui piedi prima delle scarpe?", "Cosa si indossa sui piedi prima delle scarpe?",
      ["Un paio di calzini", "Un cappello di lana", "Una sciarpa"],
      "Which item is worn on your feet before shoes?", "Which of these clothing items is worn on your feet before putting on shoes?",
      ["A pair of socks", "A wool hat", "A scarf"]),
    # 4 - Igiene personale
    q("Igiene Personale", "Personal Hygiene",
      "Cosa usiamo prima di dormire per i denti?", "Prima di dormire, cosa usiamo per pulire i denti?",
      ["Spazzolino e dentifricio", "Pettine", "Spugna"],
      "What tool do we use to clean our teeth at night?", "Before going to sleep, what tool do we use to clean our teeth?",
      ["Toothbrush & paste", "A hair comb", "A dish sponge"]),
    q("Igiene Personale", "Personal Hygiene",
      "Con le mani sporche di terra, cosa usiamo per lavarle?", "Con le mani sporche di terra, cosa usiamo per lavarle?",
      ["Sapone e acqua", "Un giornale", "Un cuscino"],
      "What should we use to wash dirty hands?", "When our hands are dirty with dirt, what should we use to wash them?",
      ["Hand soap & water", "Newspaper", "Sofa cushion"]),
    # 5 - Trasporti
    q("Trasporti", "Means of Transport",
      "Quale mezzo vola in alto nel cielo tra le nuvole?", "Quale mezzo vola nel cielo?",
      ["Aeroplano", "Bicicletta", "Trattore"],
      "Which transport flies high in the sky?", "Which of these means of transport flies high in the sky?",
      ["An airplane", "A bicycle", "A tractor"]),
    q("Trasporti", "Means of Transport",
      "Quale mezzo viaggia sui binari portando tante persone?", "Quale mezzo viaggia sui binari?",
      ["Un treno", "Uno skateboard", "Un monopattino"],
      "Which vehicle travels on iron tracks?", "Which of these vehicles travels on iron tracks carrying many people?",
      ["A train", "A skateboard", "A scooter"]),
    # 6 - Forme e colori
    q("Forme e Colori", "Shapes and Colors",
      "Quale figura geometrica ha tre lati?", "Quale figura geometrica ha tre lati?",
      ["Triangolo", "Cerchio", "Quadrato"],
      "Which geometric figure has three sides?", "Which of these geometric figures has three sides?",
      ["A triangle", "A circle", "A square"]),
    q("Forme e Colori", "Shapes and Colors",
      "Quale oggetto ha il colore rosso di una fragola?", "Quale oggetto ha il colore rosso di una fragola?",
      ["Un pomodoro rosso", "Una foglia verde", "Una nuvola grigia"],
      "Which object has the bright red color of a strawberry?", "Which of these objects usually has the bright red color of a strawberry?",
      ["A red tomato", "A green leaf", "A gray cloud"]),
    # 7 - La casa
    q("La Casa", "Home Environment",
      "In quale stanza della casa si cucinano i pasti?", "In quale stanza si cucina?",
      ["Cucina", "Camera da letto", "Garage"],
      "In which room are meals prepared?", "In which room of the house are meals prepared and food cooked?",
      ["The kitchen", "The bedroom", "The garage"]),
    q("La Casa", "Home Environment",
      "In quale stanza c'è il letto in cui dormiamo la notte?", "In quale stanza c'è il letto?",
      ["Camera da letto", "Il bagno", "Il giardino"],
      "In which room is the bed where we sleep?", "In which room of the house is the bed where we sleep at night?",
      ["The bedroom", "The bathroom", "The garden"]),
    # 8 - Musica
    q("Musica", "Musical Instruments",
      "Quale strumento si suona soffiando in un bocchino?", "Quale strumento si suona soffiando?",
      ["Flauto", "Tamburo", "Chitarra"],
      "Which instrument is played by blowing into it?", "Which of these instruments is played by blowing into a mouthpiece?",
      ["A flute", "A drum", "An electric guitar"]),
    q("Musica", "Musical Instruments",
      "Quale strumento si suona con delle bacchette?", "Quale strumento si suona con le bacchette?",
      ["Il tamburo o batteria", "Un pianoforte", "Un violino"],
      "Which instrument is played with drumsticks?", "Which of these instruments is played with drumsticks?",
      ["The drum set", "A grand piano", "A violin"]),
    # 9 - Parco giochi
    q("Parco Giochi", "Playground",
      "Al parco, quale gioco permette di scivolare?", "Quale gioco permette di scivolare?",
      ["Scivolo", "Panchina", "Cestino"],
      "Which attraction allows us to slide down?", "At the playground, which attraction allows us to slide down?",
      ["The slide", "A wooden bench", "A garbage can"]),
    q("Parco Giochi", "Playground",
      "Con quale oggetto rotondo si gioca a calcio?", "Con quale oggetto si gioca a calcio?",
      ["Un pallone da calcio", "Un libro", "Un cuscino"],
      "With which round object do we play soccer?", "With which round object do we play soccer by kicking it?",
      ["A soccer ball", "A storybook", "A sofa cushion"]),
    # 10 - Regole sociali
    q("Regole Sociali", "Social Rules",
      "La mattina, quale gesto facciamo per salutare?", "Come salutiamo con gentilezza la mattina?",
      ["Mano che fa ciao", "Pugno chiuso", "Spalle girate"],
      "What gesture do we make to greet someone kindly?", "When we meet a friend in the morning, what gesture do we make to greet them?",
      ["A waving hand", "A closed fist", "Turned shoulders"]),
    q("Regole Sociali", "Social Rules",
      "Se qualcuno ci fa un regalo o ci aiuta, cosa diciamo?", "Cosa diciamo per ringraziare?",
      ["Grazie!", "Cartello di stop", "Faccia imbronciata"],
      "What should we say to thank someone?", "If someone gives us a gift or helps us, what should we say?",
      ["Thank you!", "A red stop sign", "Frowning face"]),
    # 11 - Professioni
    q("Professioni", "Professions",
      "Chi lavora a scuola aiutando a imparare?", "Chi lavora a scuola aiutando a imparare?",
      ["Insegnante", "Cuoco", "Meccanico"],
      "Who works at school and helps children learn?", "Which person works at school and helps children learn new things?",
      ["The teacher", "A cook", "A mechanic"]),
    q("Professioni", "Professions",
      "Se stiamo male, chi indossa il camice bianco e ci visita?", "Chi ci visita col camice bianco?",
      ["Il medico o dottore", "Un giardiniere", "Un autista"],
      "Who wears a white coat and examines us if we are sick?", "If we are sick, which person wears a white coat and examines us?",
      ["The doctor", "A gardener", "A bus driver"]),
]

esercizi = [item[LINGUA] for item in database_esercizi]


def prepara(es):
    """Mescola le opzioni: la risposta giusta cambia posizione a ogni domanda."""
    opz = es["opzioni"][:]
    giusta = opz[es["corretta"]]
    random.shuffle(opz)
    return {**es, "opzioni": opz, "corretta": opz.index(giusta)}


# --- STATO ---
storico_risultati = []
indice = 0
tentativo = 1
es_attuale = prepara(esercizi[0])
pulsanti = []
messaggio_feedback = ""
colore_feedback = BIANCO
blocco_interfaccia = False
tempo_reset = 0
azione_dopo = "avanti"
mostra_report = False
finito = False

btn_report = pygame.Rect(620, 15, 160, 45)
btn_chiudi_report = pygame.Rect(250, 415, 300, 50)


def crea_pulsanti():
    global pulsanti
    pulsanti = [
        PulsanteColorato(40 + i * 250, 160, 220, 160, es_attuale["opzioni"][i], COLORI_OPZIONI[i], i)
        for i in range(3)
    ]


def mostra_domanda(leggi=True):
    dati_monitoraggio["categoria"] = es_attuale["cat"]
    dati_monitoraggio["domanda"] = es_attuale["domanda"]
    crea_pulsanti()
    if leggi:
        parla(es_attuale["audio"])


def ricomincia():
    global indice, tentativo, es_attuale, finito, mostra_report
    indice, tentativo, finito, mostra_report = 0, 1, False, False
    storico_risultati.clear()
    dati_monitoraggio.update(corrette=0, errate=0, risposta_data="-", esito="-", stato="attesa")
    es_attuale = prepara(esercizi[0])
    mostra_domanda()


def disegna_report():
    schermo.fill(SFONDO)
    pygame.draw.rect(schermo, VIOLA_TECNICO, (0, 0, LARGHEZZA, 60))
    titolo = font_domanda.render(MSG["titolo_report"], True, BIANCO)
    schermo.blit(titolo, (20, 20))
    riepilogo = (f"{MSG['corrette']}: {dati_monitoraggio['corrette']}   "
                 f"{MSG['errate']}: {dati_monitoraggio['errate']}")
    schermo.blit(font_feedback.render(riepilogo, True, NERO), (20, 75))

    y = 115
    ultimi = storico_risultati[-11:]
    primo = len(storico_risultati) - len(ultimi) + 1
    for n, r in enumerate(ultimi, start=primo):
        sigla = "OK" if r["corretto"] else "NO"
        riga = tronca(f"{n}. {r['categoria']} - {r['risposta_data']}", font_report, 700)
        schermo.blit(font_report.render(riga, True, NERO), (20, y))
        schermo.blit(font_report.render(sigla, True, VERDE_SUCCESSO if r["corretto"] else ROSSO_ERRORE), (740, y))
        y += 26

    pygame.draw.rect(schermo, BLU_TESTATA, btn_chiudi_report, border_radius=12)
    testo = MSG["ricomincia"] if finito else MSG["chiudi"]
    s = font_opzioni.render(testo, True, BIANCO)
    schermo.blit(s, s.get_rect(center=btn_chiudi_report.center))


def disegna_principale():
    schermo.fill(SFONDO)
    pygame.draw.rect(schermo, BLU_TESTATA, (0, 0, LARGHEZZA, 130))
    schermo.blit(font_categoria.render(es_attuale["cat"], True, BIANCO), (20, 12))
    for i, riga in enumerate(a_capo(es_attuale["domanda"], font_domanda, 580)[:3]):
        schermo.blit(font_domanda.render(riga, True, BIANCO), (20, 42 + i * 30))

    pygame.draw.rect(schermo, VIOLA_TECNICO, btn_report, border_radius=12)
    s = font_opzioni.render(MSG["report"], True, BIANCO)
    schermo.blit(s, s.get_rect(center=btn_report.center))

    for p in pulsanti:
        p.disegna(schermo)

    if messaggio_feedback:
        righe = a_capo(messaggio_feedback, font_feedback, 740)
        y = 350
        for riga in righe:
            s = font_feedback.render(riga, True, colore_feedback)
            schermo.blit(s, s.get_rect(center=(LARGHEZZA // 2, y)))
            y += 34


# --- AVVIO ---
mostra_domanda(leggi=False)
parla(MSG["avvio"])
parla(es_attuale["audio"])

orologio = pygame.time.Clock()
in_esecuzione = True

while in_esecuzione:
    for evento in pygame.event.get():
        if evento.type == pygame.QUIT:
            in_esecuzione = False
        elif evento.type == pygame.KEYDOWN and evento.key == pygame.K_ESCAPE:
            in_esecuzione = False

        elif evento.type == pygame.MOUSEBUTTONDOWN:
            pos = evento.pos

            if mostra_report:
                if btn_chiudi_report.collidepoint(pos):
                    if finito:
                        ricomincia()
                    else:
                        mostra_report = False
            elif btn_report.collidepoint(pos):
                mostra_report = True

            elif not blocco_interfaccia:
                for p in pulsanti:
                    if not p.e_cliccato(pos):
                        continue
                    blocco_interfaccia = True
                    tempo_reset = time.time() + 3.0

                    esito = (p.indice == es_attuale["corretta"])
                    risposta_scelta = es_attuale["opzioni"][p.indice]

                    dati_monitoraggio["risposta_data"] = risposta_scelta
                    dati_monitoraggio["esito"] = MSG["esito_ok"] if esito else MSG["esito_no"]
                    dati_monitoraggio["stato"] = "ok" if esito else "no"
                    dati_monitoraggio["corrette" if esito else "errate"] += 1

                    storico_risultati.append({
                        "categoria": es_attuale["cat"],
                        "domanda": es_attuale["domanda"],
                        "risposta_data": risposta_scelta,
                        "corretto": esito,
                    })

                    avvia_sync_supabase(
                        es_attuale["cat"],
                        es_attuale["domanda"],
                        risposta_scelta,
                        esito,
                    )

                    if esito:
                        messaggio_feedback, colore_feedback = MSG["ok"], VERDE_SUCCESSO
                        azione_dopo = "avanti"
                        invia_arduino(CMD_CORRETTO)
                    else:
                        invia_arduino(CMD_ERRATO)
                        colore_feedback = ROSSO_ERRORE
                        if tentativo >= MAX_TENTATIVI:
                            giusta = es_attuale["opzioni"][es_attuale["corretta"]]
                            messaggio_feedback = MSG["giusta"].format(r=giusta)
                            azione_dopo = "avanti"
                        else:
                            messaggio_feedback = MSG["riprova"]
                            azione_dopo = "ripeti"
                    parla(messaggio_feedback)
                    break

    # Fine pausa di feedback: avanti oppure ripeti la stessa domanda
    if blocco_interfaccia and time.time() >= tempo_reset:
        blocco_interfaccia = False
        messaggio_feedback = ""
        dati_monitoraggio["stato"] = "attesa"
        if azione_dopo == "avanti":
            indice += 1
            tentativo = 1
            if indice >= len(esercizi):
                indice = len(esercizi) - 1
                finito = True
                mostra_report = True
                parla(MSG["fine"])
            else:
                es_attuale = prepara(esercizi[indice])
                mostra_domanda()
        else:
            tentativo += 1
            parla(es_attuale["audio"])

    if mostra_report:
        disegna_report()
    else:
        disegna_principale()

    pygame.display.flip()
    orologio.tick(30)

pygame.quit()
sys.exit()
