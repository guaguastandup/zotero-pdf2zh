<div align="center">

![Zotero PDF2zh](../favicon@0.5x.svg)

<h2 id="title">Zotero PDF2zh</h2>

[![zotero target version](https://img.shields.io/badge/Zotero-7--11-blue?style=flat-square&logo=zotero&logoColor=CC2936)](https://www.zotero.org/download/)
[![Using Zotero Plugin Template](https://img.shields.io/badge/Using-Zotero%20Plugin%20Template-blue?style=flat-square&logo=github)](https://github.com/windingwind/zotero-plugin-template)
![Downloads release](https://img.shields.io/github/downloads/guaguastandup/zotero-pdf2zh/total?color=yellow)
[![License](https://img.shields.io/github/license/guaguastandup/zotero-pdf2zh)](https://github.com/guaguastandup/zotero-pdf2zh/blob/main/LICENSE)

Utilisez [PDF2zh](https://github.com/Byaidu/PDFMathTranslate) et [PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) dans Zotero pour la traduction de PDF

Version v4.3.0 | [Ancienne version v2.4.3](https://github.com/guaguastandup/zotero-pdf2zh/tree/archive/v2.4.3/2.4.3%20version)

**📝 Langues disponibles:** [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Italiano](README.it.md) | [Français](README.fr.md)

> **Note:** Cette traduction a été générée par l'IA et peut contenir des imprécisions. Pour les informations les plus précises, veuillez vous référer à la [version chinoise originale](../README.md).

</div>

> La version 4.3.0 prend en charge `pdf2zh_next 2.10.2 + BabelDOC 0.8.2` sous Python 3.12. La version 4.2.0 utilise BabelDOC 0.7.1. Utilisez Start-Server et la mise à jour de l’environnement géré. Au démarrage, les ressources sont vérifiées en arrière-plan ; seuls les fichiers absents ou endommagés sont téléchargés, sans appel à une API de traduction. [Détails de compatibilité (anglais)](../docs/en/guide/babeldoc-0.8.2.md).

# Comment Utiliser Ce Plugin

Ce guide vous accompagnera dans l'installation et la configuration du plugin Zotero PDF2zh.

❓ Besoin d'aide ?

- Allez aux FAQ : [Questions Fréquentes](#questions-fréquentes-faq)
- [Posez des questions dans les GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues)
- [Groupes QQ actuels](../README.md#community)

# Guide d'Installation

**Message à copier dans votre agent**

> Suis le guide <https://zotero-pdf2zh.github.io/en/guide/agent-install.html> pour configurer Zotero PDF2zh. Vérifie mon installation, utilise le lanceur Start-Server fourni pour mon système et contrôle l’adresse dans Zotero. Aide-moi à choisir le service et laisse-moi saisir ma clé API si nécessaire. Attends que je lance la traduction d’une page, suis le téléchargement initial et vérifie avec moi la pièce jointe obtenue.

## Étape 1. Installer l’extension et extraire le serveur

1. Installez [Zotero 7 à 11](https://www.zotero.org/download/). Téléchargez [l’extension](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi) et [server.zip](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip) de la même version.
2. Dans Zotero, ouvrez "Outils → Plugins", faites glisser le fichier xpi pour installer. Redémarrez Zotero si nécessaire.
3. Décompressez **toute l’archive** dans un dossier où vous pouvez écrire. Ouvrez celui qui contient à la fois `server.py` et `requirements.txt`.

## Étape 2. Démarrer le serveur local

Double-cliquez sur le fichier correspondant à votre système. Le lanceur prépare uv, Python 3.12 et les dépendances du serveur. Vous pouvez démarrer sans installer Python ou Conda au préalable.

- **Windows** → `Start-Server-Windows.cmd`
- **macOS** → `Start-Server-macOS.command`
- **Linux** → `Start-Server-Linux.desktop`

Sous Linux, autorisez le lancement si nécessaire. Laissez le terminal ouvert pendant la traduction. Pour démarrer depuis le bureau, créez un raccourci et laissez le fichier d’origine dans son dossier.

Si l’installation des paquets échoue, le lanceur essaie d’autres index PyPI. BabelDOC télécharge séparément ses polices et modèles.

<details>
<summary>Options avancées pour un lancement manuel avec uv ou Conda</summary>

Si vous gérez déjà votre environnement, utilisez l’une des méthodes suivantes dans le dossier décompressé. Si vous utilisez le lanceur, passez à l’étape suivante.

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

### Configuration Par Défaut

**Options par défaut lors du démarrage avec `python server.py` :**
- Gestion de l'environnement virtuel : Activée
- Outil d'environnement : Auto-détection (uv/conda)
- Version Python : 3.12
- Installation automatique des dépendances : Activée
- Vérification automatique des mises à jour : Activée
- Source de mise à jour : gitee
- Port : 8890
- Source mirror : USTC

### Paramètres de Ligne de Commande Courants

| Paramètre | Description | Utilisation |
|-----------|-------------|----------|
| Démarrage de base | Configuration par défaut | `python server.py` |
| `--port` | Changer le numéro de port | `python server.py --port=9999` |
| `--check_update` | Vérification auto des mises à jour | `python server.py --check_update=False` |
| `--update_source` | Sélection de la source de mise à jour | `python server.py --update_source="github"` |
| `--enable_mirror` | Accélération miroir | `python server.py --enable_mirror=False` |
| `--mirror_source` | Source miroir personnalisée | `python server.py --mirror_source="URL"` |
| `--enable_winexe` | Mode Windows exe | `python server.py --enable_winexe=True --winexe_path="PATH"` |

> [!TIP]
> - update_source options : `github` / `gitee` (par défaut)
> - mirror_source par défaut : miroir USTC

### Remarques

- Si vous utilisez la méthode uv, après l'installation ne déplacez pas le dossier server et ne le renommez pas (cela affecte le chemin de l'environnement virtuel).
- Si vous utilisez la méthode conda, l'environnement virtuel est stocké dans le dossier envs de conda, le dossier server peut être déplacé en toute sécurité.
- Si la vérification des mises à jour échoue au démarrage, vous pouvez changer la source de mise à jour en fonction du réseau : `python server.py --update_source="gitee"` ou `python server.py --update_source="github"`

</details>

## Étape 3. Vérifier la connexion et traduire un PDF

Dans Zotero → Paramètres → PDF2zh, testez la connexion à l’adresse indiquée par le serveur (généralement `http://127.0.0.1:8890`). Sélectionnez les langues source et cible.

Essayez `pdf2zh_next` avec `siliconflowfree`, sans clé API. Si votre prestataire exige une clé, ajoutez-la et activez-la dans la configuration des API. Faites un clic droit sur un petit PDF et choisissez **PDF2zh → Traduire le PDF**. Ouvrez la traduction jointe à la même référence.

[Paramètres de l’extension (anglais)](https://zotero-pdf2zh.github.io/en/guide/settings-reference.html)

## Moteurs et services

Le moteur facultatif [Wenyi](../docs/en/guide/wenyi.md) utilise DeepSeek. Testez quelques pages avant d’activer les étapes supplémentaires qui augmentent la durée et le coût.

**Comparaison des Moteurs de Traduction**

| Caractéristique | PDF2ZH (Ancien) | PDF2ZH Next (Nouveau) |
|----------------|----------------|-----------------------|
| **Statut Maintenance** | ❌ Plus activement maintenu | ✅ Mises à jour continues |
| **Vitesse Traduction** | ⚡ Plus rapide | Légèrement plus lent |
| **Polices Personnalisées** | ✅ Supporte les polices personnalisées | ❌ Non supporté |
| **Fichier Config** | `config.json` | `config.toml` |
| **Modes Layout Double** | Uniquement layout double basique | Supporte modes Gauche&Droite / Haut&Bas |
| **Fonction Glossaire** | ❌ Non supporté | Extraction automatique et import d’un fichier CSV personnalisé |
| **Traduction Tableaux** | ❌ Non supporté | ✅ Supporte la traduction du contenu des tableaux |
| **Compatibilité OCR** | ❌ Non supporté | ✅ Supporte mode compatibilité OCR et auto-OCR |
| **Suppression Watermark** | ❌ Non supporté | Depuis BabelDOC 0.7, le filigrane est désactivé par défaut. |
| **Services Supportés** | Relativement moins | Supporte plus de services (inclus siliconflowfree gratuit) |
| **Projet Amont** | [Byaidu/PDFMathTranslate](https://github.com/Byaidu/PDFMathTranslate) | [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) |

> [!TIP]
> Sauf si vous avez besoin de polices personnalisées ou exigez une vitesse maximale, nous recommandons d'utiliser le moteur **PDF2ZH Next**.

- Configurez **qps** et **poolsize** selon votre fournisseur de services
- Polices personnalisées pour le moteur pdf2zh

**Services de Traduction**

| Type de Service | Nom du Service | Description |
|--------------|--------------|-------------|
| Gratuit & Pas de Config | siliconflowfree | pdf2zh_next |
| Gratuit & Pas de Config | bing/google | Traduction automatique officielle |
| Service compatible OpenAI | `openailiked` | Utilisez la clé et l’URL de base fournies par votre prestataire. |
| Clé API requise | `silicon` | SiliconFlow |
| Haute Qualité | deepseek | Bonne traduction, mécanisme de cache |
| Haute Qualité | aliyunDashScope | Bons résultats, bonus nouveaux utilisateurs |

## Options de traduction

Dans Zotero, faites un clic droit sur l'entrée/PDF, sélectionnez l'option de traduction PDF2zh.

Options :
- **Traduire PDF** : Génère un PDF traduit
- **Rogner PDF** : Rogne et assemble pour la lecture mobile
- **Comparer PDF** : Original et traduction côte à côte
- **Rogner-Comparer** : Pour les PDF à double colonne

## Mises à jour

Mettez à jour ensemble l’extension et le serveur depuis la [page des versions](https://github.com/guaguastandup/zotero-pdf2zh/releases). Pour mettre à jour séparément les paquets des moteurs gérés, utilisez le Python du serveur dans le dossier décompressé.

```shell
python update_packages.py
```

# Questions Fréquentes (FAQ)

### À Propos de l'Environnement Virtuel

**Q : Installation uv/conda échouée, puis-je sauter l'environnement virtuel ?**

Uniquement si l’environnement choisi contient déjà les dépendances du serveur et du moteur. Python seul ne suffit pas.

```shell
python server.py --enable_venv=False
```

### À Propos du Réseau

**Q : NetworkError lors de la tentative de récupération de ressources ?**

Vérifiez l’adresse indiquée par le serveur. Si plusieurs serveurs locaux fonctionnent, saisissez l’URL souhaitée dans Zotero et testez la connexion. Pour un serveur distant, renseignez son adresse manuellement.

**Q : La traduction est bloquée à un certain point ?**

R : Gardez la fenêtre du serveur ouverte. En mode géré, la version 4.3.0 vérifie les ressources en arrière-plan dès le démarrage. La version 4.2.0 peut attendre la première traduction. Sous Windows, si le téléchargement échoue à plusieurs reprises, essayez un paquet `with-assets` adapté à vos versions du moteur et de BabelDOC. Utilisez le même compte et le même dossier de cache.

### À Propos de l'Environnement

**Q : Routine d'initialisation DLL échouée ?**

R :
- Identifiez la DLL et l’architecture de Python, puis consultez le [guide de dépannage](https://zotero-pdf2zh.github.io/en/guide/faq/environment.html).

### À Propos des Services Distants

**Q : Puis-je utiliser sans configuration API ?**

R : Seuls les services gratuits comme siliconflowfree ou bing/google fonctionnent sans API.

**Q : Trop de tokens consommés ?**

Vérifiez la consommation réelle auprès du fournisseur. Le glossaire et les nouvelles tentatives peuvent l’augmenter.

### À Propos des Fonctions du Plugin

**Q : PDF scanné détecté, traduction échouée ?**

R : Le plugin ne fournit pas d'OCR. Utilisez d'autres outils pour faire d'abord l'OCR de vos PDF scannés.

### À Propos des Questions

**Q : Comment résoudre les problèmes efficacement ?**

Indiquez les versions de l’extension et du serveur, le moteur, le service, les étapes et le message d’erreur sur [GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues). Avant de partager des journaux ou captures d’écran, masquez les clés API, jetons, chemins personnels et le contenu des documents.

# Remerciements

- @Byaidu [PDF2zh](https://github.com/Byaidu/PDFMathTranslate)
- @awwaawwa [PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)
- @windingwind [zotero-plugin-template](https://github.com/windingwind/zotero-plugin-template)
- [Immersive Translate](https://immersivetranslate.com) pour sponsoriser les memberships Pro

# Contributeurs

Merci à tous les contributeurs !

<a href="https://github.com/guaguastandup/zotero-pdf2zh/graphs/contributors"> <img src="https://contrib.rocks/image?repo=guaguastandup/zotero-pdf2zh" /></a>

# Comment Me Soutenir

💐 Plugin gratuit et open-source, votre soutien me maintient en activité !

- ☕️ [Buy me a coffee (WeChat/Alipay)](https://github.com/guaguastandup/guaguastandup)
- 🐳 [Afdian](https://afdian.com/a/guaguastandup)
- 🤖 [Invitation SiliconFlow](https://cloud.siliconflow.cn/i/WLYnNanQ)

# Star History

[![Star History Chart](https://api.star-history.com/svg?repos=guaguastandup/zotero-pdf2zh&type=Date)](https://www.star-history.com/#guaguastandup/zotero-pdf2zh&Date)
