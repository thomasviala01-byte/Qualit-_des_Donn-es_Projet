Analyse des risques d'une API de données judiciaires : le cas de Judilibre
Introduction

Ce projet étudie les risques liés à l'utilisation d'une API de données judiciaires, en prenant pour cas d'étude Judilibre, l'API de la Cour de cassation qui donne accès aux décisions de justice en open data. Elle est exposée via la plateforme PISTE et renvoie ses réponses au format JSON.

Les décisions de justice sont des textes longs, semi-structurés et pseudonymisés, accompagnés de métadonnées (juridiction, chambre, date, numéro de pourvoi, solution). Ces caractéristiques rendent leur collecte et leur exploitation sensibles : une donnée incomplète, mal formatée ou dupliquée peut fausser une analyse juridique ou statistique.

Parmi les risques classiques d'une chaîne d'intégration de données (pertes et doublons, qualité et format, retards et pannes, faible traçabilité), nous avons retenu deux risques complémentaires :

Format / Qualité de données : champs manquants ou nuls, hétérogénéité des métadonnées, problèmes d'encodage, incohérences de dates, limites de la pseudonymisation.
Perte / Déduplication de données : décisions manquantes lors de la pagination ou de l'export, doublons, gestion des mises à jour et des versions successives d'une même décision.

Ces deux risques sont étroitement liés : une mauvaise qualité des données complique l'identification des doublons, et une collecte incomplète limite toute mesure fiable de la qualité.

L'objectif est de identifier, mesurer et proposer des mesures de réduction de ces risques à partir d'un échantillon de données collectées via l'API (taux de champs vides, taux de doublons, complétude de la collecte).
