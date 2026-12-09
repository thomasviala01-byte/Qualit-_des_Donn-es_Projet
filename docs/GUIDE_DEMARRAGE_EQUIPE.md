# Guide de démarrage — membres du groupe

## 1. Récupérer le projet

Cloner le dépôt GitHub ou télécharger l'archive, puis ouvrir le dossier `judilibre-pipeline` dans VS Code. Les commandes ci-dessous sont à exécuter dans le terminal PowerShell, depuis la racine du projet.

## 2. Préparer Python

Vérifier que Python est disponible :

```powershell
py --version
```

Créer et activer un environnement virtuel :

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Installer les dépendances de base :

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Si PowerShell bloque l'activation, il est possible de lancer directement les commandes avec `.venv\Scripts\python.exe` sans activer l'environnement.

## 3. Configurer les variables locales

Copier `.env.example` vers un fichier nommé exactement `.env`, à la racine du projet. Compléter uniquement les paramètres nécessaires à son usage. Pour un lancement en mode démonstration, utiliser le mode mock prévu par le projet. Pour tester l'API Sandbox, chaque membre doit utiliser ses propres identifiants PISTE dans son fichier `.env` local.

**Ne jamais transmettre le fichier `.env`, publier ses valeurs sur GitHub ou les coller dans un message.** Le fichier `.env.example` sert de modèle et doit rester sans secret réel.

## 4. Lancer une démonstration sans l'API

Le mode de démonstration utilise les jeux de données fournis avec le projet. Exemple de lancement :

```powershell
python run_pipeline.py --reset --no-mail
```

Pour tester les scénarios documentés :

```powershell
python run_pipeline.py --reset --no-mail --scenario doublons
python run_pipeline.py --reset --no-mail --scenario format_invalide
python run_pipeline.py --reset --no-mail --scenario mixte
```

Attention : `--reset` réinitialise les données de travail du projet. Ne l'utiliser que dans un environnement de test, après avoir vérifié que les données présentes peuvent être supprimées.

## 5. Tester avec l'API Sandbox

Configurer le mode API et les identifiants PISTE Sandbox dans `.env`, puis lancer :

```powershell
python run_pipeline.py --mode api --no-mail
```

Le fonctionnement réel dépend de l'accès PISTE, des droits accordés à l'application, de la configuration et de la disponibilité de l'API. Commencer sans envoi de mail.

## 6. Lancer les tests et les contrôles

```powershell
pytest
python scripts/scan_secrets.py
```

Le résultat des tests doit être lu dans le terminal. Un scan de secrets ne garantit pas une protection absolue : il complète les bonnes pratiques, le `.gitignore` et la vérification humaine avant chaque publication.

## 7. Avant de pousser sur GitHub

```powershell
git status
```

Vérifier qu'aucun `.env`, jeton, mot de passe ou fichier contenant des données confidentielles n'apparaît dans les fichiers à committer. Ne pas ajouter les données réelles ou les fichiers de quarantaine au dépôt sans validation du groupe.

## 8. En cas de problème

- Vérifier que le terminal est placé dans le dossier contenant `run_pipeline.py`.
- Vérifier que l'environnement virtuel est activé et que les dépendances sont installées.
- Relire le message d'erreur complet avant de modifier le code.
- Consulter `README.md`, `docs/GUIDE_LECTURE_CODE.md` et `docs/NOTE_FONCTIONNEMENT.md`.
- Ne pas modifier plusieurs fichiers à la fois pour corriger une erreur : isoler le problème et relancer les tests.
