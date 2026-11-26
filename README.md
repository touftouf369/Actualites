# Brief du Matin

Application Android personnelle : chaque matin vers 8h00, un condensé neutre de l'actualité
(sans politique ni sujets clivants), lisible en moins de 15 minutes, résumé par l'IA Claude
à partir de plusieurs médias aux lignes éditoriales différentes.

## Comment ça marche

| Élément | Rôle |
|---|---|
| `generator/` | Script Python lancé chaque matin : lit les flux RSS, filtre, puis demande à Claude un brief neutre et recoupé |
| `generator/config.json` | Thèmes, sources, sujets exclus, durée de lecture : **modifiable sans toucher au code** |
| `web/` | L'interface du brief (publiée sur GitHub Pages et affichée par l'appli) |
| `web/data/` | Les briefs générés (30 derniers jours, pour le swipe vers la veille) |
| `android/` | L'appli Android : affiche l'interface, envoie la notification à l'heure choisie, propose les mises à jour |
| `.github/workflows/site.yml` | Génère le brief chaque matin et publie le site |
| `.github/workflows/android.yml` | Construit l'APK et le publie dans les « Releases » à chaque modification de l'appli |

Les modifications de l'interface ou du contenu sont visibles dans l'appli **sans la réinstaller**.
Les modifications du code Android produisent une nouvelle version que l'appli propose d'installer.

## Confidentialité

- Aucune donnée personnelle n'est stockée dans ce dépôt.
- La météo utilise la position approximative du téléphone, envoyée uniquement à Open-Meteo (arrondie à ~10 km).
- Les réglages (heure, thèmes masqués, taille du texte) restent sur le téléphone.
- La clé API Claude est un secret GitHub, jamais visible dans le code.
