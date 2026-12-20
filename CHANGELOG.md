# Journal des versions — SYSGEST-SCOL

Chaque version livrée aux testeurs ou aux établissements est notée ici : date, contenu,
vérifications faites avant la livraison. Le numéro figure en bas du menu latéral.

## 1.3.0 — 20/12/2026

Un seul enseignant par classe, comme au cours primaire :

- L'enseignant se choisit une fois, sur la classe ou sur sa fiche ; il a toutes les matières, les notes et
  l'emploi du temps de la classe. Un deuxième enseignant est refusé.
- Changer l'enseignant met à jour l'année en cours ; les années passées gardent celui de l'époque.
- **Ajouter toutes les matières** (Matières & coefficients) : remplit une classe en un clic.
- Bulletin : l'enseignant est écrit une seule fois, en tête.
- Mise en route : nouvelle étape « Donner un enseignant à chaque classe ».

Vérifications : 399 tests automatiques réussis, dont une année scolaire complète (6 classes, 6 enseignants) ;
auto-contrôle de l'exécutable réussi.

## 1.2.0 — 20/12/2026

Notes et bulletins sur 10 :

- Moyennes par matière, moyennes générales, bulletins, fiche élève et récapitulatif de classe sont **sur 10**.
- Une nouvelle évaluation est proposée sur 10 ; un autre barème (/20, /40…) reste possible et est converti.
- Les notes déjà saisies sur 20 ne sont pas modifiées : elles sont converties au calcul (16/20 compte 8/10).
- Appréciations automatiques : 8 Excellent, 7 Très bon, 6 Bon, 5 Assez bien, 4 Insuffisant, moins de 4 Très insuffisant.
- Base v2 → v3 (copie de sécurité automatique) : les bulletins déjà archivés gardent leur moyenne sur 20.

Vérifications : 393 tests automatiques réussis ; conversion essayée sur une copie d'une base réelle ;
auto-contrôle de l'exécutable réussi.

## 1.1.0 — 20/12/2026

Adaptation à l'école primaire :

- **Classes** : une base neuve contient CP1, CP2, CE1, CE2, CM1 et CM2. Toute autre classe peut être ajoutée
  (CP1 B, Grande section, 6ème…) ; la « série » devient la « section » (A, B…).
- **Passer au primaire** (Classes & années → Classes) : pour une base créée avec les classes de lycée, crée les
  classes et matières manquantes et retire des listes les anciennes. Rien n'est supprimé ; une classe où des
  élèves sont inscrits cette année reste active.
- **Frais de scolarité** : même prix en un clic pour toutes les classes sans prix, ou pour tout un niveau
  s'il a plusieurs classes.
- **Matières** du primaire par défaut ; « Professeur principal » devient « Enseignant titulaire » (écrans, bulletins).
- Modèle d'import, aide, mise en route et démonstration adaptés au primaire.
- Barre de boutons de la page Élèves : plus de débordement sur petit écran.

Vérifications : 392 tests automatiques réussis ; passage au primaire essayé sur une copie d'une base
réelle ; auto-contrôle de l'exécutable réussi.

## 1.0.1 — 31/10/2026

Corrections demandées après les essais :

- **Reçus** : le bouton « Régénérer le PDF » devient « Actualiser la page » (un PDF manquant reste recréé
  automatiquement à l'ouverture) ; la liste des années est rechargée à chaque actualisation.
- **Exports et rapports** : chaque export ouvre l'explorateur Windows pour choisir l'emplacement, puis propose
  « Ouvrir le fichier » ou « Afficher dans le dossier » ; le nom contient la date et l'heure
  (ex. `rapport_2026_2027_2026-10-31_10-15-02.xlsx`) : un export n'écrase plus le précédent.
  « Générer le rapport » devient « Afficher le rapport » (calcul à l'écran).
- **Import** : les élèves du fichier sont numérotés à partir de 1 (colonne « N° »).
- **Actualiser** : bouton dans la barre du haut pour tous les écrans (et touche F5), bouton dans
  « Classes & années » ; chaque actualisation est confirmée dans la barre d'état.

Vérifications : 383 tests automatiques réussis ; parcours complet de l'interface (robot) sans erreur ;
auto-contrôle de l'exécutable réussi.

## 1.0.0 — 31/10/2026

Première version complète : élèves (photo, doublons, fiche PDF), inscriptions, classes et années,
enseignants, matières et coefficients, notes et bulletins, emplois du temps, absences et retards,
paiements et reçus, rapports financiers, bibliothèque, matériel, 5 rôles, recherche globale,
mode sombre, aide intégrée et « Mise en route », sauvegardes avec rappel, migration automatique
de la base (v1 → v2) avec copie de sécurité.

## 0.1.0 — 30/09/2026

Version initiale : élèves, inscriptions, paiements, reçus, impayés, rapports, import / export, sauvegardes.
