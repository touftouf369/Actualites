# Routine du matin (tâche Claude planifiée, sans clé API)

Chaque matin, une tâche planifiée de Claude Code exécute ces étapes depuis la racine du dépôt
(`/home/user/actualit-s` ; s'il n'existe pas : `git clone https://github.com/touftouf369/Actualites /home/user/actualit-s`) :

1. `git fetch origin main && git checkout -B ccr-737b19a3-b66v67 origin/main`
2. `pip install -q pydantic` (si nécessaire)
3. `python generator/generate_brief.py --export`
   → écrit la consigne et les articles du jour dans `generator/.work/prompt.md`
4. Lire `generator/.work/prompt.md` et rédiger le brief en respectant **toutes** ses règles
   (neutralité, aucun sujet politique ou clivant, recoupement des sources, « perspective »),
   puis l'enregistrer dans `generator/.work/brief.json`.
5. `python generator/generate_brief.py --import-brief generator/.work/brief.json`
   → écrit `web/data/AAAA-MM-JJ.json`, `latest.json` et `index.json`.
6. Commit de `web/data/` (« Brief du AAAA-MM-JJ ») puis push vers `main` et vers la branche de travail.
   Le push sur `main` déclenche la publication automatique du site (workflow « Brief du matin »).

L'appli Android affiche la notification à l'heure choisie ; si le brief du jour n'est pas encore
publié, elle réessaie toutes les 10 minutes (4 fois).
