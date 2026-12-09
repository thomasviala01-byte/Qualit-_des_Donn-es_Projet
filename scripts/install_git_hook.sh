#!/bin/sh
# Installe le hook pre-commit qui bloque les commits contenant un secret.
set -e
cd "$(dirname "$0")/.."
[ -d .git ] || { echo "Pas de dépôt Git ici (faire 'git init' d'abord)."; exit 1; }
cp scripts/pre-commit .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
echo "Hook pre-commit installé : tout commit contenant un secret sera refusé."
