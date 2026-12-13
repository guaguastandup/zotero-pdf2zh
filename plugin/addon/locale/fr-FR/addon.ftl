startup-begin = Chargement de l’extension
startup-finish = Extension prête

prefs-title = PDF2zh
prefs-menu-translate = Traduire le PDF
prefs-menu-cut = Découper le PDF
prefs-menu-crop-compare = PDF bilingue après découpage
prefs-menu-compare = PDF bilingue

operation-progress-title = PDF2zh
operation-progress-processing = Préparation de la demande…
operation-progress-submitting = Envoi de « { $fileName } »…
operation-progress-accepted = Demande reçue. { $action } « { $fileName } »
operation-progress-running = { $action } « { $fileName } »{ $suffix }
operation-progress-importing = Importation des pièces jointes de « { $fileName } »…
operation-progress-file-done = « { $fileName } » importé
operation-progress-file-cancelled = « { $fileName } » annulé
operation-progress-file-failed = Échec pour « { $fileName } ». { $message }
operation-progress-waiting = « { $fileName } » en attente
operation-progress-reconnecting = Vérification de la connexion. La tâche est peut-être encore en cours.
operation-progress-summary = { $done } fichiers traités sur { $total }
operation-action-translate = Traduction de
operation-action-crop = Découpage de
operation-action-compare = Création du PDF bilingue pour
operation-action-crop-compare = Création du PDF bilingue découpé pour
operation-batch-progress = { $current }/{ $total } · { $text }
operation-error-translate = Sélectionnez le PDF original ou sa notice.
operation-error-crop = Sélectionnez le PDF original, traduit ou bilingue à découper.
operation-error-compare = Sélectionnez le PDF original ou bilingue pour la comparaison.
operation-error-crop-compare = Sélectionnez le PDF original, bilingue ou bilingue découpé.
operation-error-crop-compare-terminal = Ce PDF est déjà découpé et assemblé. Choisissez l’original ou un PDF bilingue.
operation-error-compare-terminal = Ce PDF est déjà assemblé. Choisissez l’original ou un PDF bilingue.

operation-error-no-selection = Sélectionnez une notice ou un PDF.
operation-error-wenyi-translate-only = Avec Wenyi, choisissez « Traduire le PDF ». Pour le format bilingue, activez cette sortie dans les paramètres de Wenyi.
operation-error-wenyi-key-required = Wenyi nécessite une clé API DeepSeek. Ajoutez une configuration DeepSeek et activez-la dans les paramètres API.
operation-error-unknown = Échec sans message d’erreur. Consultez le journal du serveur.
operation-error-single-file = Échec du traitement de « { $fileName } »

    { $message }
operation-batch-started = Traitement de { $count } fichier(s). Veuillez patienter.
operation-batch-completed =
    { $kind ->
        [cancelled] Réussites { $succeeded } · Échecs { $failed } · Annulations { $cancelled }
        [failed] Échecs { $failed }
        [mixed] Réussites { $succeeded } · Échecs { $failed }
       *[success] Traitement terminé. Réussites { $succeeded }
    }
operation-error-no-output-selected = Sélectionnez au moins un format de sortie PDF dans les paramètres PDF2zh.
operation-error-no-files = Aucun fichier à importer. Consultez la tâche et le dossier de sortie.
operation-error-completed-no-files = Tâche terminée sans fichier. Vérifiez le dossier de sortie avant de relancer la traduction.
operation-table-native-fallback = Ce serveur ne gère pas la mise en page avancée des tableaux. Le mode standard sera utilisé.
operation-error-partial-attachments = { $attached } pièces jointes importées sur { $total }. Cherchez les autres dans le dossier de sortie.
operation-reference-native-fallback = Ce serveur ne peut pas ignorer la bibliographie. Elle sera traduite.

operation-error-no-attachments = Aucune pièce jointe importée. Si les fichiers se trouvent dans le dossier de sortie, ajoutez-les manuellement.
operation-error-no-attachment = Aucune pièce jointe PDF utilisable. Ajoutez un PDF ou sélectionnez-le directement.
operation-error-not-pdf = Format non pris en charge. Choisissez un PDF.
operation-error-source-missing = PDF indisponible sur cet ordinateur. Ouvrez-le dans Zotero pour le télécharger ou rétablissez le lien vers le fichier local.
operation-error-source-read = Lecture du PDF impossible. L’envoi a été annulé. Vérifiez que Zotero peut ouvrir le fichier.

    { $detail }
operation-error-no-task-id = Demande reçue sans identifiant. Vérifiez les tâches avant de réessayer.
operation-error-task-missing = La tâche a disparu du serveur après un possible redémarrage. Pour éviter des frais en double, vérifiez les journaux et les fichiers avant de réessayer.
operation-error-wait-timeout = Délai dépassé. Vérifiez sur le serveur si la tâche est toujours en cours.
operation-error-task-pending = Tâche toujours en cours. Consultez sa progression sur le serveur.
operation-error-flash-server = Ce serveur ne peut pas régler le raisonnement de deepseek-flash. Rien n’a été envoyé. Utilisez un serveur compatible.
operation-error-result-empty = Fichier vide « { $fileName } ». Vérifiez le dossier de sortie.
operation-error-result-invalid = PDF incorrect « { $fileName } ». Essayez de l’ouvrir depuis le dossier de sortie.

    { $detail }
operation-error-import-no-item = Zotero n’a pas créé de pièce jointe.
operation-error-import-file = Importation de « { $fileName } » impossible. Vérifiez vos droits sur la bibliothèque ou ajoutez le fichier manuellement.

    { $detail }
operation-error-detail-truncated = Consultez le journal de débogage de Zotero pour les détails.

server-error-missing-address-title = Adresse du serveur manquante
server-error-missing-address-help = Ouvrez les paramètres PDF2zh et indiquez l’adresse, par exemple http://localhost:8890.
server-error-invalid-address-title = Adresse du serveur incorrecte
server-error-invalid-address-help = L’adresse doit commencer par http:// ou https://, par exemple http://localhost:8890.
server-error-unreachable-title = Serveur PDF2zh inaccessible
server-error-unreachable-help = Vérifiez que le serveur fonctionne, son adresse et votre connexion, puis cliquez sur « Tester ».
server-error-timeout-title = Le serveur tarde à répondre
server-error-timeout-help = Vérifiez que le serveur fonctionne et que le réseau est disponible.
server-error-unexpected-response-title = Réponse du serveur incorrecte
server-error-unexpected-response-help = Vérifiez l’adresse et la compatibilité des versions du serveur et de l’extension.
server-error-access-denied-title = Accès refusé par le serveur
server-error-access-denied-help = Vérifiez les droits du serveur ou du proxy. Pour un serveur partagé, contactez son administrateur.
server-error-file-too-large-title = PDF trop volumineux
server-error-file-too-large-help = Réduisez sa taille ou demandez à l’administrateur de relever la limite.
server-error-file-missing-title = Fichier de sortie introuvable
server-error-file-missing-help = Si le fichier a été déplacé, ajoutez-le manuellement depuis son nouvel emplacement.
server-error-http-title = Échec de la requête (HTTP { $status })
server-error-http-help = Consultez le journal du serveur ou transmettez le message à son administrateur.
server-error-phase-check = Aucun fichier envoyé.
server-error-phase-submit = Envoi non confirmé. Vérifiez les tâches du serveur avant de réessayer.
server-error-phase-poll = Demande envoyée. Après reconnexion, vérifiez la liste des tâches.
server-error-phase-download = Résultat disponible. Vérifiez le dossier de sortie avant de réessayer l’importation.
server-error-phase-rejected = Envoi refusé par le serveur ou le proxy.
server-error-details = Détails　{ $detail }

glossary-no-file = Aucun glossaire
glossary-picker = Choisir un glossaire CSV
glossary-error-format = Choisissez un fichier CSV non vide.
glossary-error-read = Lecture impossible. Sélectionnez un CSV encodé en UTF-8.
glossary-error-size = Taille maximale du glossaire　1 Mio
glossary-error-server = Utilisez un serveur qui accepte les glossaires ou retirez le CSV sélectionné.
operation-error-wenyi-server = Ce serveur ne prend pas en charge Wenyi. Changez de serveur ou de moteur.
glossary-template-saved = Modèle enregistré dans { $path }. Complétez-le et importez-le dans les paramètres.
glossary-template-failed = Enregistrement du modèle impossible. { $error }

custom-service-server-required = Ce serveur ne gère pas les modèles personnalisés. Mettez-le à jour ou choisissez un service intégré.

# Server progress and warnings
stage-start = Démarrage…
stage-queue = En attente. Tâches avant la vôtre　{ $count }
stage-install = Installation du moteur. Cela peut prendre quelques minutes.
stage-repair = Réparation de l’environnement de traduction…
stage-download = Téléchargement des ressources pour la première traduction. La durée dépend du réseau. Laissez la fenêtre du serveur ouverte.
stage-check = Vérification des ressources. Laissez la fenêtre du serveur ouverte.
stage-parse = Analyse de la mise en page du PDF…
stage-glossary = Extraction des termes…
stage-layout = Conversion de la mise en page bilingue…
stage-crop = Découpage des pages…
stage-compare = Assemblage des pages bilingues…
stage-running = Traitement…
warning-saved-key = Aucune clé reçue pour { $service }. Le serveur utilise la clé enregistrée. Des frais sont possibles. Vérifiez les paramètres API.

# Settings dialog
settings-invalidFont = Choisissez une police .ttf, .otf, .woff ou .woff2.
settings-colService = Service
settings-colModel = Modèle
settings-colApiUrl = URL de l’API
settings-colApiKey = Clé API
settings-colActivate = Actif
settings-colExtraData = Paramètres
settings-connectionTitle = Connexion au serveur
settings-checking = Vérification de la connexion…
settings-successLine = ✓ Connexion au serveur { $version } établie
settings-synced = Adresse précédente mise à jour automatiquement　{ $url }

# LLM API editor
editor-windowTitle = Configuration des API
editor-serviceName = Service de traduction
editor-servicePlaceholder = Choisissez ou saisissez un service (ex. deepseek)
editor-deleteCustomService = Supprimer le service
editor-modelName = Modèle
editor-modelPlaceholder = Choisissez ou saisissez un modèle (ex. deepseek-flash)
editor-deleteCustomModel = Supprimer le modèle
editor-apiKey = Clé API
editor-showApiKey = Afficher la clé API
editor-hideApiKey = Masquer la clé API
editor-deleteApiKey = Supprimer la clé enregistrée
editor-baseUrl = URL de base
editor-deleteCustomUrl = Supprimer l’URL
editor-activate = Activer cette configuration et désactiver les autres pour ce service
editor-extraParams = Paramètres supplémentaires
editor-addParam = + Ajouter un paramètre
editor-zhipuFree = GLM-4.7-Flash est gratuit. Saisissez votre clé API BigModel, activez et enregistrez. Les autres modèles peuvent être payants.
editor-getApiKey = Obtenir une clé API BigModel
editor-customServiceChoice = Personnalisé (saisir un nom)
editor-customServiceHint = Donnez un nom au service compatible OpenAI, puis saisissez le modèle, la clé API et l’URL de base. Les paramètres suivent le format OpenAI.
editor-modelList = Modèles pris en charge
editor-cancel = Annuler
editor-save = Enregistrer
editor-editTitle = Modifier la configuration de l’API
editor-addTitle = Ajouter une configuration d’API
editor-parameterName = Nom
editor-parameterValue = Valeur
editor-selectPlaceholder = Choisir…
editor-openModelList = Voir les modèles
editor-deleteRecord = Supprimer cette entrée
editor-cannotDelete = Suppression impossible
editor-confirmDeleteService = Supprimer l’historique du service { $value } ?
editor-deepseekThinkingModeTitle = Raisonnement (désactivé pour limiter les coûts)
editor-deepseekReasoningEffortTitle = Effort de raisonnement (si activé)
editor-deprecatedDeepSeekModel = Choisissez un modèle DeepSeek V4 comme deepseek-flash. Les anciens noms deepseek-chat et deepseek-reasoner ne sont plus acceptés.
editor-deepseekNonFlashSpellingAlert = Raisonnement non confirmé. Vérifiez le nom, par exemple deepseek-flash ou deepseek-v4-flash.
editor-deepseekThinkingCompatWarning = Le serveur pourrait activer le raisonnement de deepseek-flash, avec des frais supplémentaires. Choisissez OK pour enregistrer deepseek-v4-flash ou Annuler pour revenir.
editor-extraFieldsHint = Choisissez ou saisissez un paramètre. Laissez vide pour garder les valeurs par défaut. Champs disponibles　{ $value }.
editor-customServiceModelRequired = Indiquez le nom du modèle.
editor-customServiceUrlInvalid = L’URL doit commencer par http:// ou https://. Saisissez la clé dans le champ dédié.
editor-extraFieldsHintEmpty = Aucun champ prédéfini. Saisissez vos paramètres si nécessaire.
editor-extraFieldUnset = Par défaut
editor-selectExtraField = Choisir un champ…
editor-customExtraField = Personnalisé…
editor-fetchModels = Charger les modèles
editor-fetching = Chargement des modèles…
editor-fetched = { $value } modèles chargés. Les valeurs par défaut restent disponibles.
editor-noModels = Aucun modèle trouvé
editor-baseUrlRequired = Indiquez l’URL de base
editor-apiKeyRequired = Clé API requise
editor-modelRequired = Choisissez ou saisissez un modèle
editor-failed = Échec du chargement. { $value }
editor-testConn = Tester la connexion
editor-testingConn = Test de connexion…
editor-testOk = ✓ Connexion établie ({ $value } ms)
editor-testOkTrailingWarning = ✓ Connexion établie ({ $value } ms). Retirez /chat/completions de l’URL.
editor-testSkipped = Enregistrez et vérifiez en traduisant une page
editor-testAuthFailed = Échec de l’authentification (401). Vérifiez la clé API et le service.
editor-testQuotaFailed = Crédit ou quota insuffisant (402). Vérifiez votre compte.
editor-testRateLimit = Limite atteinte (429). Vérifiez le quota ou réduisez les QPS.
editor-testModelNotFound = Modèle { $value } indisponible. Vérifiez le nom et les autorisations.
editor-testOllamaMissingModel = Ollama est actif. Installez le modèle avec ollama pull { $value }
editor-testOllamaOffline = Vérifiez qu’Ollama utilise le bon port.
editor-testHtmlEndpoint = L’URL renvoie une page web. Saisissez l’URL de l’API, qui se termine souvent par /v1.
editor-testInvalidUrl = L’URL doit commencer par http:// ou https://
editor-testNetworkFailed = Test échoué. Enregistrement possible. { $value }
editor-testAdvisoryHint = Vous pouvez enregistrer même en cas d’échec.
editor-legacyModel = { $value } remplacé par deepseek-v4-flash. Le raisonnement reste désactivé sauf réglage existant.
editor-unsupported = Ce service ne fournit peut-être pas de liste. Les modèles par défaut restent disponibles.
editor-disabled = Désactivé
editor-enabled = Activé
editor-low = Faible
editor-high = Élevé
editor-max = Maximum
editor-timeout = Délai (secondes)
editor-temperature = Température
editor-reasoning = Effort de raisonnement (none selon le modèle)
editor-json = Mode JSON (désactivé par défaut)
editor-sendTemperature = Envoyer la température
editor-sendReasoning = Envoyer l’effort de raisonnement
editor-maxTokens = Nombre maximal de jetons prédits
editor-apiVersion = Version de l’API
editor-thinking = Activer le raisonnement
editor-sendThinking = Envoyer le paramètre de raisonnement
editor-thinkingMode = Mode de raisonnement
editor-thinkingEffort = Effort de raisonnement
editor-domain = Domaine

# Translation errors
engine-ASSET_PREPARATION_FAILED-title = Les ressources de traduction ne sont pas prêtes.
engine-ASSET_PREPARATION_FAILED-hint = Réessayez plus tard. Si le problème persiste, vérifiez le téléchargement dans le journal de la tâche.
engine-PDF_UNREADABLE_TEXT-title = Impossible d’extraire le texte du PDF.
engine-PDF_UNREADABLE_TEXT-hint = Choisissez un PDF dont le texte est sélectionnable ou appliquez d’abord une OCR.
engine-PDF_ALREADY_TRANSLATED-title = Ce PDF provient déjà d’une traduction.
engine-PDF_ALREADY_TRANSLATED-hint = Sélectionnez le PDF original dans Zotero.
engine-PDF_ENCRYPTED_OR_CORRUPTED-title = Le PDF est protégé ou endommagé.
engine-PDF_ENCRYPTED_OR_CORRUPTED-hint = Vérifiez le mot de passe ou téléchargez à nouveau le PDF complet.
engine-BITSTRING_INCOMPATIBLE-title = Le moteur ne peut pas charger bitstring.
engine-BITSTRING_INCOMPATIBLE-hint = Dans le dossier du serveur, lancez python manage_packages.py doctor.
engine-API_QUOTA_EXCEEDED-title = Crédit ou quota gratuit épuisé.
engine-API_QUOTA_EXCEEDED-hint = Vérifiez votre compte ou choisissez un autre service.
engine-API_RATE_LIMIT-title = Requêtes limitées par le service (HTTP 429).
engine-API_RATE_LIMIT-hint = Vérifiez votre quota, puis réduisez les QPS ou le nombre de tâches simultanées.
engine-API_KEY_MISSING-title = Le moteur n’a reçu aucune clé API.
engine-API_KEY_MISSING-hint = Dans les paramètres PDF2zh, ajoutez et activez la clé du service choisi. Pour une API compatible OpenAI, utilisez la clé du fournisseur réel.
engine-API_CONFIG_MISSING-title = La configuration du service est incomplète.
engine-API_CONFIG_MISSING-hint = Vérifiez la clé API et l’URL puis activez la configuration correspondante.
engine-API_AUTH_FAILED-title = Échec de l’authentification auprès du service.
engine-API_AUTH_FAILED-hint = Vérifiez le fournisseur, la clé API et les droits d’accès au modèle.
engine-API_MODEL_NOT_FOUND-title = Le modèle est introuvable ou son accès est refusé.
engine-API_MODEL_NOT_FOUND-hint = Vérifiez son nom dans les paramètres API puis testez la connexion.
engine-API_ENDPOINT_INVALID-title = L’adresse de l’API est invalide ou renvoie une page web.
engine-API_ENDPOINT_INVALID-hint = Saisissez l’URL de base de l’API, souvent terminée par /v1, sans /chat/completions.
engine-API_CONTENT_FILTERED-title = Le service a refusé certains passages du document.
engine-API_CONTENT_FILTERED-hint = Vérifiez les passages concernés et les conditions du service.
engine-LOCAL_SERVICE_UNREACHABLE-title = Impossible de joindre le modèle local.
engine-LOCAL_SERVICE_UNREACHABLE-hint = Vérifiez que le service local fonctionne sur le port indiqué dans l’URL de base.
engine-NETWORK_CONNECTION_FAILED-title = Connexion au service ou téléchargement interrompu.
engine-NETWORK_CONNECTION_FAILED-hint = Vérifiez le réseau, le proxy et les paramètres SSL.
engine-DISK_OR_FILE_LOCKED-title = Écriture du fichier de sortie impossible.
engine-DISK_OR_FILE_LOCKED-hint = Fermez le fichier dans les autres logiciels et vérifiez l’espace libre.
engine-PDF_RESOURCE_LIMIT-title = La complexité du PDF dépasse les limites du moteur.
engine-PDF_RESOURCE_LIMIT-hint = Réexportez le PDF ou divisez-le en fichiers plus courts.
engine-ENGINE_SUBPROCESS_CRASHED-title = Le moteur s’est arrêté ou la communication a été interrompue.
engine-ENGINE_SUBPROCESS_CRASHED-hint = Vérifiez la mémoire disponible et le journal de la tâche.
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-title = Le SDK Tencent Cloud est incompatible avec l’ancien moteur pdf2zh.
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-hint = Dans le dossier du serveur, lancez python manage_packages.py doctor.
engine-detail = Détails techniques
engine-fingerprint = Identifiant d’erreur
engine-exit = Le moteur s’est arrêté. Ouvrez le diagnostic et copiez le journal de la tâche.
engine-unknown = Échec de la traduction. Consultez le journal de la tâche ou copiez l’erreur.
dialog-close = Fermer
dialog-copy = Copier l’erreur
dialog-open = Journaux et diagnostic

stage-translating = Traduction { $current }/{ $total }
progress-details = Détails
progress-collapse = Masquer
progress-monitor = Suivi web
progress-cancel = Annuler ce fichier
progress-cancelling = Annulation en attente…
progress-too-late = Enregistrement en cours ou terminé. Annulation impossible.
progress-cancel-error = Annulation non confirmée. Consultez le suivi web.
progress-elapsed = Durée { $time }
progress-wait = En attente du moteur
effect-references = Bibliographie
effect-tables = Tableaux avancés
effect-math = Mathématiques
effect-references-applied = { $count } fragments conservés
effect-tables-applied = { $count } cellules sélectionnées, { $preserved } tableaux conservés
effect-math-applied = { $count } segments protégés, { $rules } traits ajustés, { $fonts } motifs de police ajoutés
effect-none = Aucun contenu correspondant
effect-native = Traitement natif
effect-ocr = OCR ou scan détecté, option suspendue
effect-fuse = Doute sur la détection, traduction normale
effect-rotated = Page tournée ou rognée, traduction normale
effect-unknown = Aucun détail du moteur
stage-output = Préparation des fichiers traduits…
