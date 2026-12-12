<div align="center">

![Zotero PDF2zh](../favicon@0.5x.svg)

<h2 id="title">Zotero PDF2zh</h2>

[![zotero target version](https://img.shields.io/badge/Zotero-7--11-blue?style=flat-square&logo=zotero&logoColor=CC2936)](https://www.zotero.org/download/)
[![Using Zotero Plugin Template](https://img.shields.io/badge/Using-Zotero%20Plugin%20Template-blue?style=flat-square&logo=github)](https://github.com/windingwind/zotero-plugin-template)
![Downloads release](https://img.shields.io/github/downloads/guaguastandup/zotero-pdf2zh/total?color=yellow)
[![License](https://img.shields.io/github/license/guaguastandup/zotero-pdf2zh)](https://github.com/guaguastandup/zotero-pdf2zh/blob/main/LICENSE)

Usa [PDF2zh](https://github.com/Byaidu/PDFMathTranslate) e [PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) in Zotero per la traduzione di PDF

Versione v4.2.0 | [Vecchia versione v2.4.3](https://github.com/guaguastandup/zotero-pdf2zh/tree/archive/v2.4.3/2.4.3%20version)

**📝 Lingue disponibili:** [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Italiano](README.it.md) | [Français](README.fr.md)

> **Nota:** Questa traduzione è stata generata dall'AI e potrebbe contenere imprecisioni. Per le informazioni più accurate, fare riferimento alla [versione cinese originale](../README.md).

</div>

> Il codice attuale adatta `pdf2zh_next 2.10.2 + BabelDOC 0.8.2` con Python 3.12; la versione pubblicata 4.2.0 usa ancora 0.7.1. Usare Start-Server e l’aggiornamento dell’ambiente gestito. All’avvio, le risorse vengono verificate in background; vengono scaricati solo i file mancanti o danneggiati, senza chiamare API di traduzione. [Dettagli di compatibilità (inglese)](../docs/en/guide/babeldoc-0.8.2.md).

# Come Usare Questo Plugin

Questa guida ti guiderà attraverso l'installazione e la configurazione del plugin Zotero PDF2zh.

❓ Hai bisogno di aiuto?

- Vai alle FAQ: [Domande Frequenti](#domande-frequenti-faq)
- [Chiedi nei GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues)
- [Gruppi QQ attuali](../README.md#community)

# Guida all'Installazione

**Messaggio da copiare nel tuo agente**

> Usa la guida <https://zotero-pdf2zh.github.io/en/guide/agent-install.html> per configurare Zotero PDF2zh. Controlla l’installazione, usa il file Start-Server fornito per il mio sistema e verifica l’indirizzo in Zotero. Aiutami a scegliere il servizio e lascia che inserisca io la chiave API se serve. Aspetta che avvii la traduzione di una pagina, segui il primo download e verifica con me l’allegato ottenuto.

## Passo 1. Installa il plugin ed estrai il Server

1. Installa [Zotero 7–11](https://www.zotero.org/download/). Scarica [il plugin](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi) e [server.zip](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip) dalla stessa versione.
2. In Zotero, apri "Strumenti → Plugin", trascina il file xpi per installare. Riavvia Zotero se necessario.
3. Estrai **l’intero archivio** in una cartella con permessi di scrittura. Apri la cartella che contiene sia `server.py` che `requirements.txt`.

## Passo 2. Avvia il Server locale

Fai doppio clic sul file per il tuo sistema operativo. Il programma di avvio prepara uv, Python 3.12 e le dipendenze del Server. Non occorre installare prima Python o Conda.

- **Windows** → `Start-Server-Windows.cmd`
- **macOS** → `Start-Server-macOS.command`
- **Linux** → `Start-Server-Linux.desktop`

Su Linux, autorizza l’avvio se richiesto. Lascia aperto il terminale mentre traduci. Per avviare il Server dal desktop, crea un collegamento e lascia il file originale nella cartella.

In caso di errore, il programma di avvio riprova a installare i pacchetti usando altri indici PyPI. BabelDOC scarica separatamente i caratteri e i modelli.

<details>
<summary>Opzioni avanzate per l’avvio manuale con uv o Conda</summary>

Se gestisci già il tuo ambiente, usa uno dei metodi seguenti nella cartella estratta. Se usi il programma di avvio, passa al punto successivo.

**[uv](https://docs.astral.sh/uv/)**

```shell
uv run --no-project --python 3.12 --with-requirements requirements.txt server.py
```

**[Conda](https://www.anaconda.com/docs/getting-started/miniconda/install)**

```shell
conda create -n zotero-pdf2zh-server python=3.12 -y
conda activate zotero-pdf2zh-server
python -m pip install -r requirements.txt
python server.py --env_tool=conda
```

### Configurazione Predefinita

**Opzioni predefinite quando avvii con `python server.py`:**
- Gestione ambiente virtuale: Abilitata
- Strumento ambiente: Auto-rilevamento (uv/conda)
- Versione Python: 3.12
- Auto installazione dipendenze: Abilitata
- Controllo automatico aggiornamenti: Abilitato
- Sorgente aggiornamenti: gitee
- Porta: 8890
- Mirror sorgente: USTC

### Parametri Riga di Comando Comuni

| Parametro | Descrizione | Utilizzo |
|-----------|-------------|----------|
| Avvio base | Configurazione predefinita | `python server.py` |
| `--port` | Cambia numero porta | `python server.py --port=9999` |
| `--check_update` | Controllo automatico aggiornamenti | `python server.py --check_update=False` |
| `--update_source` | Selezione sorgente aggiornamenti | `python server.py --update_source="github"` |
| `--enable_mirror` | Accelerazione mirror | `python server.py --enable_mirror=False` |
| `--mirror_source` | Mirror sorgente personalizzato | `python server.py --mirror_source="URL"` |
| `--enable_winexe` | Modalità Windows exe | `python server.py --enable_winexe=True --winexe_path="PATH"` |

> [!TIP]
> - update_source opzioni: `github` / `gitee` (predefinito)
> - mirror_source predefinito: mirror USTC

### Note

- Se usi il metodo uv, dopo l'installazione non spostare la cartella server o rinominarla (influisce sul percorso dell'ambiente virtuale).
- Se usi il metodo conda, l'ambiente virtuale è memorizzato nella directory envs di conda, la cartella server può essere spostata in sicurezza.
- Se il controllo aggiornamenti fallisce all'avvio, puoi cambiare sorgente aggiornamenti in base alla rete: `python server.py --update_source="gitee"` o `python server.py --update_source="github"`

</details>

## Passo 3. Verifica la connessione e traduci un PDF

In Zotero → Impostazioni → PDF2zh, verifica la connessione all’indirizzo mostrato dal Server (di solito `http://127.0.0.1:8890`). Imposta la lingua di origine e quella di destinazione.

Prova `pdf2zh_next` con `siliconflowfree`, che funziona senza chiave API. Per i servizi che la richiedono, aggiungi e attiva la chiave nella configurazione API. Fai clic destro su un breve PDF, scegli **PDF2zh → Translate PDF** e apri la traduzione allegata allo stesso elemento.

[Impostazioni del plugin (in inglese)](https://zotero-pdf2zh.github.io/en/guide/settings-reference.html)

## Motori e servizi

Il motore opzionale [Wenyi](../docs/en/guide/wenyi.md) usa DeepSeek. Prova poche pagine prima di attivare le fasi aggiuntive, che possono aumentare tempi e costi.

**Confronto Motori di Traduzione**

| Caratteristica | PDF2ZH (Legacy) | PDF2ZH Next (Nuovo) |
|----------------|----------------|---------------------|
| **Stato Manutenzione** | ❌ Non più mantenuto attivamente | ✅ Aggiornamenti continui |
| **Velocità Traduzione** | ⚡ Più veloce | Leggermente più lento |
| **Font Personalizzati** | ✅ Supporta font personalizzati | ❌ Non supportato |
| **File Config** | `config.json` | `config.toml` |
| **Modalità Layout Duale** | Solo layout duale base | Supporta modalità Sinistra&Destra / Alto&Basso |
| **Funzione Glossario** | ❌ Non supportato | Estrazione automatica e importazione di un CSV personalizzato |
| **Traduzione Tabelle** | ❌ Non supportato | ✅ Supporta traduzione contenuto tabelle |
| **Compatibilità OCR** | ❌ Non supportato | ✅ Supporta modalità compatibilità OCR e auto-OCR |
| **Rimozione Watermark** | ❌ Non supportato | Da BabelDOC 0.7 la filigrana è disattivata per impostazione predefinita. |
| **Servizi Supportati** | Relativamente meno | Supporta più servizi (incluso siliconflowfree gratuito) |
| **Progetto Upstream** | [Byaidu/PDFMathTranslate](https://github.com/Byaidu/PDFMathTranslate) | [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) |

> [!TIP]
> A meno che tu non abbia bisogno di font personalizzati o richieda la massima velocità, consigliamo di utilizzare il motore **PDF2ZH Next**.

- Configura **qps** e **poolsize** in base al tuo fornitore di servizi
- Font personalizzati per motore pdf2zh

**Servizi di Traduzione**

| Tipo di Servizio | Nome Servizio | Descrizione |
|--------------|--------------|-------------|
| Gratis & No Config | siliconflowfree | pdf2zh_next |
| Gratis & No Config | bing/google | Traduzione automatica ufficiale |
| Servizio compatibile con OpenAI | `openailiked` | Usa la chiave e l’URL di base forniti dal servizio. |
| Chiave API richiesta | `silicon` | SiliconFlow |
| Alta Qualità | deepseek | Buona traduzione, meccanismo cache |
| Alta Qualità | aliyunDashScope | Buoni risultati, bonus nuovi utenti |

## Opzioni di traduzione

In Zotero, clicca con il tasto destro sulla voce/PDF, seleziona l'opzione di traduzione PDF2zh.

Opzioni:
- **Traduci PDF**: Genera PDF tradotto
- **Ritaglia PDF**: Ritaglia e unisci per lettura mobile
- **Confronta PDF**: Originale e traduzione affiancati
- **Ritaglia-Confronta**: Per PDF a doppia colonna

## Aggiornamenti

Aggiorna insieme plugin e Server dalla [pagina delle versioni](https://github.com/guaguastandup/zotero-pdf2zh/releases). Per aggiornare separatamente i pacchetti dei motori gestiti, usa il Python del Server nella cartella estratta.

```shell
python update_packages.py
```

# Domande Frequenti (FAQ)

### Sull'Ambiente Virtuale

**D: Installazione uv/conda fallita, posso saltare l'ambiente virtuale?**

Solo se l’ambiente scelto contiene già le dipendenze del Server e del motore. Python da solo non basta.

```shell
python server.py --enable_venv=False
```

### Sulla Rete

**D: NetworkError quando tento di recuperare risorse?**

Controlla l’indirizzo indicato dal Server. Se sono attivi più Server locali, inserisci l’URL desiderato in Zotero e verifica la connessione. Per un Server remoto indica manualmente l’indirizzo.

**D: La traduzione è bloccata in un certo punto?**

A: Lascia aperta la finestra del server. In modalità gestita, il codice attuale verifica le risorse in background all’avvio. La versione 4.2.0 può attendere la prima traduzione. Su Windows, se i download continuano a fallire, prova un pacchetto `with-assets` compatibile con le tue versioni del motore e di BabelDOC. Usa lo stesso account e la stessa cartella della cache.

### Sull'Ambiente

**D: Routine di inizializzazione DLL fallita?**

A:
- Identifica la DLL e l’architettura di Python, poi consulta la [guida alla diagnosi](https://zotero-pdf2zh.github.io/en/guide/faq/environment.html).

### Sui Servizi Remoti

**D: Posso usare senza configurazione API?**

A: Solo i servizi gratuiti come siliconflowfree o bing/google funzionano senza API.

**D: Troppi token consumati?**

Controlla i consumi nel pannello del fornitore. Glossari e nuovi tentativi possono aumentarli.

### Sulle Funzioni del Plugin

**D: PDF scansionato rilevato, traduzione fallita?**

A: Il plugin non fornisce OCR. Usa altri strumenti per fare prima l'OCR dei tuoi PDF scansionati.

### Sulle Domande

**D: Come risolvere i problemi efficacemente?**

Segnala su [GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues) le versioni del plugin e del Server, il motore, il servizio, i passaggi e l’errore. Prima di condividere registri o schermate, oscura chiavi API, token, percorsi personali e contenuti dei documenti.

# Ringraziamenti

- @Byaidu [PDF2zh](https://github.com/Byaidu/PDFMathTranslate)
- @awwaawwa [PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)
- @windingwind [zotero-plugin-template](https://github.com/windingwind/zotero-plugin-template)
- [Immersive Translate](https://immersivetranslate.com) per sponsorizzare le membership Pro

# Contributori

Grazie a tutti i contributori!

<a href="https://github.com/guaguastandup/zotero-pdf2zh/graphs/contributors"> <img src="https://contrib.rocks/image?repo=guaguastandup/zotero-pdf2zh" /></a>

# Come Supportarmi

💐 Plugin gratuito e open-source, il tuo supporto mi mantiene in attività!

- ☕️ [Buy me a coffee (WeChat/Alipay)](https://github.com/guaguastandup/guaguastandup)
- 🐳 [Afdian](https://afdian.com/a/guaguastandup)
- 🤖 [Invito SiliconFlow](https://cloud.siliconflow.cn/i/WLYnNanQ)

# Star History

[![Star History Chart](https://api.star-history.com/svg?repos=guaguastandup/zotero-pdf2zh&type=Date)](https://www.star-history.com/#guaguastandup/zotero-pdf2zh&Date)
