# Codex Quotas pour Flipper Zero

Affiche tes quotas Codex sur cinq heures et sur sept jours, le délai avant leur renouvellement et les tâches Codex locales en cours.

## Installation sur Mac

1. Télécharge et décompresse **Codex-Quotas-macOS.zip** depuis la version GitHub.
2. Ouvre **Set Up Codex Quotas.command**. Choisis `usb`, `ble` ou `both` et accepte les installations souhaitées. Si Python manque, installe Python 3.11 ou supérieur depuis Python.org, puis relance l'assistant.
3. Si la connexion à Codex est demandée, connecte-toi avec le compte ChatGPT dont tu veux suivre les quotas.
4. Vérifie la version du micrologiciel dans **Settings → About** sur le Flipper et choisis le FAP correspondant dans le [tableau de compatibilité](README.md#compatibility). Copie-le dans **SD Card → apps → Tools** avec [qFlipper](https://flipper.net/pages/downloads).

**USB.** Quitte qFlipper, ouvre **Codex Quotas** sur le Flipper et connecte le câble de données. Sur le Mac, ouvre **Start Codex Quotas USB.command**.

**Bluetooth.** Quitte qFlipper et la passerelle USB. Ouvre **Codex Quotas BLE** sur le Flipper et sélectionne **Bluetooth**. Sur le Mac, ouvre **Start Codex Quotas Bluetooth.command**, sélectionne ton Flipper et clique sur **Connect**. Saisis le code PIN affiché sur le Flipper si macOS le demande.

Par défaut, les tâches utilisent le libellé **Codex task**. Le lanceur te propose de partager les noms enregistrés des conversations pour la session en cours. Le suivi des tâches utilise les fichiers locaux de Codex. Il ne crée aucun historique de tâches.

Consulte le [guide complet](README.md) pour le dépannage, les mises à jour et la désinstallation.

Projet communautaire dérivé du travail de [MrOlim7](https://github.com/MrOlim7/codex-quotas-flipper). [Licence GPL-3.0](LICENSE).
