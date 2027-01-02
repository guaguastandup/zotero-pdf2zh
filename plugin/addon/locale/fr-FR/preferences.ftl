pref-title = Zotero PDF2zh
pref-help = { $name } version { $version } { $time }

pref-config = Configuration de Zotero PDF2zh
pref-config-basic = Paramètres de traduction PDF2zh
pref-serverip = Adresse du serveur
pref-engine = Moteur de traduction
pref-engine-wenyi-note = Wenyi est un moteur expérimental qui utilise DeepSeek. Activez les étapes facultatives selon vos besoins. Pour les documents longs, prévoyez plus de temps et de jetons.
pref-wenyi-pipeline-title = Étapes de traduction de Wenyi
pref-wenyi-service = Service de traduction (DeepSeek uniquement)
pref-wenyi-prompt-genre = Style de traduction
pref-wenyi-prompt-genre-academic =
    .label = Universitaire
pref-wenyi-prompt-genre-literary =
    .label = Littéraire
pref-wenyi-book-understanding = Analyser le document avant la traduction
pref-wenyi-translation-mode = Combiner trois versions
pref-wenyi-polish = Améliorer la rédaction
pref-wenyi-review = Relire le document entier
pref-wenyi-annotation-alignment = Aligner les annotations et les liens
pref-wenyi-bilingual-order = Ordre des textes de gauche à droite
pref-wenyi-target-first =
    .label = Traduction puis original
pref-wenyi-source-first =
    .label = Original puis traduction
pref-service = Service de traduction
pref-threadNum = Nombre de fils de traduction
pref-qps = Requêtes par seconde (QPS)
pref-poolSize = Tâches en parallèle (0 = QPS)
pref-attachment-naming = Titres des pièces jointes
pref-rename = Renommer les pièces jointes traduites dans Zotero
pref-rename-style = Format du titre
pref-rename-style-short =
    .label = Titre court - service - type
pref-rename-style-short-or-prefix =
    .label = Titre court en priorité - service - type
pref-rename-style-prefix =
    .label = Début du titre - année - service - type
pref-rename-style-full =
    .label = Titre complet - service - type
pref-rename-style-custom =
    .label = Modèle personnalisé
pref-rename-example-shortTitle = Ex. LLM Survey-siliconflowfree-mono
pref-rename-example-shortTitleOrPrefix = À défaut de titre court, le nombre de mots ci-dessus s’applique. Ex. { $prefix }-siliconflowfree-mono
pref-rename-example-titlePrefix = Ex. { $prefix }-2024-siliconflowfree-mono
pref-rename-example-fullTitle = Ex. Attention Is All You Need-siliconflowfree-mono
pref-rename-example-custom = Exemple de modèle　{ $example }
pref-rename-prefix-length = Mots à garder
pref-rename-template = Modèle de titre
pref-showProgress = Afficher la progression dans Zotero
pref-skipLastPages = Dernières pages à ignorer

pref-sourceLang = Langue source
pref-targetLang = Langue cible

# pdf1x
pref-babeldoc = Activer BabelDOC (expérimental)
pref-skipSubsetFonts = Conserver les polices entières en cas de rendu incorrect (fichier plus lourd)
pref-fontFile = Charger une police
pref-clear =
    .label = Effacer

# pdf2x
pref-ocr = Forcer le mode de compatibilité OCR (déconseillé)
pref-autoOcr = Activer automatiquement le mode OCR
pref-transFirst = Placer la traduction en premier (à gauche en mode côte à côte)
pref-next-output = Mise en page et fichiers de sortie
pref-prefer-omni-paper = Privilégier OmniPaper pour les articles arXiv avec source LaTeX
pref-next-content = Tableaux, formules et bibliographie
pref-next-glossary = Glossaires
pref-next-scans = Numérisation et OCR
pref-next-advanced = Compatibilité et cache
pref-noWatermark = Sortie sans filigrane (anciens moteurs)
pref-fontFamily = Police
pref-dualMode = Disposition bilingue
pref-pdf1x-config-title = Paramètres de pdf2zh 1.x
pref-pdf2x-config-title = Paramètres de pdf2zh 2.x
pref-dualMode-lr =
    .label = Côte à côte
pref-dualMode-tb =
    .label = Pages alternées
pref-saveGlossary = Enregistrer le glossaire généré
pref-disableGlossary = Désactiver l’extraction des termes
pref-glossary-auto-help = L’extraction automatique est désactivée par défaut. Les glossaires CSV importés restent actifs. Décocher cette case active l’extraction et peut augmenter les appels à l’API et les frais.

pref-glossary-file-choose = Choisir le CSV
pref-glossary-file-template = Modèle
pref-glossary-file-clear = Retirer
pref-glossary-file-help = Remplissez le modèle puis choisissez le CSV. Les termes sont enregistrés dans les paramètres. Si le fichier change, importez-le à nouveau.
pref-noDual = Ne pas créer de PDF bilingue (Dual)
pref-noMono = Ne pas créer de PDF traduit (Mono)
pref-skipClean = Ignorer le nettoyage pour améliorer la compatibilité
pref-disableRichTextTranslate = Désactiver la traduction du texte enrichi
pref-enhanceCompatibility = Compatibilité renforcée (sans nettoyage ni texte enrichi, traduction parfois placée en premier)
pref-translateTableText = Traduire les tableaux (expérimental)
pref-skipReferences = Conserver la bibliographie originale sans modifier les citations (expérimental)
pref-prettierTables = Améliorer la mise en page des tableaux
pref-onlyIncludeTranslatedPage = Ne conserver que les pages traduites en cas de sélection de pages

pref-gen = Fichiers à générer par défaut
pref-open = Ouvrir après création
pref-mono = PDF traduit (Mono)
pref-dual = PDF bilingue (Dual)
pref-mono-cut = Traduction sur une colonne (mobile)
pref-dual-cut = PDF bilingue sur une colonne (mobile)
pref-crop-compare = PDF bilingue côte à côte après découpage
pref-compare = PDF bilingue côte à côte sans découpage

pref-llmapi-services = Configuration des services
pref-llmapi-add = Ajouter
pref-llmapi-remove = Supprimer
pref-llmapi-edit = Modifier
pref-llmapi-activate = Activer
pref-llmapi-totop = Épingler
pref-check-connection = Tester
pref-open-web-dashboard = Suivi web
pref-ignoreCache = Ignorer le cache et renvoyer les requêtes (frais possibles, désactivé par défaut)

pref-mathCompatibility = Compatibilité des formules (racines, variables et fractions, expérimental)

pref-wenyi-book-understanding-description = Cette étape désactivée par défaut consomme plus de jetons et de temps.
pref-wenyi-translation-mode-description = Wenyi compare plusieurs versions et peaufine le résultat. Prévoyez beaucoup plus de temps et de jetons. Désactivé par défaut.
pref-wenyi-polish-description = Améliore la première version par des appels supplémentaires au modèle. Désactivé par défaut.
pref-wenyi-review-description = La relecture peut nécessiter plusieurs passages, surtout pour les longs documents. Désactivé par défaut.
pref-wenyi-annotation-alignment-description = Ajoute une étape pour repositionner les annotations et les liens. Désactivé par défaut.

pref-rename-template-fields = { $title } titre · { $prefix } début du titre · { $short } titre court · { $author } auteur · { $year } année · { $service } service · { $type } type. { $count } garde 5 mots.

pref-configure-service = Configurer l’API
pref-more-outputs = Autres options de sortie
pref-request-settings = Requêtes et traitement
pref-omni-service-config-hint = Vérifiez et activez la configuration du service sélectionné.
pref-service-config-hint = Configurez et activez une clé API si le serveur n’en possède pas.
pref-dual-input-hint = Choisissez une valeur dans la liste à droite ou saisissez un code de langue ou un nom de service à gauche.
pref-next-output-advanced = Options avancées de sortie (garder les valeurs par défaut)
pref-llmapi-title = Configuration des API de modèles
pref-llmapi-desc = Ajoutez vos clés API ici. Double-cliquez sur une ligne pour la modifier, puis activez-la pour utiliser le service.
pref-notice-title = À savoir
pref-notice-server = 🌷 Démarrez le serveur et laissez son terminal ouvert pendant la traduction. Mettez à jour le serveur et l’extension ensemble.
pref-notice-github-label = 🌷 GitHub
pref-notice-gitee-label = 🌷 Gitee
pref-notice-docs-label = 🌷 Documentation
pref-notice-free = 🌷 Cette extension est gratuite et open source. Retrouvez les liens de la communauté sur la page du projet.

pref-ocrConflict = L’OCR forcée suspend les tableaux avancés et le mode mathématique sans modifier vos préférences. La traduction native des tableaux reste disponible.

pref-openai-compatible =
    .label = Compatible OpenAI
pref-load-error = Certains paramètres PDF2zh n’ont pas pu être chargés. Fermez puis rouvrez les paramètres. Si le problème persiste, consultez le rapport d’erreurs dans le menu Aide.

pref-hymt-local =
    .label = Tencent Hy-MT3 (local)
pref-hymt-local-note = La première traduction télécharge environ 1,93 Go dans server/hymt-local/ sur la machine du Server. Les fichiers sont réutilisés. Ni clé API ni Ollama requis. Glossaires CSV acceptés, sans extraction automatique ni bascule vers le cloud.
pref-hybrid-free-note = Ordre : Bilibili, GLM et Hy-MT3 activés, puis Bing. Pour travailler hors ligne, sélectionnez Hy-MT3 seul.
pref-index-translate-note = Expérimental. Le texte extrait est envoyé à Bilibili sans clé ni raisonnement. Essayez 3 à 5 QPS. Si le QPS ou la taille du pool dépasse 5, les deux prennent la plus petite valeur entre 5 et les réglages positifs. À 0, la taille du pool suit le QPS.

pref-opencode-go-note = Expérimental. Go cible les agents de programmation. Vérifiez que votre abonnement autorise la traduction. Clé Go requise, quota consommé.

pref-pool-local =
    .label = Inclure Hy-MT3 en local (téléchargement initial d’environ 1,9 Go)
pref-pool-flash =
    .label = Inclure GLM-4.7-Flash (utilise automatiquement la clé Zhipu active)
pref-hymt-rate-note = QPS par défaut 10. Pour Pool Size, indiquez 0 pour le réglage automatique ou un entier positif pour fixer la limite. Les PDF partagent un modèle. La mémoire et le matériel limitent le parallélisme. Hybrid Free accepte jusqu’à 3 tâches. Le modèle est déchargé après 3 minutes d’inactivité.

pref-changelog = Notes de version et mise à jour du serveur
pref-update-both = La mise à jour de l’extension ne met pas à jour le serveur. Mettez les deux à jour après les traductions.
pref-changes-446 = 4.4.6 · La configuration API présélectionne le service actif et affiche les diagnostics HTTP 422 complets. Menus allégés, recadrage sur une colonne des PDF bilingues, installation TinyTeX renforcée et glisser-déposer sur /paper.
pref-changes-445 = 4.4.5 · Les options de sortie courantes sont regroupées en haut. Configurez directement le service sélectionné. Vos réglages et toutes les fonctionnalités sont conservés.
pref-changes-444 = 4.4.4 · OmniPaper reprend les réglages de nommage, de langue source, de concurrence et de traduction des tableaux. Vous pouvez ignorer les références et confirmer les nouvelles tentatives dans Zotero.
pref-changes-443 = 4.4.3 · OmniPaper peut générer plusieurs formats PDF à la fois. Gérez les limites de requêtes et le cache dans Zotero. Mettez aussi le serveur à jour. Installation des polices TeX et récupération des pièces jointes améliorées.
pref-changes-442 = 4.4.2 · Nouveaux services gratuits et langues supplémentaires. Police chinoise avec empattement par défaut. Amélioration de TeX et du diagnostic Windows.
pref-changes-441 = 4.4.1 · pdf2zh_next peut privilégier OmniPaper pour les articles arXiv avec sources LaTeX. Option désactivée par défaut.
pref-changes-440 = 4.4.0 · OmniPaper ajoute la composition arXiv et les paragraphes bilingues. Mettez aussi à jour le Server.
pref-changes-436 = 4.3.6 · Renforcement du basculement Hybrid Free et des reprises de préchauffage BabelDOC, correction du chevauchement et de la préservation des tableaux, et amélioration de DeepSeek Flash.
pref-changes-435 = 4.3.5 · Correction de la détection de Python sous Windows et amélioration de la gestion mémoire de Hy-MT3 et des contrôles de configuration.
pref-changes-434 = 4.3.4 · Traduction locale avec Hy-MT3 et ajout facultatif de Hy-MT3 et GLM-4.7-Flash à Hybrid Free.
pref-changes-433 = 4.3.3 · Ajout de Hybrid Free et correction des barres de progression répétées sous Windows.
pref-upgrade-guide = Guide de mise à jour
pref-all-releases = Toutes les versions

pref-omni-service = Service de traduction OmniPaper

pref-omni-requests = Requêtes et cache
pref-omni-timeout = Délai (s)
pref-omni-retries = Nouvelles tentatives
pref-omni-rpm = RPM (0 = illimité)
pref-omni-tpm = TPM (0 = illimité)
pref-omni-stream = Réponse en continu
pref-omni-refresh = Voir le cache
pref-omni-clear = Vider la sélection
pref-quick-shortcut-label = Raccourci de configuration rapide
pref-quick-shortcut-reset = Réinitialiser
pref-quick-shortcut-clear = Désactiver
pref-open-quick-config = Ouvrir la configuration rapide
pref-quick-shortcut-note = Raccourci à 2 touches Alt+P par défaut (Option+P sur macOS). Cliquez sur le champ puis appuyez sur une combinaison de touches pour modifier, ou sur Retour arrière / Désactiver.
pref-omni-bilingual =
    .label = Paragraphes bilingues
pref-omni-font = Police chinoise
pref-omni-sans =
    .label = Sans empattement
pref-omni-serif =
    .label = Avec empattement (par défaut)
pref-omni-kai =
    .label = LXGW WenKai
